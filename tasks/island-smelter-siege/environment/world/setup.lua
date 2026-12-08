local q=storage.siege
local p=game.players[1]
assert(#game.players==1 and p.index==1 and not q.player)
local s=game.surfaces[1]
assert(script.active_mods.base=="2.0.77")
if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
assert(p.controller_type==defines.controllers.character)
p.admin=false
p.cheat_mode=false
p.clear_cursor()
p.clear_items_inside()
p.force.character_build_distance_bonus=18
p.force.character_reach_distance_bonus=18
p.teleport({8.5,0.5},s)
p.zoom=.65

local denied={
  "import_blueprint_string","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui",
  "open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library",
  "add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action",
  "toggle_map_editor","map_editor_action","cheat","craft","start_research","build_terrain","begin_mining_terrain",
  "flush_opened_entity_fluid","flush_opened_entity_specific_fluid",
}
local export_denied={
  "export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item",
}
local group=game.permissions.create_group("works-operator")
for _,g in pairs(game.permissions.groups) do
  for _,name in ipairs(denied) do g.set_allows_action(assert(defines.input_action[name],name),false) end
  for _,name in ipairs(export_denied) do g.set_allows_action(assert(defines.input_action[name],name),false) end
end
group.add_player(p)
q.denied=denied
q.initial={}
for i,e in ipairs(q.fixed) do
  local recipe=e.type=="assembling-machine" and e.get_recipe()
  q.initial[i]={name=e.name,x=e.position.x,y=e.position.y,force=e.force.name,direction=e.direction,operable=e.operable,recipe=recipe and recipe.name}
end
for item,n in pairs(q.kit) do assert(p.insert{name=item,count=n}==n,item) end
for i,item in ipairs({"transport-belt","splitter","underground-belt","inserter","pipe","pipe-to-ground","pump","electric-furnace","steel-furnace","assembling-machine-2"}) do
  p.set_quick_bar_slot(i,item)
end
q.player=p.index
q.character=assert(p.character)
q.opened=game.tick
