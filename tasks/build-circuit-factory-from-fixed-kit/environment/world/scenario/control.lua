local world=require('world')
local permissions=require('setup')
local shift=require('shift')

script.on_init(function()
  local force=game.forces.player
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
  force.friendly_fire=false
  force.technologies['circuit-network'].researched=true
  for name,recipe in pairs(force.recipes) do
    recipe.enabled=name=='copper-cable' or name=='electronic-circuit'
    force.set_hand_crafting_disabled_for_recipe(name,true)
  end
  force.disable_research()
  force.set_spawn_position({-14.5,-3.5},s)
  force.chart(s,{{-80,-64},{80,64}})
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
  if storage.live.character then return end
  if not p.character then p.create_character() end
  p.teleport({-14.5,-3.5})
  p.clear_items_inside()
  storage.live.character=p.character
  storage.live.character_unit=p.character.unit_number
end)

script.on_event(defines.events.on_built_entity,function(event)
  local entity=event.entity
  if not (entity and entity.valid and entity.force.name=='player') then return end
  local b=entity.bounding_box
  local plot=world.PLOT
  if b.left_top.x>=plot.left-0.001 and b.left_top.y>=plot.top-0.001 and b.right_bottom.x<=plot.right+0.001 and b.right_bottom.y<=plot.bottom+0.001 then return end
  local player=game.get_player(event.player_index)
  local items={}
  local consumed=event.consumed_items
  if consumed and consumed.valid then items=consumed.get_contents() end
  if #items==0 then
    for _,item in ipairs(entity.prototype.items_to_place_this or {}) do
      items[1]={name=item.name,count=item.count}
      break
    end
  end
  entity.destroy{raise_destroy=true}
  for _,item in ipairs(items) do
    local inserted=player.insert(item)
    if inserted<item.count then
      player.surface.spill_item_stack{position=player.position,stack={name=item.name,count=item.count-inserted,quality=item.quality},enable_looted=true,force=player.force}
    end
  end
  player.print('Build only inside the plot.')
end)

remote.add_interface('dst_world',{
  inspect=function()
    return {schema_version='v2',character_unit=storage.live and storage.live.character_unit,rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})

script.on_event(defines.events.on_tick,function()
  if storage.rehearsal_stopped then return end
  shift.tick(storage.live)
end)
