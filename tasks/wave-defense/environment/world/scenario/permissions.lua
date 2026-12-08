local denied = {
  'import_blueprint_string',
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
  'map_editor_action',
  'start_research'
}
local export_denied = {
  'export_blueprint',
  'alternative_copy',
  'select_blueprint_entities',
  'alt_select_blueprint_entities',
  'open_item'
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

local permissions = {}

function permissions.apply()
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do
      existing.set_allows_action(assert(defines.input_action[name], name), false)
    end
    for _, name in pairs(export_denied) do
      existing.set_allows_action(assert(defines.input_action[name], name), false)
    end
    for _, name in pairs(allowed) do
      existing.set_allows_action(assert(defines.input_action[name], name), true)
    end
  end
  for _, player in pairs(game.players) do
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.cheat_mode = false
    player.opened = nil
    group.add_player(player)
  end
end

function permissions.denied_actions_intact()
  for _, group in pairs(game.permissions.groups) do
    for _, name in ipairs(denied) do
      local action = assert(defines.input_action[name], name)
      if group.allows_action(action) then return false end
    end
  end
  return true
end

return permissions
