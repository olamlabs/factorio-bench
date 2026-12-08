local s, f = game.surfaces[1], game.forces.player
storage.siege_bank_size = storage.siege_bank_size or 110
local outpost = storage.outpost
for _, deposit in ipairs(s.find_entities_filtered{name = "stone", area = {{-10, 232}, {64, 276}}}) do
  deposit.amount = 88
end
for x = 1.5, 24.5 do
  for y = 244.5, 253.5 do
    assert(s.create_entity{name = "stone", position = {x, y}, amount = 90})
  end
end
for _, group in ipairs{{chests = outpost.quarry.stone_chests, bar = 3}, {chests = outpost.yard.stone_chests, bar = 4}} do
  for _, chest in ipairs(group.chests) do
    local inv = chest.get_inventory(defines.inventory.chest)
    inv.clear()
    inv.set_bar(group.bar)
  end
end
for _, belt in ipairs(outpost.yard.belt) do
  for lane = 1, 2 do belt.get_transport_line(lane).clear() end
end
for _, furnace in ipairs(outpost.yard.furnaces) do furnace.get_inventory(defines.inventory.furnace_source).clear() end
for _, wagon in ipairs(outpost.wagons) do
  local inv = wagon.get_inventory(defines.inventory.cargo_wagon)
  local stone = inv.get_item_count("stone")
  if stone > 0 then inv.remove{name = "stone", count = stone} end
end
local N, E, W = defines.direction.north, defines.direction.east, defines.direction.west
local old = s.find_entity("transport-belt", {44.5, 157.5})
assert(old, "belt at 44.5,157.5")
old.destroy()
local sp = assert(s.create_entity{name = "splitter", position = {45, 157.5}, direction = N, force = f}, "splitter")
sp.splitter_output_priority = "right"
local function put(name, x, y, d, extra)
  local spec = {name = name, position = {x, y}, direction = d, force = f}
  for k, v in pairs(extra or {}) do spec[k] = v end
  return assert(s.create_entity(spec), name .. " at " .. x .. "," .. y)
end
for _, pos in ipairs{{45.5, 141.5}, {43.5, 145.5}, {43.5, 149.5}, {45.5, 153.5}} do
  assert(s.find_entity("medium-electric-pole", pos)).destroy()
end
for y = 156.5, 135.5, -1 do put("transport-belt", 45.5, y, y == 135.5 and E or N) end
for x = 46.5, 47.5 do put("transport-belt", x, 135.5, E) end
local reclamation_loader = put("bulk-inserter", 48.5, 135.5, W)
local works = {day = 0}
local receiving_pad = {}
for x = 37, 54 do
  for y = 129, 132 do
    receiving_pad[#receiving_pad + 1] = {name = "concrete", position = {x, y}}
  end
end
s.set_tiles(receiving_pad, true)
works.staging = put("steel-chest", 38.5, 132.5, N)
f.add_chart_tag(s, {position = works.staging.position, text = "Yard freight staging"})
receiving_pad = {}
for x = 34, 42 do
  for y = 41, 47 do
    receiving_pad[#receiving_pad + 1] = {name = "concrete", position = {x, y}}
  end
end
s.set_tiles(receiving_pad, true)
f.add_chart_tag(s, {position = {37.5, 43.5}, icon = {type = "item", name = "stone-brick"}, text = "Works receiving dock"})
works.arrivals = put("steel-chest", 37.5, 45.5, N)
local wall_press = put("assembling-machine-2", 41.5, 135.5, N)
assert(f.recipes["stone-wall"].enabled)
wall_press.set_recipe("stone-wall")
put("medium-electric-pole", 42.5, 133.5, N)
storage.brick_dispatch = {crates = outpost.yard.brick_chests, reclamation_loader = reclamation_loader, works = works}
local reclamation = put("assembling-machine-2", 50.5, 135.5, N)
assert(f.technologies["landfill"]).researched = true
reclamation.set_recipe("landfill")
assert(f.recipes["landfill"].enabled and reclamation.get_recipe().name == "landfill")
put("fast-inserter", 52.5, 135.5, W)
put("steel-chest", 53.5, 135.5, N)
local freight_stock = put("steel-chest", 84.5, 85.5, N)
for _, stock in ipairs{{"logistic-robot", 80}, {"passive-provider-chest", 1}} do
  assert(freight_stock.insert{name = stock[1], count = stock[2]} == stock[2])
end
storage.fortress.mall.storage[#storage.fortress.mall.storage + 1] = freight_stock
f.add_chart_tag(s, {position = freight_stock.position, text = "Freight supplies"})

local function copper(p)
  return p.get_wire_connector(defines.wire_connector_id.pole_copper, true)
end
local grid = {assert(s.find_entity("medium-electric-pole", {47.5, 157.5}))}
for _, pos in ipairs{{46.5, 154.5}, {46.5, 149.5}, {46.5, 143.5}, {46.5, 138.5}, {53.5, 138.5}} do
  grid[#grid + 1] = put("medium-electric-pole", pos[1], pos[2], N)
end
local island = s.find_entities_filtered{name = "medium-electric-pole", area = {{39, 139}, {40, 156}}}
assert(#island == 6)
local island_members = {}
for _, pole in ipairs(island) do island_members[pole.unit_number] = true end
for _, pole in ipairs(island) do
  for _, wire in pairs(copper(pole).connections) do
    if not island_members[wire.target.owner.unit_number] then
      assert(copper(pole).disconnect_from(wire.target))
    end
  end
end
for i = 2, #grid do
  if not copper(grid[i]).is_connected_to(copper(grid[i - 1])) then
    assert(copper(grid[i]).connect_to(copper(grid[i - 1])))
  end
end
for _, pos in ipairs{{71.5, 117.5}, {67.5, 125.5}, {63.5, 133.5}, {59.5, 141.5}, {55.5, 149.5}} do
  assert(s.find_entity("medium-electric-pole", pos)).destroy()
end
assert(copper(assert(s.find_entity("medium-electric-pole", {39.5, 155.5}))).connect_to(copper(grid[1])))
for _, y in ipairs{131, 145, 159} do put("substation", 35, y, N) end
for x = 26, 32, 3 do
  for y = 125, 155, 3 do put("solar-panel", x, y, N) end
end
for _, y in ipairs{136, 151} do put("accumulator", 35, y, N).energy = 5000000 end
for _, chest in ipairs(storage.fortress.mall.storage) do
  for _, name in ipairs{"solar-panel", "accumulator"} do
    local count = chest.get_item_count(name)
    if count > 0 then assert(chest.remove_item{name = name, count = count} == count) end
  end
end

for _, chest in ipairs(outpost.yard.chests) do
  local inv = chest.get_inventory(defines.inventory.chest)
  for _, name in ipairs{"piercing-rounds-magazine", "repair-pack"} do
    local count = inv.get_item_count(name)
    if count > 0 then assert(inv.remove{name = name, count = count} == count) end
  end
end
for _, stock in ipairs{{158.5, "piercing-rounds-magazine", 1000}, {169.5, "piercing-rounds-magazine", 1000}, {160.5, "repair-pack", 200}, {167.5, "repair-pack", 200}} do
  local chest = assert(s.find_entity("steel-chest", {51.5, stock[1]}))
  assert(chest.insert{name = stock[2], count = stock[3]} == stock[3])
end
for _, chest in ipairs(outpost.quarry.ammo_chests) do chest.get_inventory(defines.inventory.chest).clear() end
local iron = 10000
for _, chest in ipairs(storage.fortress.mall.storage) do
  iron = iron - chest.insert{name = "iron-plate", count = iron}
  if iron == 0 then break end
end
assert(iron == 0, "no room for the store's iron")
for _, wagon in ipairs(outpost.wagons) do
  local inv = wagon.get_inventory(defines.inventory.cargo_wagon)
  for _, name in ipairs{"piercing-rounds-magazine", "repair-pack"} do
    local count = inv.get_item_count(name)
    if count > 0 then inv.remove{name = name, count = count} end
  end
end
remote.call("siege", "relock")
for _, chest in ipairs(storage.fortress.mall.storage) do
  for _, name in ipairs{"steam-engine", "boiler", "offshore-pump", "stone-furnace", "steel-furnace", "electric-furnace"} do
    local count = chest.get_item_count(name)
    if count > 0 then assert(chest.remove_item{name = name, count = count} == count) end
  end
end
for _, e in pairs(s.find_entities_filtered{name = {"stone-furnace", "steel-furnace"}, force = f}) do e.minable = false end
do
  local depot = storage.pc_evening
  local fixed = {depot.clock, depot.lamp, depot.handoff}
  for _, key in ipairs{"furnaces", "inputs", "outputs", "inserters", "poles"} do
    for _, e in ipairs(depot[key]) do fixed[#fixed + 1] = e end
  end
  for _, e in ipairs(fixed) do
    e.minable, e.destructible, e.rotatable = false, false, false
    e.operable = e.type == "electric-pole"
    for _, connector in pairs(e.get_wire_connectors(false)) do
      for _, wire in pairs(connector.connections) do
        if wire.origin == defines.wire_origin.player then
          assert(connector.connect_to(wire.target, false, defines.wire_origin.script))
          assert(connector.disconnect_from(wire.target, defines.wire_origin.player))
        end
      end
    end
  end
  storage.brick_dispatch.depot_fixtures = fixed
end
local bank = s.find_entities_filtered{name = "accumulator", force = f, area = {{150, -110}, {260, -30}}}
table.sort(bank, function(a, b)
  if a.position.y ~= b.position.y then return a.position.y < b.position.y end
  return a.position.x < b.position.x
end)
for i = storage.siege_bank_size + 1, #bank do bank[i].destroy() end
storage.night_raids = {
  at = 0.40,
  surge = {1, 1.2, 1.4},
  raid_count = 0,
  raids = {
    quarry = {nests = {{110, 288}, {250, 288}}, target = {25, 254}, composition = {{"medium-biter", 36}, {"big-biter", 14}, {"medium-spitter", 18}, {"big-spitter", 6}}},
    wall = {nests = {{250, 288}}, target = {150, 205}, composition = {{"big-biter", 30}, {"big-spitter", 20}}},
  },
}

storage.incident_tick = game.tick
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()
local w = storage.fortress_waves
w.log, w.members = {}, {}
w.next = game.tick + 90 * 60
for _, raid in ipairs(w.extra) do
  raid.log = {}
  raid.next = game.tick + 150 * 60
  raid.interval = 3 * 3600
end
local p = game.players[1]
p.teleport({87, 77})
p.zoom = 0.40
p.game_view_settings.show_entity_info = true
do
  assert(script.active_mods.base == '2.0.77')
  local denied = {'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui', 'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record', 'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint', 'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards', 'add_permission_group', 'delete_permission_group', 'edit_permission_group', 'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action'}
  local allowed = {'copy', 'activate_paste', 'setup_blueprint', 'setup_single_blueprint_record', 'open_mod_item', 'open_parent_of_opened_item', 'copy_opened_item', 'copy_large_opened_item'}
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do existing.set_allows_action(assert(defines.input_action[name], name), false) end
    for _, name in pairs(allowed) do existing.set_allows_action(assert(defines.input_action[name], name), true) end
  end
  for _, player in pairs(game.players) do
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end
game.tick_paused = true
