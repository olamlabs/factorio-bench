local function create(name, x, y, direction)
  local entity=game.surfaces[1].create_entity{name=name,position={x,y},direction=direction or 0,force='player'}
  assert(entity,name..' at '..x..','..y)
  return entity
end

local function connect(a, ac, b, bc)
  local source=a.get_wire_connector(ac,true)
  local target=b.get_wire_connector(bc,true)
  assert(source.is_connected_to(target) or source.connect_to(target))
end

script.on_init(function()
  local surface=game.surfaces[1]
  local settings=surface.map_gen_settings
  settings.width=160
  settings.height=128
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false},decorative={treat_missing_as_default=false}}
  surface.map_gen_settings=settings
  surface.request_to_generate_chunks({0,0},4)
  surface.force_generate_chunk_requests()
  for _,entity in pairs(surface.find_entities()) do entity.destroy() end
  surface.destroy_decoratives{}
  local tiles={}
  for x=-60,60 do for y=-40,40 do tiles[#tiles+1]={name='refined-concrete',position={x,y}} end end
  surface.set_tiles(tiles)
  surface.freeze_daytime=false
  surface.ticks_per_day=7200
  surface.daytime=0
  surface.peaceful_mode=true
  game.map_settings.enemy_expansion.enabled=false
  game.forces.player.research_all_technologies()
  local f={surface=surface,solar={},accumulators={},radars={},engines={},relays={}}
  storage.factory=f
  f.main_pole=create('big-electric-pole',18,8)
  f.main_substation=create('substation',18,20)
  f.solar_substation=create('substation',18,12)
  for y=9.5,21.5,4 do
    for x=10.5,26.5,4 do f.solar[#f.solar+1]=create('solar-panel',x,y) end
  end
  for x=10,22,3 do
    local accumulator=create('accumulator',x,26)
    accumulator.energy=3000000
    f.accumulators[#f.accumulators+1]=accumulator
  end
  f.accumulators[1].get_or_create_control_behavior().output_signal={type='virtual',name='signal-A'}
  f.critical=create('radar',40.5,27.5)
  for x=22.5,30.5,4 do
    local radar=create('radar',x,43.5)
    radar.active=#f.radars<2
    f.radars[#f.radars+1]=radar
  end
  f.boiler=create('boiler',32.5,0)
  f.tank=create('storage-tank',37.5,1.5)
  f.tank.fluidbox[1]={name='water',amount=25000}
  create('pipe',34.5,.5)
  create('pipe',35.5,.5)
  create('pipe',32.5,-1.5)
  create('pipe',32.5,-2.5)
  f.engines[1]=create('steam-engine',32.5,-5.5)
  f.engines[2]=create('steam-engine',32.5,-10.5)
  f.coal=create('steel-chest',32.5,2.5)
  f.coal.insert{name='coal',count=32}
  f.inserter=create('burner-inserter',32.5,1.5,8)
  f.inserter.burner.inventory.insert{name='coal',count=2}
  local steam_poles={create('medium-electric-pole',29.5,-8.5),create('medium-electric-pole',29.5,-3.5),create('medium-electric-pole',29.5,1.5),create('medium-electric-pole',29.5,8.5)}
  f.switch=create('power-switch',24,8)
  f.switch.power_switch_state=false
  f.switch.get_or_create_control_behavior().circuit_condition={first_signal={type='virtual',name='signal-S'},comparator='>',constant=0}
  f.switch.get_control_behavior().circuit_enable_disable=true
  f.branch_pole=create('medium-electric-pole',25.5,23.5)
  f.critical_pole=create('medium-electric-pole',40,24)
  f.critical_switch=create('power-switch',33,23)
  f.critical_switch.power_switch_state=true
  f.load_switch=create('power-switch',27,31)
  f.load_substation=create('substation',27,39)
  f.load_switch.power_switch_state=false
  f.load_switch.get_or_create_control_behavior().circuit_condition={first_signal={type='virtual',name='signal-L'},comparator='>',constant=0}
  f.load_switch.get_control_behavior().circuit_enable_disable=true
  f.bench_pole=create('substation',-24,-3)
  f.bench_power=create('electric-energy-interface',-27,-3)
  f.bench_power.electric_buffer_size=1000000
  f.bench_power.power_production=1000000
  f.bench_power.energy=1000000
  local previous=f.accumulators[1]
  for _,position in ipairs{{2.5,22.5},{-5.5,22.5},{-13.5,22.5},{-21.5,22.5},{-29.5,22.5},{-31.5,14.5},{-31.5,6.5},{-31.5,.5}} do
    local pole=create('medium-electric-pole',position[1],position[2])
    connect(previous,1,pole,1)
    f.relays[#f.relays+1]=pole
    previous=pole
  end
  f.input=previous
  f.output=create('medium-electric-pole',-18.5,1.5)
  previous=f.output
  f.relays[#f.relays+1]=previous
  for _,x in ipairs{-10.5,-2.5,5.5,13.5,21.5} do
    local pole=create('medium-electric-pole',x,1.5)
    connect(previous,1,pole,1)
    f.relays[#f.relays+1]=pole
    previous=pole
  end
  connect(previous,1,f.switch,1)
  local load_relay=create('medium-electric-pole',25.5,15.5)
  connect(f.switch,1,load_relay,1)
  connect(load_relay,1,f.branch_pole,1)
  connect(f.branch_pole,1,f.load_switch,1)
  for _,entity in pairs(surface.find_entities()) do
    for _,id in ipairs{5,6} do
      local connector=entity.get_wire_connector(id,false)
      if connector then connector.disconnect_all() end
    end
  end
  connect(f.main_pole,5,f.solar_substation,5)
  connect(f.solar_substation,5,f.main_substation,5)
  connect(f.main_substation,5,f.branch_pole,5)
  connect(f.solar_substation,5,load_relay,5)
  connect(f.switch,5,f.main_pole,5)
  connect(f.switch,6,steam_poles[4],5)
  for i=2,#steam_poles do connect(steam_poles[i-1],5,steam_poles[i],5) end
  connect(f.branch_pole,5,f.critical_switch,5)
  connect(f.critical_switch,6,f.critical_pole,5)
  connect(f.branch_pole,5,f.load_switch,5)
  connect(f.load_switch,6,f.load_substation,5)
  storage.scaffold={}
  for _,entity in pairs(surface.find_entities()) do
    local copper={}
    for _,id in ipairs{5,6} do
      copper[id]={}
      local connector=entity.get_wire_connector(id,false)
      if connector then
        for _,connection in pairs(connector.connections) do copper[id][#copper[id]+1]=connection.target.owner.unit_number end
        table.sort(copper[id])
      end
    end
    storage.scaffold[#storage.scaffold+1]={entity=entity,name=entity.name,position=entity.position,direction=entity.direction,copper=copper}
  end
  for i,text in ipairs{'TWO-TIER BACKUP POWER','INPUT: accumulator charge A','OUTPUT: S=1 steam; L=1 noncritical loads','Keep the supplied power wiring intact.'} do
    rendering.draw_text{text=text,surface=surface,target={-32,-12+i*.8},color={1,1,1},scale=1.1}
  end
  rendering.draw_text{text='CRITICAL',surface=surface,target={38,30},color={1,1,1}}
  rendering.draw_text{text='NONCRITICAL',surface=surface,target={22,46},color={1,1,1}}
end)

remote.add_interface('dst_world',{
  inspect=function()
    return {schema_version='v2',characters=storage.characters,rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})

script.on_nth_tick(120,function()
  if storage.rehearsal_stopped then return end
  local f=storage.factory
  if f.surface.freeze_daytime then return end
  local daytime=f.surface.daytime
  f.radars[3].active=daytime>=0.46 and daytime<0.54
end)

script.on_event(defines.events.on_player_created,function(event)
  local player=game.get_player(event.player_index)
  player.admin=false
  if event.player_index~=1 then
    player.clear_items_inside()
    player.set_controller{type=defines.controllers.spectator}
    return
  end
  storage.characters=storage.characters or {}
  if storage.characters[1] then return end
  if not player.character then player.create_character() end
  storage.characters[player.index]={unit_number=player.character.unit_number}
  player.teleport({-24.5,.5},game.surfaces[1])
  player.clear_items_inside()
  player.insert{name='decider-combinator',count=8}
  player.insert{name='arithmetic-combinator',count=4}
  player.insert{name='constant-combinator',count=4}
  player.insert{name='small-lamp',count=4}
  for index,name in ipairs{'decider-combinator','constant-combinator','arithmetic-combinator','small-lamp'} do player.set_quick_bar_slot(index,name) end
  player.zoom=1
end)
