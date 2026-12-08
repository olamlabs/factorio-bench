local denied = {
  import_blueprint_string=true, import_blueprint=true, import_blueprints_filtered=true,
  open_blueprint_library_gui=true, open_blueprint_record=true, grab_blueprint_record=true,
  drop_blueprint_record=true, delete_blueprint_record=true, delete_blueprint_library=true,
  add_permission_group=true, delete_permission_group=true, edit_permission_group=true,
  import_permissions_string=true, admin_action=true, toggle_map_editor=true,
  map_editor_action=true, craft=true, start_research=true, build_terrain=true
}

local export_denied = {
  export_blueprint=true, alternative_copy=true, select_blueprint_entities=true,
  alt_select_blueprint_entities=true, open_item=true
}

local permissions = {}

function permissions.apply()
  for _, group in pairs(game.permissions.groups) do
    for name, action in pairs(defines.input_action) do
      group.set_allows_action(action, not (denied[name] or export_denied[name]))
    end
  end
end

function permissions.check()
  for _, group in pairs(game.permissions.groups) do
    for name, action in pairs(defines.input_action) do
      if not export_denied[name] and group.allows_action(action) == (denied[name] == true) then
        return 'changed permission: ' .. group.name .. '/' .. name
      end
    end
  end
end

script.on_event(defines.events.on_permission_group_added, permissions.apply)
return permissions
