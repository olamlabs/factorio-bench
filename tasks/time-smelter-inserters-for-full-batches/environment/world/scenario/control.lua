local world=require('world')
local permissions=require('setup')
local shift=require('shift')
local shift_event=script.generate_event_name()

remote.add_interface('smelter-shift',{
  start_shift=function(roster) shift.start(storage.live,roster) end,
  shift_event=function() return shift_event end,
  rosters=function() return shift.heldout() end,
  audit_permissions=permissions.audit
})

script.on_init(function()
  game.forces.player.research_all_technologies()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.water=0
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  s.map_gen_settings=settings
  game.map_settings.enemy_expansion.enabled=false
  permissions.apply()
  storage.live=world.fixtures(s)
  shift.start(storage.live,'live')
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
  if storage.live.kit_issued then return end
  if not p.character then p.create_character() end
  p.teleport({0.5,7.5})
  p.zoom=0.55
  p.clear_items_inside()
  local armor=p.get_inventory(defines.inventory.character_armor)[1]
  armor.set_stack{name='power-armor-mk2',count=1}
  armor.grid.put{name='fission-reactor-equipment'}
  for i=1,4 do armor.grid.put{name='personal-roboport-mk2-equipment'} end
  for name,count in pairs({['construction-robot']=100,['bulk-inserter']=32,['arithmetic-combinator']=40,['decider-combinator']=40,['constant-combinator']=12,['small-electric-pole']=60,['medium-electric-pole']=30}) do
    p.insert{name=name,count=count}
  end
  storage.live.character=p.character
  storage.live.character_unit=p.character.unit_number
  storage.live.kit_issued=true
end)

script.on_event(defines.events.on_tick,function()
  if storage.shift then shift.tick(storage.live,storage.shift,shift_event) end
end)
