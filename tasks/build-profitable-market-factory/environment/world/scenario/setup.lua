local denied = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered',
  'open_blueprint_library_gui', 'open_blueprint_record', 'grab_blueprint_record',
  'drop_blueprint_record', 'delete_blueprint_record', 'delete_blueprint_library',
  'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint',
  'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards',
  'add_permission_group', 'delete_permission_group', 'edit_permission_group',
  'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action', 'craft'
}
local export_denied = {
  'export_blueprint', 'alternative_copy', 'select_blueprint_entities',
  'alt_select_blueprint_entities', 'open_item'
}
local forbidden = {}
for _, name in ipairs(denied) do forbidden[name] = true end
local export_restricted = {}
for _, name in ipairs(export_denied) do export_restricted[name] = true end

local function apply()
  for _, group in pairs(game.permissions.groups) do
    for _, action in pairs(defines.input_action) do group.set_allows_action(action, true) end
    for _, name in ipairs(denied) do group.set_allows_action(assert(defines.input_action[name], name), false) end
    for _, name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name], name), false) end
  end
end

script.on_event(defines.events.on_permission_group_added, apply)

local function audit()
  local result = {valid = true, errors = {}}
  for _, group in pairs(game.permissions.groups) do
    for name, action in pairs(defines.input_action) do
      if not export_restricted[name] and group.allows_action(action) == (forbidden[name] == true) then
        result.errors[#result.errors + 1] = 'permission:' .. group.name .. ':' .. name
      end
    end
  end
  result.valid = #result.errors == 0
  return result
end

return {apply = apply, audit = audit}
