local group=game.permissions.create_group("controller-builder")
local deny={"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item", "import_blueprint", "import_blueprints_filtered",
  "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record","delete_blueprint_record","delete_blueprint_library",
  "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
  "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
  "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
  "toggle_map_editor", "map_editor_action", "craft"}
for _,g in pairs(game.permissions.groups) do
  for _,name in ipairs(deny) do g.set_allows_action(defines.input_action[name],false) end
  for _,name in ipairs({"copy", "activate_paste", "setup_blueprint",
    "setup_single_blueprint_record"}) do g.set_allows_action(defines.input_action[name],true) end
end
for _,p in pairs(game.players) do
  p.permission_group=group
  p.cheat_mode=false
  p.admin=false
  storage.queue.actor={player=p.index,name=p.name,character=p.character,unit=p.character.unit_number,group=group.name}
end
local q=storage.queue
q.copper={}
for _,record in ipairs(q.protected) do
  local e=record.entity
  if e.name=="substation" then
    local connector=e.get_wire_connector(defines.wire_connector_id.pole_copper,false)
    for _,connection in pairs(connector.connections) do
      local other=connection.target.owner
      if other.name=="substation" and e.unit_number<other.unit_number then
        q.copper[#q.copper+1]={e,other}
      end
    end
  end
end
assert(script.active_mods.base == '2.0.77')
game.ticks_to_run=1
