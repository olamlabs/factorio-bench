local denied={
  'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item','import_blueprint','import_blueprints_filtered',
  'open_blueprint_library_gui','open_blueprint_record','grab_blueprint_record',
  'drop_blueprint_record','delete_blueprint_record','delete_blueprint_library','reassign_blueprint','copy_opened_blueprint','copy_large_opened_blueprint','cycle_blueprint_book_forwards','cycle_blueprint_book_backwards','add_permission_group','delete_permission_group',
  'edit_permission_group','import_permissions_string','admin_action',
  'toggle_map_editor','map_editor_action','craft','start_research'
}
local function apply()
  for _,group in pairs(game.permissions.groups) do
    for _,action in pairs(defines.input_action) do group.set_allows_action(action,true) end
    for _,name in ipairs(denied) do group.set_allows_action(assert(defines.input_action[name],name),false) end
  end
end

script.on_event(defines.events.on_permission_group_added,apply)

return {apply=apply}
