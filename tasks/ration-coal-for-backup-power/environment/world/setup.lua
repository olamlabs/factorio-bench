local player = game.players[1]
player.admin=false
local group=game.permissions.get_group('factory-operator') or game.permissions.create_group('factory-operator')
group.add_player(player)
local denied={'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item','import_blueprint','import_blueprints_filtered','open_blueprint_library_gui','open_blueprint_record','grab_blueprint_record','drop_blueprint_record','delete_blueprint_record','delete_blueprint_library','reassign_blueprint','copy_opened_blueprint','copy_large_opened_blueprint','cycle_blueprint_book_forwards','cycle_blueprint_book_backwards','add_permission_group','delete_permission_group','edit_permission_group','import_permissions_string','admin_action','toggle_map_editor','map_editor_action'}
for _,permission_group in pairs(game.permissions.groups) do
  for _,action in ipairs(denied) do permission_group.set_allows_action(assert(defines.input_action[action]),false) end
end

for _,record in ipairs(storage.scaffold) do
  record.entity.minable=false
  record.entity.destructible=false
  record.entity.rotatable=false
end
