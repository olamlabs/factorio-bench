local denied={
  'import_blueprint_string','import_blueprint','import_blueprints_filtered',
  'open_blueprint_library_gui','open_blueprint_record','grab_blueprint_record',
  'drop_blueprint_record','delete_blueprint_record','delete_blueprint_library','add_permission_group','delete_permission_group',
  'edit_permission_group','import_permissions_string','admin_action',
  'toggle_map_editor','map_editor_action','craft'
}
local export_denied={
  'export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item'
}
local forbidden={}
for _,name in ipairs(denied) do forbidden[name]=true end
local export_restricted={}
for _,name in ipairs(export_denied) do export_restricted[name]=true end

local function apply()
  for _,group in pairs(game.permissions.groups) do
    if storage.submission_frozen then
      for _,action in pairs(defines.input_action) do group.set_allows_action(action,false) end
    else
      for _,action in pairs(defines.input_action) do group.set_allows_action(action,true) end
      for _,name in ipairs(denied) do group.set_allows_action(assert(defines.input_action[name],name),false) end
      for _,name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name],name),false) end
    end
  end
end

script.on_event(defines.events.on_permission_group_added,apply)

local function audit()
  local result={valid=true,errors={},players={},groups={}}
  for _,group in pairs(game.permissions.groups) do
    local group_result={name=group.name,valid=true,checked=0}
    result.groups[#result.groups+1]=group_result
    for name,action in pairs(defines.input_action) do
      group_result.checked=group_result.checked+1
      if not export_restricted[name] and group.allows_action(action)~=(not forbidden[name]) then
        group_result.valid=false
        result.errors[#result.errors+1]='permission:'..group.name..':'..name
      end
    end
  end
  result.valid=#result.errors==0
  return result
end

return {apply=apply,audit=audit}
