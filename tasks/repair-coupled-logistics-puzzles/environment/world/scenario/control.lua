local world=require("world")
local shift=require("shift")
local guards=require("guards")
local hud=require("hud")
local permissions=require("setup")

remote.add_interface("gauntlet",{
  shift_event=shift.event,
  replay=shift.replay,
})

script.on_init(world.init)
script.on_event(defines.events.on_built_entity,guards.build)
script.on_event(defines.events.on_entity_settings_pasted,guards.paste)
script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  world.player(p)
  if event.player_index==1 then hud.refresh() end
end)
script.on_event(defines.events.on_tick,function(event)
  shift.tick()
  if event.tick%60==0 then hud.refresh() end
end)
