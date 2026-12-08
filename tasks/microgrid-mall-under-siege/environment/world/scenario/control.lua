local products = {"iron-gear-wheel", "pipe", "stone-furnace", "steel-chest", "wooden-chest"}
local raw = {"iron-plate", "stone", "steel-plate", "wood"}
local kit = {["arithmetic-combinator"]=2, ["decider-combinator"]=4,
  ["constant-combinator"]=1, ["medium-electric-pole"]=2}

local function demo()
  local shifts={
    {{1,12,120},{2,14,120},{5,15,300},{1,16,2200},{4,16,4800}},
    {{3,16,180},{2,15,180},{4,10,300},{5,18,2000},{1,30,6000}},
    {{4,12,60},{5,15,90},{1,18,120},{2,20,2500},{3,30,6000}},
  }
  local orders={}
  for phase,shift in ipairs(shifts) do
    for _,o in ipairs(shift) do
      orders[#orders+1]={id=#orders+1,item=products[o[1]],count=o[2],at=(phase-1)*12000+o[3]}
    end
  end
  return {orders=orders,duration=36000}
end

local function fixed(name, x, y, direction, operable)
  local e = game.surfaces[1].create_entity{name=name, position={x,y}, direction=direction, force="player"}
  e.minable = false
  e.destructible = false
  e.rotatable = false
  e.operable = operable or false
  local q = storage.queue
  q.protected[#q.protected+1] = {entity=e, name=name, x=e.position.x, y=e.position.y, direction=e.direction,
    operable=e.operable, minable=e.minable, rotatable=e.rotatable, destructible=e.destructible}
  return e
end

local function label(text, x, y)
  rendering.draw_text{text=text, surface=game.surfaces[1], target={x,y}, color={1,1,1},
    alignment="center", scale=0.85}
end

local function signals(entity, values)
  local b = entity.get_or_create_control_behavior()
  while b.sections_count > 0 do b.remove_section(1) end
  local section = b.add_section()
  for i,v in ipairs(values) do
    section.set_slot(i, {value={type=v[1], name=v[2], quality="normal"}, min=v[3]})
  end
end

local function publish(q)
  for slot=1,4 do
    local o = q.run.slots[slot]
    local values = {}
    if o then values={{"virtual","signal-I",o.id},{"item",o.item,o.count}} end
    signals(q.boards[slot], values)
  end
  signals(q.receipt, {{"virtual","signal-I",q.run.receipt}})
end

local function solar_bank(x, y, rows, columns, accumulators)
  for row=0,rows-1 do
    for col=0,columns-1 do
      fixed("solar-panel", x+col*3+(col>=3 and 3 or 0), y+row*3)
    end
  end
  local q=storage.queue
  q.accumulators=q.accumulators or {}
  for i=0,accumulators-1 do
    local a=fixed("accumulator",x+(i%columns)*3+(i%columns>=3 and 3 or 0),y+rows*3+math.floor(i/columns)*2)
    a.energy=5000000
    q.accumulators[#q.accumulators+1]=a
  end
end

local function siege(q)
  local s=game.surfaces[1]
  local fronts=q.fronts or {1,2,1}
  local phase=math.floor((game.tick-q.siege_start-1)/s.ticks_per_day)+1
  local n=fronts[(phase-1)%#fronts+1]
  local y=n==1 and -12 or 12
  for i=1,q.wave_count do
    local pos=s.find_non_colliding_position("medium-biter",{58+i%4,y+math.floor(i/4)*1.5},8,0.5)
    if pos then
      local unit=s.create_entity{name="medium-biter",position=pos,force="enemy"}
      unit.commandable.set_command{type=defines.command.attack_area,destination={49,y},radius=8,distraction=defines.distraction.by_anything}
    end
  end
end

local function stock(q)
  for i,chest in ipairs(q.inputs) do
    local inv=chest.get_inventory(defines.inventory.chest)
    assert(inv.insert{name=raw[i],count=2000}==2000)
  end
end

local function reset(q)
  local a=q.assembler
  a.set_recipe(nil)
  a.crafting_progress=0
  for _,e in ipairs({a,q.dispatch,q.trash,table.unpack(q.inputs)}) do
    for _,id in pairs(defines.inventory) do
      local inv=e.get_inventory(id)
      if inv then inv.clear() end
    end
  end
  for _,e in ipairs(q.inserters) do if e.held_stack.valid_for_read then e.held_stack.clear() end end
  local s=game.surfaces[1]
  for _,e in ipairs(s.find_entities_filtered{force="enemy",type="unit"}) do e.destroy() end
  for _,e in ipairs(s.find_entities_filtered{type="construction-robot"}) do e.destroy() end
  for y=-24,24 do
    local i=y+25
    local wall=q.walls[i]
    if not wall or not wall.valid then
      local pos={51.5,y+0.5}
      if s.can_place_entity{name="stone-wall",position=pos,force="player"} then
        wall=s.create_entity{name="stone-wall",position=pos,force="player"}
        wall.minable=false
        wall.rotatable=false
        wall.operable=false
        q.walls[i]=wall
      end
    end
    if wall and wall.valid then wall.health=wall.max_health end
  end
  for _,saved in ipairs(q.protected) do
    if saved.name=="roboport" or saved.name=="gun-turret" then
      local e=saved.entity
      if not e or not e.valid then
        local spec={name=saved.name,position={saved.x,saved.y},direction=saved.direction,force="player"}
        if s.can_place_entity(spec) then
          e=assert(s.create_entity(spec),saved.name)
          e.minable=saved.minable==true
          e.rotatable=saved.rotatable==true
          e.operable=saved.operable==true
          e.destructible=saved.destructible~=false
          saved.entity=e
          if saved.name=="roboport" then q.port=e end
        end
      end
      if e and e.valid then
        e.health=e.max_health
        if saved.name=="roboport" then
          e.energy=10000000
          local rob_inv=e.get_inventory(defines.inventory.roboport_robot)
          rob_inv.clear()
          rob_inv.insert{name="construction-robot",count=30}
          local mat_inv=e.get_inventory(defines.inventory.roboport_material)
          mat_inv.clear()
          mat_inv.insert{name="repair-pack",count=100}
        elseif saved.name=="gun-turret" then
          local ammo_inv=e.get_inventory(defines.inventory.turret_ammo)
          ammo_inv.clear()
          ammo_inv.insert{name="piercing-rounds-magazine",count=100}
        end
      end
    end
  end
  for _,a in ipairs(q.accumulators or {}) do
    if a and a.valid then a.energy=5000000 end
  end
  s.daytime=0.15
  q.siege_start=game.tick
  stock(q)
  q.run.elapsed=0
  q.run.receipt=0
  q.run.slots={}
  q.run.arrived=0
  q.run.delivered={}
  q.run.done=false
  q.run.produced_start={}
  for _,name in ipairs(products) do q.run.produced_start[name]=q.stats.get_input_count(name) end
  publish(q)
end

script.on_init(function()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.water=0
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},
    decorative={treat_missing_as_default=false,settings={}}}
  for name in pairs(settings.autoplace_controls) do
    settings.autoplace_controls[name]={frequency=0,size=0,richness=0}
  end
  s.map_gen_settings=settings
  s.request_to_generate_chunks({0,0},2)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do e.destroy() end
  local tiles={}
  for x=-64,63 do for y=-64,63 do tiles[#tiles+1]={name="refined-concrete",position={x,y}} end end
  s.set_tiles(tiles)
  s.always_day=false
  s.ticks_per_day=12000
  s.daytime=0.15
  s.peaceful_mode=true
  game.map_settings.enemy_expansion.enabled=false
  for _,name in ipairs(products) do game.forces.player.recipes[name].enabled=true end
  for _,tech in ipairs{"physical-projectile-damage-1","physical-projectile-damage-2","weapon-shooting-speed-1","weapon-shooting-speed-2"} do
    game.forces.player.technologies[tech].researched=true
  end
  local q={protected={},boards={},inputs={},inserters={},products=products,raw=raw,kit=kit}
  storage.queue=q
  q.stats=game.forces.player.get_item_production_statistics(s)
  q.wave_count=16
  for i=1,4 do
    q.boards[i]=fixed("constant-combinator",-9.5,-5.5+3*i)
    label("SLOT "..i,-9.5,-6.5+3*i)
  end
  q.receipt=fixed("constant-combinator",-9.5,10.5)
  label("RECEIPT I",-9.5,9.4)
  q.assembler=fixed("assembling-machine-3",4.5,0.5,defines.direction.north,true)
  label("FLEX ASSEMBLER",4.5,-2)
  local function inserter(x,y,direction,filters)
    local e=fixed("fast-inserter",x,y,direction)
    e.inserter_stack_size_override=1
    e.use_filters=true
    for i,name in ipairs(filters) do e.set_filter(i,name) end
    q.inserters[#q.inserters+1]=e
    return e
  end
  q.inputs[1]=fixed("steel-chest",1.5,0.5)
  inserter(2.5,0.5,defines.direction.west,{raw[1]})
  for i=2,4 do
    q.inputs[i]=fixed("steel-chest",1.5+i,3.5)
    inserter(1.5+i,2.5,defines.direction.south,{raw[i]})
  end
  q.dispatch=fixed("steel-chest",7.5,0.5)
  q.dispatch.get_or_create_control_behavior().read_contents=true
  inserter(6.5,0.5,defines.direction.west,products)
  q.trash=fixed("steel-chest",4.5,-2.5)
  inserter(4.5,-1.5,defines.direction.south,raw)
  fixed("substation",0,5)
  fixed("substation",9,5)
  fixed("substation",0,-11)
  fixed("substation",9,-11)
  fixed("substation",1,-23)
  fixed("substation",1,-39)
  solar_bank(-8,-45,1,6,2)
  -- The switch is the only copper bridge between the two districts.
  local a=fixed("substation",9,21)
  local b=fixed("substation",35,21)
  local switch=fixed("power-switch",22,21,nil,true)
  q.switch=switch
  a.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(switch.get_wire_connector(defines.wire_connector_id.power_switch_left_copper,true),false,defines.wire_origin.player)
  b.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(switch.get_wire_connector(defines.wire_connector_id.power_switch_right_copper,true),false,defines.wire_origin.player)
  switch.power_switch_state=true
  for _,y in ipairs{-39,-23,-7,9} do fixed("substation",35,y) end
  solar_bank(26,-45,1,6,3)
  q.port=fixed("roboport",33,0)
  q.port.destructible=true
  q.protected[#q.protected].destructible=true
  q.port.get_inventory(defines.inventory.roboport_robot).insert{name="construction-robot",count=30}
  q.port.get_inventory(defines.inventory.roboport_material).insert{name="repair-pack",count=100}
  q.walls={}
  for y=-24,24 do
    local wall=s.create_entity{name="stone-wall",position={51.5,y+0.5},force="player"}
    wall.minable=false
    wall.rotatable=false
    wall.operable=false
    q.walls[#q.walls+1]=wall
  end
  for _,y in ipairs{-18,-10,10,18} do
    local turret=fixed("gun-turret",49,y)
    turret.destructible=true
    q.protected[#q.protected].destructible=true
    turret.insert{name="piercing-rounds-magazine",count=100}
  end
  label("MALL / ORDER BUS",5,17)
  label("WALL / ROBOPORT BUS",35,17)
  label("POWER TIE",22,19)
  label("EAST WALL",53,0)
  label("DISPATCH",7.5,-0.7)
  label("BUILD CONTROLLER BELOW / LEFT",-3.5,13)
  local f=game.forces.player
  f.chart(s,{{-64,-64},{64,64}})
  for _,tag in ipairs{
    {"Order mall","assembling-machine-3",{4,0}},
    {"Mall solar bank","solar-panel",{1,-42}},
    {"Wall solar bank","solar-panel",{35,-42}},
    {"Power tie","power-switch",{22,21}},
    {"Wall crew","roboport",{33,0}},
  } do f.add_chart_tag(s,{text=tag[1],icon={type="item",name=tag[2]},position=tag[3]}) end
  q.run=demo()
  q.rehearsal_active=false
  q.eval_active=false
  q.siege_start=game.tick
  reset(q)
end)

script.on_event(defines.events.on_chunk_generated,function(event)
  for _,e in pairs(event.surface.find_entities_filtered{area=event.area}) do
    if e.force.name=="neutral" or e.force.name=="enemy" then e.destroy() end
  end
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  if not p.character then p.create_character() end
  p.teleport({-1.5,4.5})
  p.clear_items_inside()
  p.cheat_mode=false
  for name,count in pairs(kit) do p.insert{name=name,count=count} end
  p.zoom=1
  p.gui.top.add{type="button",name="queue_restart",caption="Run / Restart demo"}
end)

script.on_event(defines.events.on_gui_click,function(event)
  if event.element and event.element.valid and event.element.name=="queue_restart" then
    local q=storage.queue
    q.run=demo()
    q.rehearsal_active=true
    reset(q)
    game.print("Practice shift started from clean initial state.")
  end
end)

local function count_turrets(q)
  local n=0
  for _,saved in ipairs(q.protected) do
    if saved.name=="gun-turret" and saved.entity and saved.entity.valid then n=n+1 end
  end
  return n
end

remote.add_interface("dst_world",{
  inspect=function()
    local q=storage.queue
    local walls_alive=0
    for _,w in ipairs(q.walls or {}) do if w and w.valid then walls_alive=walls_alive+1 end end
    return {
      schema_version="v2",
      rehearsal_active=q.rehearsal_active==true,
      eval_active=q.eval_active==true,
      turrets_alive=count_turrets(q),
      roboport_alive=(q.port and q.port.valid)==true,
      walls_alive=walls_alive,
      products=q.products,
      raw=q.raw,
    }
  end,
  stop_rehearsal=function()
    local q=storage.queue
    q.rehearsal_active=false
    return true
  end,
  reset_shift=function(opts)
    opts=opts or {}
    local q=storage.queue
    q.rehearsal_active=false
    if opts.fronts then q.fronts=opts.fronts end
    if opts.orders then q.run={orders=opts.orders,duration=opts.duration or 36000} end
    reset(q)
    return {ok=true,turrets_alive=count_turrets(q),roboport_alive=(q.port and q.port.valid)==true}
  end,
  start_shift=function(opts)
    opts=opts or {}
    local q=storage.queue
    q.rehearsal_active=false
    if opts.fronts then q.fronts=opts.fronts end
    if opts.orders then q.run={orders=opts.orders,duration=opts.duration or 36000} end
    if opts.reset~=false then reset(q) end
    q.eval_active=true
    return {ok=true}
  end,
})

script.on_event(defines.events.on_tick,function()
  local q=storage.queue
  if not q or not q.run then return end
  if not q.rehearsal_active and not q.eval_active then return end
  local r=q.run
  local day=game.surfaces[1].ticks_per_day
  local offset=(game.tick-q.siege_start)%day
  if offset==1800 or offset==4200 or offset==5400 then siege(q) end
  if r.done then return end
  r.elapsed=r.elapsed+1
  local changed=false
  for _,o in ipairs(r.orders) do
    if o.id>r.arrived and o.at<=r.elapsed then
      local vacant
      for slot=1,4 do if not r.slots[slot] then vacant=slot break end end
      if not vacant then break end
      r.slots[vacant]=o
      r.arrived=o.id
      changed=true
    end
  end
  local oldest=r.orders[r.receipt+1]
  if oldest and oldest.at<=r.elapsed then
    local inv=q.dispatch.get_inventory(defines.inventory.chest)
    local available=inv.get_item_count(oldest.item)
    local made=q.stats.get_input_count(oldest.item)-r.produced_start[oldest.item]
    local delivered=r.delivered[oldest.item] or 0
    if available>=oldest.count and made>=delivered+oldest.count then
      inv.remove{name=oldest.item,count=oldest.count}
      r.delivered[oldest.item]=delivered+oldest.count
      r.receipt=oldest.id
      for slot,o in pairs(r.slots) do if o.id==oldest.id then r.slots[slot]=nil end end
      changed=true
    end
  end
  if changed then publish(q) end
  if r.elapsed>=r.duration then
    r.done=true
  end
end)
