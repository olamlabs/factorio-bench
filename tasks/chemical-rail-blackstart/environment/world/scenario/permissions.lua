local M={}
local denied={
  "import_blueprint_string","import_blueprint","import_blueprints_filtered",
  "open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record",
  "reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint",
  "cycle_blueprint_book_forwards","cycle_blueprint_book_backwards",
  "add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string",
  "admin_action","toggle_map_editor","map_editor_action","craft","start_research","build_terrain",
}

local export_denied={
  "export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item",
}

function M.apply(player)
  local group=game.permissions.get_group("task-controls") or game.permissions.create_group("task-controls")
  for _,g in pairs(game.permissions.groups) do
    for _,name in ipairs(denied) do g.set_allows_action(assert(defines.input_action[name],name),false) end
    for _,name in ipairs(export_denied) do g.set_allows_action(assert(defines.input_action[name],name),false) end
  end
  group.add_player(player)
  player.admin=false
end

function M.valid(player)
  local group=player.permission_group
  if not group or group.name~="task-controls" or player.admin or player.cheat_mode then return false end
  for _,name in ipairs(denied) do if group.allows_action(defines.input_action[name]) then return false end end
  return group.allows_action(defines.input_action.copy) and group.allows_action(defines.input_action.activate_paste)
end

return M
