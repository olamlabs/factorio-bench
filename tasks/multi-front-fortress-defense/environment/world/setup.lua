local s, f = game.surfaces[1], game.forces.player
storage.incident_tick = game.tick
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()
local w = storage.fortress_waves
w.log, w.members = {}, {}
w.pressure = {surge = game.tick + 365 * 60, trip = game.tick + 375 * 60,
  repair_approaches = {{316, 112}, {120, 202}}}
w.interval = 170 * 60
w.next = game.tick + 90 * 60
w.composition = {{"big-biter", 60}, {"big-spitter", 40}, {"behemoth-biter", 15}, {"behemoth-spitter", 10}}
local p = game.players[1]
p.teleport({87, 77})
p.zoom = 0.40
p.game_view_settings.show_entity_info = true
local s, f = game.surfaces[1], game.forces.player
for _, p in ipairs{{316, 112}, {316, 160}} do
  local e = assert(s.find_entity("roboport", p))
  e.destroy()
end
for _, r in pairs(s.find_entities_filtered{name = "roboport", force = f}) do
  r.get_inventory(defines.inventory.roboport_material).clear()
end
storage.fortress.mall.repair_out.clear_items_inside()

local wall_feed = storage.fortress.oil_pumps[1]
wall_feed.destroy()
for _, e in pairs(s.find_entities_filtered{force = f, type = {"pipe", "pump", "pipe-to-ground", "fluid-turret"}}) do
  if e.type == "fluid-turret" or e.position.y >= 211 or e.position.x >= 325 then
    e.remove_fluid{name = "crude-oil", amount = e.get_fluid_count("crude-oil")}
  end
end

game.tick_paused = true

do
  assert(script.active_mods.base == '2.0.77')
  local denied = {
    'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item',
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
    'map_editor_action'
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
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do
      existing.set_allows_action(assert(defines.input_action[name], name), false)
    end
    for _, name in pairs(allowed) do
      existing.set_allows_action(assert(defines.input_action[name], name), true)
    end
  end
  for _, player in pairs(game.players) do
    if player.controller_type == defines.controllers.cutscene then
      player.exit_cutscene()
    end
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end

do
  local s, f = game.surfaces[1], game.forces.player
  local mall = storage.fortress.mall
  local function place(name, x, y, direction)
    local spec = {name = name, position = {x, y}, direction = direction, force = f,
      build_check_type = defines.build_check_type.manual}
    assert(s.can_place_entity(spec), name .. " blocked at " .. x .. "," .. y)
    return assert(s.create_entity(spec))
  end
  mall.repair_out.destroy()
  for y = 123.5, 128.5 do place("transport-belt", 290.5, y, defines.direction.south) end
  for x = 247.5, 290.5 do place("transport-belt", x, 129.5, defines.direction.west) end
  local arm = place("inserter", 246.5, 129.5, defines.direction.west)
  if arm.pickup_position.x < 246.5 then arm.direction = defines.direction.east end
  assert(arm.pickup_position.x > 246.5 and arm.drop_position.x < 246.5)
  mall.repair_out = place("passive-provider-chest", 245.5, 129.5)
  place("medium-electric-pole", 247.5, 131.5)
  f.add_chart_tag(s, {position = mall.repair_out.position, text = "West repair stores", icon = {type = "item", name = "repair-pack"}})
  assert(s.find_logistic_network_by_position(mall.repair_out.position, f) == nil)
end
