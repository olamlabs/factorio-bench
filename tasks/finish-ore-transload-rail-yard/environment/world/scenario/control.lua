local world=require('world')
local permissions=require('setup')
local shift=require('shift')
local shift_event=script.generate_event_name()

remote.add_interface('transload',{
  start_shift=function() shift.start(storage.live) end,
  shift_event=function() return shift_event end,
  wires=world.wires,
  audit_permissions=permissions.audit
})

script.on_init(function()
  game.forces.player.research_all_technologies()
  game.forces.player.character_reach_distance_bonus=48
  game.forces.player.character_build_distance_bonus=48
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.seed=1
  settings.width=160
  settings.height=128
  settings.water=0
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  s.map_gen_settings=settings
  game.map_settings.enemy_expansion.enabled=false
  permissions.apply()
  storage.live=world.fixtures(s)
  shift.rehearse(storage.live)
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  p.admin=false
  p.permission_group=game.permissions.get_group('Default')
  if not p.character then p.create_character() end
  p.teleport({-16,0})
  storage.original_player={index=p.index,character=p.character,force=p.force.index,surface=p.physical_surface.index}
  p.zoom=0.225
  p.clear_items_inside()
  for name,count in pairs({['express-transport-belt']=80,['express-underground-belt']=16,['express-splitter']=6,['bulk-inserter']=40}) do p.insert{name=name,count=count} end
  p.get_inventory(defines.inventory.character_armor).insert{name='power-armor-mk2',count=1}
  for i,name in ipairs({'express-transport-belt','express-underground-belt','express-splitter','bulk-inserter'}) do p.set_quick_bar_slot(i,name) end
end)

script.on_event(defines.events.on_tick,function()
  if storage.shift then
    shift.tick(storage.live,storage.shift,shift_event)
  end
end)
