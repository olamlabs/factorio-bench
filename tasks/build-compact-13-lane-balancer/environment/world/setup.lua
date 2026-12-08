local surface = game.surfaces[1]
local generation = surface.map_gen_settings
generation.autoplace_settings = {entity = {treat_missing_as_default = false, settings = {}}, decorative = {treat_missing_as_default = false, settings = {}}}
generation.cliff_settings = {cliff_elevation_0 = 1024, cliff_elevation_interval = 0}
surface.map_gen_settings = generation
game.map_settings.enemy_expansion.enabled = false
local player = game.players[1]
if not player.character then player.create_character() end
player.set_controller({type = defines.controllers.character, character = player.character})
player.admin = false
player.teleport({21.5, 16.5}, surface)
player.zoom = 0.3
player.clear_items_inside()
game.forces.player.research_all_technologies()
for _, item in ipairs({{"express-transport-belt",2069},{"express-underground-belt",742},{"express-splitter",145},{"construction-robot",20}}) do
  player.insert({name = item[1], count = item[2]})
end
local armor = player.get_inventory(defines.inventory.character_armor)
armor.insert({name = "power-armor-mk2", count = 1})
for _, name in ipairs({"fission-reactor-equipment","personal-roboport-mk2-equipment","battery-mk2-equipment","belt-immunity-equipment"}) do armor[1].grid.put({name = name}) end
for i, name in ipairs({"express-transport-belt","express-underground-belt","express-splitter"}) do player.set_quick_bar_slot(i, name) end
storage.denied_actions = {"craft","import_blueprint_string","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}
local export_denied = {"export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item"}
for _, group in pairs(game.permissions.groups) do
  for _, name in ipairs(storage.denied_actions) do group.set_allows_action(assert(defines.input_action[name]), false) end
  for _, name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name], name), false) end
  for _, name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"}) do group.set_allows_action(assert(defines.input_action[name]), true) end
end
storage.characters = {}
for _, e in pairs(surface.find_entities_filtered({type = "character"})) do storage.characters[e.unit_number] = true end
storage.inputs = {}
storage.outputs = {}
storage.scaffold = {}
local function fixed(x, y, direction, name)
  local e = assert(surface.create_entity({name = name or "express-transport-belt", position = {x + 0.5, y + 0.5}, direction = direction, force = "player"}))
  e.minable = false
  e.destructible = false
  e.rotatable = false
  e.operable = false
  storage.scaffold[e.unit_number] = {name = e.name, x = e.position.x, y = e.position.y, direction = e.direction}
  return e
end
for i = 1, 13 do
  storage.inputs[i] = fixed(-48, (i - 1) * 2, defines.direction.east)
  fixed(-47, (i - 1) * 2, defines.direction.east)
  fixed(34 + (i - 1) * 2, 70, defines.direction.south)
  storage.outputs[i] = fixed(34 + (i - 1) * 2, 71, defines.direction.south)
end
for _, pillar in ipairs({{13, 4}, {13, 9}, {40, 22}}) do
  for x = pillar[1], pillar[1] + 1 do
    for y = pillar[2], pillar[2] + 2 do fixed(x, y, defines.direction.north, "stone-wall") end
  end
end
rendering.draw_rectangle({color = {0.2,0.8,0.2}, width = 2, left_top = {-48,-6}, right_bottom = {60,72}, surface = surface})
