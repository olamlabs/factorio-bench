script.on_init(function()
  local surface=game.surfaces[1]
  local settings=surface.map_gen_settings
  settings.autoplace_controls={}
  settings.default_enable_all_autoplace_controls=false
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  settings.width=128
  settings.height=128
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  surface.map_gen_settings=settings
  surface.request_to_generate_chunks({0,0},3)
  surface.force_generate_chunk_requests()
  for _,e in pairs(surface.find_entities()) do e.destroy() end
  surface.destroy_decoratives{}
  local tiles={}
  for x=-64,63 do for y=-64,63 do tiles[#tiles+1]={name="lab-dark-1",position={x,y}} end end
  surface.set_tiles(tiles)
  surface.always_day=true
  surface.peaceful_mode=true
  game.map_settings.enemy_expansion.enabled=false
end)

local function is_engineer(player)
  return player.index==1 and player.name=="engineer"
end

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  if not is_engineer(p) then return end
  p.admin=false
  p.cheat_mode=false
  storage.oil_actor={index=p.index,name=p.name}
  if not p.character then p.create_character() end
  p.teleport({0,7.5})
  p.clear_items_inside()
end)

script.on_event(defines.events.on_player_joined_game,function(event)
  local p=game.get_player(event.player_index)
  if not is_engineer(p) then game.kick_player(p,"This lab is reserved for its original engineer.") end
end)

local rehearsal={{1,2,18},{4,0.5,1},{0,8,0},{0.5,2,25}}
local rehearsal_ticks=60*60

remote.add_interface("dst_world",{
  inspect=function()
    return {schema_version="v2",actor=storage.oil_actor,rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    local lab=storage.oil_lab
    if lab then
      if lab.rehearsal and lab.rehearsal.label and lab.rehearsal.label.valid then lab.rehearsal.label.destroy() end
      lab.rehearsal=nil
    end
    return true
  end,
})

script.on_event(defines.events.on_tick,function(event)
  if storage.rehearsal_stopped then return end
  local lab=storage.oil_lab
  if not lab then return end
  if lab.rehearsal then
    local elapsed=event.tick-lab.rehearsal.start_tick-1
    if elapsed%rehearsal_ticks==0 then
      lab.demand=rehearsal[math.floor(elapsed/rehearsal_ticks)%#rehearsal+1]
      lab.rehearsal.label.text=string.format("Rehearsal demand/s: Heavy %g   Light %g   Petroleum %g",table.unpack(lab.demand))
    end
  end
  local surge=lab.demand[3]>=25
  for _,load in ipairs(lab.surge_loads) do load.active=surge end
  local delivered,waste={},0
  for i,tank in ipairs(lab.tanks) do
    local requested=lab.demand[i]/60
    local fluid=tank.fluidbox[1]
    delivered[i]=fluid and requested>0 and tank.remove_fluid{name=fluid.name,amount=requested} or 0
  end
  for _,sink in ipairs(lab.waste_sinks) do
    local fluid=sink.fluidbox[1]
    if fluid then
      waste=waste+sink.remove_fluid{name=fluid.name,amount=1000000000}
    end
  end
  return delivered,waste
end)
