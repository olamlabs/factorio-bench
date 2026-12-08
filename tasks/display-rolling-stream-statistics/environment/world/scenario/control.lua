local world=require('world')
local permissions=require('permissions')
local stimulus=require('stimulus')

remote.add_interface('signed-display',{audit_permissions=permissions.audit})

script.on_init(function()
  permissions.apply()
  world.build(game.surfaces[1])
  stimulus.start_live()
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  p.admin=false
  p.cheat_mode=false
  p.permission_group=game.permissions.get_group('Default')
  if event.player_index~=1 then
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  if storage.character_unit then return end
  world.equip(p)
  storage.character_unit=p.character.unit_number
end)

remote.add_interface('dst_world',{
  inspect=function()
    return {schema_version='v2',character_unit=storage.character_unit,rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})

script.on_event(defines.events.on_tick,function(event)
  if storage.rehearsal_stopped then return end
  stimulus.tick(event)
end)
