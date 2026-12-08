local shift=require("shift")
local shift_event=script.generate_event_name()

script.on_init(function()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.water=0
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  for name in pairs(settings.autoplace_controls) do settings.autoplace_controls[name]={frequency=0,size=0,richness=0} end
  s.map_gen_settings=settings
end)

script.on_event(defines.events.on_chunk_generated,function(event)
  for _,e in pairs(event.surface.find_entities_filtered{area=event.area}) do
    if e.force.name=="neutral" or e.force.name=="enemy" then e.destroy() end
  end
end)

script.on_event(defines.events.on_player_created,function(event)
  local player=game.get_player(event.player_index)
  player.admin=false
  player.cheat_mode=false
  if event.player_index~=1 then
    player.clear_items_inside()
    player.set_controller{type=defines.controllers.spectator}
    return
  end
end)

script.on_event(defines.events.on_tick,function()
  if storage.mall then shift.tick(storage.mall,shift_event) end
end)

remote.add_interface("mall",{
  start_demo=function() shift.start_demo(storage.mall) end,
  start_stream=function(def) shift.start(storage.mall,def) end,
  stop_stream=function() shift.stop(storage.mall) end,
  shift_event=function() return shift_event end
})
