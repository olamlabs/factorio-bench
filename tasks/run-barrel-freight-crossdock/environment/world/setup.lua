local spawn={79,-374}
local s=game.surfaces[1]
local p=assert(game.connected_players[1])
if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
assert(p.teleport(assert(s.find_non_colliding_position("character",spawn,12,0.5)),s))
p.clear_cursor()
p.character.clear_items_inside()
local armor=p.get_inventory(defines.inventory.character_armor)
assert(armor.insert{name="power-armor-mk2",count=1}==1)
local grid=armor[1].grid
for _,name in ipairs{"fission-reactor-equipment","personal-roboport-mk2-equipment","battery-mk2-equipment",
                     "exoskeleton-equipment","exoskeleton-equipment"} do
  local e=assert(grid.put{name=name})
  if e.max_energy>0 then e.energy=e.max_energy end
end
assert(p.insert{name="construction-robot",count=25}==25)
p.game_view_settings.show_entity_info=true
storage.crossdock_start=game.tick

do
  assert(script.active_mods.base == '2.0.77')
  local denied = {
    'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item',
    'import_blueprint',
    'import_blueprints_filtered',
    'open_blueprint_library_gui',
    'open_blueprint_record',
    'grab_blueprint_record',
    'drop_blueprint_record',
    'reassign_blueprint',
    'copy_opened_blueprint',
    'copy_large_opened_blueprint',
    'cycle_blueprint_book_forwards',
    'cycle_blueprint_book_backwards',
    'add_permission_group',
    'delete_permission_group',
    'edit_permission_group',
    'import_permissions_string',
    'admin_action',
    'toggle_map_editor',
    'map_editor_action'
  }
  local allowed = {
    'copy',
    'activate_paste',
    'setup_blueprint',
    'setup_single_blueprint_record',
    'open_mod_item',
    'open_parent_of_opened_item',
    'copy_opened_item',
    'copy_large_opened_item'
  }
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do
      existing.set_allows_action(assert(defines.input_action[name], name), false)
    end
    for _, name in pairs(allowed) do
      existing.set_allows_action(assert(defines.input_action[name], name), true)
    end
  end
  for _, player in pairs(game.players) do
    if player.controller_type == defines.controllers.cutscene then
      player.exit_cutscene()
    end
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end
