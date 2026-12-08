local Rail = {}
local d = defines.direction

local function entity(surface, name, x, y, direction, orientation)
  local value = assert(surface.create_entity{
    name = name, position = {x, y}, force = "player", direction = direction,
    orientation = orientation,
  }, ("could not place %s at (%s, %s)"):format(name, x, y))
  value.minable = false
  return value
end

local function stop(put, name, x, y, direction)
  local value = put("train-stop", x, y, direction)
  assert(value.connected_rail, name .. " has no connected rail")
  value.backer_name = name
  value.trains_limit = 1
  return value
end

local function signals(put, x, y, to_east, to_west)
  local east = put(to_east, x, y + 1.5, d.west)
  local west = put(to_west, x, y - 1.5, d.east)
  assert(#east.get_connected_rails() > 0 and #west.get_connected_rails() > 0)
end

local function arm(put, name, item, x, y, direction)
  local value = put(name, x, y, direction)
  value.operable = false
  value.use_filters = true
  value.set_filter(1, item)
  if name == "burner-inserter" then
    value.get_fuel_inventory().insert{name = "coal", count = 1}
  end
  return value
end

local function chest(put, x, y, limit)
  local value = put("steel-chest", x, y)
  value.operable = false
  value.get_inventory(defines.inventory.chest).set_bar(limit + 1)
  return value
end

local function freight_train(surface, refs, west, east, y)
  local x = west.position.x
  local a = entity(surface, "locomotive", x + 3, y, nil, 0.75)
  local wagon = entity(surface, "cargo-wagon", x + 10, y, nil, 0.75)
  local b = entity(surface, "locomotive", x + 17, y, nil, 0.25)
  local train = a.train
  assert(#train.carriages == 3 and wagon.train == train and b.train == train)
  wagon.operable = false
  local cargo = wagon.get_inventory(defines.inventory.cargo_wagon)
  cargo.set_bar(y == -11 and 3 or 5)
  if y ~= -11 then
    for i = 1, 4 do cargo.set_filter(i, i <= 2 and "iron-plate" or "copper-plate") end
  end
  for _, locomotive in ipairs{a, b} do
    locomotive.get_fuel_inventory().insert{name = "coal", count = 4}
    table.insert(refs.locomotives, locomotive)
  end
  train.schedule = {current = 1, records = {
    {station = west.backer_name, wait_conditions = {{type = "full", compare_type = "and"}}},
    {station = east.backer_name, wait_conditions = {{type = "empty", compare_type = "and"}}},
  }}
  table.insert(refs.trains, train)
  table.insert(refs.wagons, wagon)
  train.manual_mode = false
end

function Rail.build(surface)
  local refs = {fixed = {}, trains = {}, wagons = {}, locomotives = {}, feeders = {}, receivers = {}}
  local function put(name, x, y, direction)
    local value = entity(surface, name, x, y, direction)
    value.rotatable = false
    value.destructible = false
    table.insert(refs.fixed, value)
    return value
  end

  local tiles = {}
  for x = -12, 12 do
    for y = -62, -3 do
      tiles[#tiles + 1] = {name = y >= -13 and y <= -10 and "landfill" or "water", position = {x, y}}
    end
  end
  surface.set_tiles(tiles)

  for x = -93, 77, 2 do
    if x ~= 1 then put("straight-rail", x, -11, d.east) end
  end
  for x = -93, -39, 2 do put("straight-rail", x, -17, d.east) end
  put("curved-rail-a", -36, -17, 6)
  put("half-diagonal-rail", -31, -15, 6)
  put("half-diagonal-rail", -27, -13, 6)
  put("curved-rail-a", -22, -11, 14)

  signals(put, -49.5, -11, "rail-chain-signal", "rail-signal")
  signals(put, -49.5, -17, "rail-chain-signal", "rail-signal")
  local east_approach = put("rail-chain-signal", 17.5, -12.5, d.east)
  assert(#east_approach.get_connected_rails() > 0)

  local west_coal = stop(put, "West Coal Loading", -83, -13, d.west)
  local west_metal = stop(put, "West Metals Loading", -83, -19, d.west)
  local east = stop(put, "East Plant Receiving", 69, -9, d.east)
  refs.stops = {coal = west_coal, metals = west_metal, east = east}

  for _, row in ipairs{
    {"coal", -74.5, -11}, {"coal", -73.5, -11}, {"coal", -72.5, -11},
    {"iron-plate", -74.5, -17}, {"iron-plate", -73.5, -17},
    {"copper-plate", -72.5, -17}, {"copper-plate", -71.5, -17},
  } do
    local item, x, y = row[1], row[2], row[3]
    local stock = chest(put, x, y + 2.5, 40)
    local count = ({coal = 1200, ["iron-plate"] = 2100, ["copper-plate"] = 900})[item]
    assert(stock.insert{name = item, count = count} == count)
    refs.feeders[item] = refs.feeders[item] or {}
    local slow = item == "copper-plate" and #refs.feeders[item] == 0
    local loader = arm(put, slow and "inserter" or "fast-inserter", item, x, y + 1.5, d.south)
    table.insert(refs.feeders[item], loader)
  end
  for _, row in ipairs{
    {"coal", 57.5, "burner-inserter"}, {"coal", 58.5, "burner-inserter"},
    {"iron-plate", 59.5, "fast-inserter"}, {"copper-plate", 60.5, "fast-inserter"},
    {"coal", 61.5, "burner-inserter"},
  } do
    local item, x, name = row[1], row[2], row[3]
    refs.receivers[item] = refs.receivers[item] or {}
    table.insert(refs.receivers[item], chest(put, x, -8.5, 1))
    arm(put, name, item, x, -9.5, d.north)
  end

  put("medium-electric-pole", -73.5, -12.5)
  put("medium-electric-pole", -79.5, -10.5)
  put("medium-electric-pole", -79.5, -4.5)
  for _, x in ipairs{-76.5, -73.5, -70.5} do
    for _, y in ipairs{-5.5, -2.5} do put("solar-panel", x, y) end
  end
  for _, x in ipairs{-77, -75, -73, -71} do put("accumulator", x, 1) end
  refs.east_power = put("medium-electric-pole", 62.5, -6.5)

  freight_train(surface, refs, west_coal, east, -11)
  freight_train(surface, refs, west_metal, east, -17)
  return refs
end

return Rail
