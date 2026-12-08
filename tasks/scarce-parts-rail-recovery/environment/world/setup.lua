local player = game.players[1]
if player.controller_type == defines.controllers.cutscene then
  player.exit_cutscene()
end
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
    'delete_blueprint_record',
    'delete_blueprint_library',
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
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end

local s, f = game.surfaces[1], game.forces.player
local d = defines.direction
local coal = {name = "coal", count = 100000}

for _, area in ipairs({{{-67, -50}, {-64, -20}}, {{-111, 27}, {-110, 30}}, {{43, 106}, {58, 109}}}) do
  for _, chest in pairs(s.find_entities_filtered{area = area, name = "steel-chest"}) do
    local inv = chest.get_inventory(defines.inventory.chest)
    inv.remove(coal)
    if chest.position.x > 0 then
      inv.set_bar()
      assert(inv.insert{name = "coal", count = 36} == 36)
    end
    if chest.position.y < 0 then inv.set_bar(2) end
  end
end
local coal_paths = {{{-115, -60}, {-55, 32}}, {{9, 105}, {58, 118}}}
for _, area in ipairs(coal_paths) do
  for _, belt in pairs(s.find_entities_filtered{area = area, type = {"transport-belt", "underground-belt", "splitter"}}) do
    for i = 1, belt.get_max_transport_line_index() do belt.get_transport_line(i).remove_item(coal) end
  end
  for _, inserter in pairs(s.find_entities_filtered{area = area, type = "inserter"}) do
    local held = inserter.held_stack
    if held.valid_for_read and held.name == "coal" then held.clear() end
  end
end
for _, chest in ipairs(s.find_entities_filtered{area = {{270,95},{276,96}}, name = "steel-chest"}) do
  chest.get_inventory(defines.inventory.chest).remove(coal)
end
local plant_hopper = assert(s.find_entity("steel-chest", {278.5,30.5})).get_inventory(defines.inventory.chest)
plant_hopper.remove(coal)
assert(plant_hopper.insert{name = "coal", count = 2400} == 2400)
for _, locomotive in pairs(s.find_entities_filtered{type = "locomotive", force = f}) do
  local fuel = locomotive.get_fuel_inventory()
  fuel.clear()
  fuel.insert{name = "coal", count = 150}
end

assert(f.add_chart_tag(s, {position = {19, 119}, text = "Old drill row — stripping the shared seam"}))
assert(f.add_chart_tag(s, {position = {20, 124}, text = "Reserve feeder — same seam"}))
assert(f.add_chart_tag(s, {position = {50, 107}, text = "Coal Load — stock on hand"}))
assert(f.add_chart_tag(s, {position = {-113, 31}, text = "Fixed fuel crossover — opens and closes on its own cycle"}))
assert(f.add_chart_tag(s, {position = {296, 36}, text = "Fixed demand banks — add plant load in pulses"}))
assert(f.add_chart_tag(s, {position = {-124, 9}, text = "Fixed iron approach signal — held red on its own cycle"}))
assert(f.add_chart_tag(s, {position = {278, 30}, text = "Steam reserve — running low"}))
s.set_tiles({
  {name = "hazard-concrete-left", position = {-114, 31}},
  {name = "hazard-concrete-left", position = {-113, 31}},
}, false)

local function build(name, x, y)
  assert(s.create_entity{name = name, position = {x, y}, direction = d.north, force = f},
    name .. " at " .. x .. "," .. y)
end
for _, bank in ipairs({
  {-93.5, 50.5, 6},
  {186.5, -11.5, 6},
  {248.5, 61.5, 1},
}) do
  for i = 0, 3 do
    local x, y = bank[1] + i * bank[3], bank[2]
    for row = 1, 3 do
      build("fast-inserter", x, y + row * 2 - 1)
      build("steel-chest", x, y + row * 2)
    end
    if bank[3] == 6 or i == 0 then build("medium-electric-pole", x - 1, y + 3) end
    if bank[3] == 1 and i == 3 then build("medium-electric-pole", x + 1, y + 3) end
  end
end
for _, furnace in pairs(s.find_entities_filtered{area = {{-118, 32}, {-111, 60}}, name = "steel-furnace", force = f}) do
  assert(furnace.get_fuel_inventory().insert{name = "coal", count = 4} == 4)
end

local west_train = assert(s.find_entity("locomotive", {-132, 1})).train
assert(west_train.group == "Copper ore")
for _, car in ipairs(west_train.carriages) do assert(car.destroy()) end

local east_engine = assert(s.find_entity("locomotive", {148, 1}))
local helper = {name = "locomotive", position = {127, 1}, direction = d.west, force = f}
assert(s.can_place_entity(helper), "copper helper would collide")
local copper_helper = assert(s.create_entity(helper))
assert(copper_helper.train == east_engine.train and #east_engine.train.carriages == 4)
east_engine.train.group = "Copper ore"
east_engine.train.manual_mode = false
assert(copper_helper.get_fuel_inventory().insert{name = "coal", count = 150} == 150)

local coal_engine = {name = "locomotive", position = {280, 93}, direction = d.east, force = f}
assert(s.can_place_entity(coal_engine), "surviving coal engine would collide")
local remaining = assert(s.create_entity(coal_engine))
assert(#remaining.train.carriages == 3)
remaining.train.group = "Coal"
remaining.train.manual_mode = true
assert(remaining.get_fuel_inventory().insert{name = "coal", count = 150} == 150)
for _, wagon in ipairs(remaining.train.cargo_wagons) do wagon.remove_item(coal) end
local schedule = remaining.train.get_schedule()
local stops = schedule.get_records()
for _, stop in ipairs(stops) do
  if stop.station == "Coal Load" then
    table.insert(stop.wait_conditions, {type = "time", compare_type = "or", ticks = 2400})
  elseif stop.station == "Coal Drop" then
    assert(stop.wait_conditions[1].type == "item_count")
    stop.wait_conditions[1].condition.constant = 230
  end
end
schedule.set_records(stops)

for x = 22.5, 28.5, 2 do
  assert(s.find_entity("storage-chest", {x, 50.5})).get_inventory(defines.inventory.chest).clear()
end
local main = game.players[1].get_main_inventory()
main.remove{name = "burner-mining-drill", count = 1}
main.remove{name = "stone-furnace", count = 1}
assert(game.players[1].teleport({24.5, 48.5}, s))
f.recipes["locomotive"].enabled = false
f.recipes["burner-mining-drill"].enabled = false
f.recipes["electric-mining-drill"].enabled = false
f.technologies["electric-mining-drill"].enabled = false
assert(f.technologies["railway"].researched)

for _, drill in ipairs(s.find_entities_filtered{name = "electric-mining-drill", force = f}) do
  local x, y = drill.position.x, drill.position.y
  local disused_iron = x >= -15 and x <= 16 and y >= -180 and y <= -162
  local old_coal = x >= 7 and x <= 31 and y >= 105 and y <= 118
  if not drill.mining_target or disused_iron or old_coal then
    assert(drill.destroy())
  end
end

local function place(name, x, y, direction)
  local spec = {name = name, position = {x, y}, direction = direction, force = f}
  assert(s.can_place_entity(spec), name .. " blocked at " .. x .. "," .. y)
  return assert(s.create_entity(spec))
end
for x = 131.5, 136.5 do
  place("bulk-inserter", x, -0.5, d.south)
  place("steel-chest", x, -1.5, d.north)
  place("bulk-inserter", x, -2.5, d.south)
  place("transport-belt", x, -3.5, d.east)
end
place("medium-electric-pole", 130.5, -1.5, d.north)
for _, arm in ipairs(s.find_entities_filtered{area = {{130,-1},{144,0}}, name = "bulk-inserter"}) do
  arm.set_filter(1, "copper-ore")
  arm.use_filters = true
end
place("transport-belt", -135.5, -3.5, d.east)
for _, bay in ipairs({
  {263.5, -153.5, d.west, 262.5},
  {-134.5, -3.5, d.east, -128.5},
}) do
  local first, y, direction, pole = table.unpack(bay)
  for x = first, first + 5 do
    place("transport-belt", x, y, direction)
    place("bulk-inserter", x, y + 1, d.north)
    place("steel-chest", x, y + 2, d.north).get_inventory(defines.inventory.chest).set_bar(3)
    place("bulk-inserter", x, y + 3, d.north)
  end
  place("medium-electric-pole", pole, y + 2, d.north)
end
for x = 263.5, 268.5 do
  place("bulk-inserter", x, 94.5, d.north)
  place("steel-chest", x, 95.5, d.north)
  place("bulk-inserter", x, 96.5, d.north)
end
for x = 263.5, 269.5 do place("transport-belt", x, 97.5, d.east) end

local map = s.map_gen_settings
map.autoplace_controls.coal = {frequency = 0, size = 0, richness = 0}
s.map_gen_settings = map
for _, e in ipairs(s.find_entities_filtered{name = "coal", type = "resource"}) do e.destroy() end
for _, e in ipairs(s.find_entities_filtered{area = {{6, 113}, {33, 127}}, type = "tree"}) do e.destroy() end
for _, e in ipairs(s.find_entities_filtered{area = {{7, 114}, {32, 127}}, type = "electric-pole"}) do e.destroy() end
for y = 113.5, 124.5 do
  local belt = s.find_entity("transport-belt", {32.5, y})
  if belt then
    belt.direction = d.north
  else
    place("transport-belt", 32.5, y, d.north)
  end
end
for x = 8.5, 31.5 do
  for _, y in ipairs({117.5, 124.5}) do
    local belt = s.find_entity("transport-belt", {x, y})
    if belt then belt.direction = d.east else place("transport-belt", x, y, d.east) end
  end
end
for _, area in ipairs({{{8, 117}, {33, 118}}, {{32, 112}, {33, 118}},
    {{32, 112}, {36, 113}}, {{35, 109}, {36, 113}}, {{35, 109}, {57, 110}}}) do
  for _, belt in ipairs(s.find_entities_filtered{area = area, name = "transport-belt", force = f}) do
    local pos, direction = belt.position, belt.direction
    belt.destroy()
    place("fast-transport-belt", pos.x, pos.y, direction)
  end
end
for x = 10.5, 28.5, 6 do
  local beacon = place("beacon", x, 115.5, d.north)
  assert(beacon.get_module_inventory().insert{name = "speed-module", count = 1} == 1)
end
for x = 10.5, 28.5, 6 do
  for ox = -2, 2 do
    for y = 120.5, 121.5 do
      assert(s.create_entity{name = "coal", position = {x + ox, y}, amount = 90})
    end
  end
  local lean = (x - 10.5) % 12 == 0
  for ox = lean and -2 or 0, lean and 0 or 2 do
    assert(s.create_entity{name = "coal", position = {x + ox, 119.5}, amount = 240})
  end
  local drill = place("electric-mining-drill", x, 119.5, d.north)
  assert(drill.get_module_inventory().insert{name = "speed-module-3", count = 1} == 1)
end
for _, pos in ipairs({
  {7.5, 113.5}, {14.5, 113.5}, {21.5, 113.5}, {28.5, 113.5}, {36.5, 113.5}, {39.5, 110.5},
  {7.5, 119.5}, {13.5, 119.5}, {19.5, 119.5}, {25.5, 119.5}, {31.5, 119.5}, {33.5, 120.5},
  {10.5, 125.5}, {17.5, 125.5}, {24.5, 125.5}, {31.5, 125.5},
}) do
  if not s.find_entity("medium-electric-pole", pos) then place("medium-electric-pole", pos[1], pos[2], d.north) end
end
assert(s.find_entity("steel-chest", {273.5, 95.5}).insert{name = "coal", count = 550} == 550)

remote.call("scarceparts", "build_fixed")
storage.incident_tick = game.tick
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()
game.speed = 1
game.tick_paused = true
