local factory = {}
local D = defines.direction

function factory.setup(ctx)
  local put = ctx.put
  local cell = {iron_furnaces = {}, copper_furnaces = {}, steel_furnaces = {}, surge_furnaces = {}}
  for _, recipe in ipairs({"steel-plate", "processing-unit", "low-density-structure", "rocket-fuel", "rocket-part"}) do
    ctx.force.recipes[recipe].enabled = true
  end
  local function chest(x, y, item, count)
    local entity = put("steel-chest", x, y)
    if item then
      assert(entity.insert{name = item, count = count} == count)
    end
    return entity
  end
  local function arm(x, y, direction)
    return put("fast-inserter", x, y, (direction + D.south) % (2 * D.south))
  end
  local function belts(x, y, dx, dy, count, direction)
    for i = 0, count - 1 do
      put("fast-transport-belt", x + dx * i, y + dy * i, direction)
    end
  end
  local function furnace(x, y)
    local entity = put("electric-furnace", x, y)
    local modules = entity.get_module_inventory()
    modules.insert{name = "speed-module-3", count = 1}
    modules.insert{name = "efficiency-module-3", count = 1}
    arm(x - 2, y, D.east)
    arm(x + 2, y, D.east)
    return entity
  end
  local function assembler(x, y, recipe, direction, speed)
    local entity = put("assembling-machine-3", x, y, direction)
    entity.set_recipe(recipe)
    entity.direction = direction
    assert(entity.get_recipe().name == recipe)
    local modules = entity.get_module_inventory()
    modules.insert{name = "speed-module-3", count = speed}
    modules.insert{name = "efficiency-module-3", count = 4 - speed}
    return entity
  end
  local function tank_feed(x, y, pipe_x, pipe_y, fluid, amount)
    local tank = put("storage-tank", x, y)
    tank.fluidbox[1] = {name = fluid, amount = amount}
    put("pipe", pipe_x, pipe_y)
  end

  cell.iron_input = chest(28.5, -20.5)
  cell.copper_input = chest(28.5, 19.5)
  arm(29.5, -20.5, D.east)
  arm(29.5, 19.5, D.east)
  arm(28.5, 18.5, D.north)
  belts(28.5, 17.5, 1, 0, 2, D.east)
  belts(30.5, -20.5, 0, 1, 8, D.south)
  belts(30.5, 19.5, 0, -1, 14, D.north)
  for _, y in ipairs({-17.5, -13.5}) do
    table.insert(cell.iron_furnaces, furnace(33.5, y))
    table.insert(cell.steel_furnaces, furnace(39.5, y))
  end
  for _, y in ipairs({6.5, 10.5, 14.5, 18.5}) do
    table.insert(cell.copper_furnaces, furnace(33.5, y))
  end
  belts(36.5, -17.5, 0, 1, 5, D.south)
  belts(42.5, -17.5, 0, 1, 19, D.south)
  belts(42.5, 1.5, -1, 0, 4, D.west)
  belts(36.5, 18.5, 0, -1, 15, D.north)

  cell.lds = assembler(39.5, 4.5, "low-density-structure", D.north, 2)
  arm(37.5, 4.5, D.east)
  arm(37.5, 5.5, D.east)
  arm(39.5, 2.5, D.south)
  chest(40.5, 7.5, "plastic-bar", 2800)
  arm(40.5, 6.5, D.north)
  arm(41.5, 4.5, D.east)
  chest(42.5, 4.5)
  arm(43.5, 4.5, D.east)

  cell.processing = assembler(48.5, -8.5, "processing-unit", D.north, 1)
  tank_feed(47.5, -12.5, 48.5, -10.5, "sulfuric-acid", 3200)
  chest(45.5, -8.5, "electronic-circuit", 4800)
  arm(46.5, -8.5, D.east)
  chest(45.5, -9.5, "electronic-circuit", 4800)
  arm(46.5, -9.5, D.east)
  chest(51.5, -8.5, "advanced-circuit", 960)
  arm(50.5, -8.5, D.west)
  arm(48.5, -6.5, D.south)
  chest(48.5, -5.5)
  arm(48.5, -4.5, D.south)

  cell.fuel = assembler(48.5, 9.5, "rocket-fuel", D.south, 2)
  tank_feed(49.5, 13.5, 48.5, 11.5, "light-oil", 4800)
  chest(51.5, 9.5, "solid-fuel", 2400)
  arm(50.5, 9.5, D.west)
  arm(48.5, 7.5, D.north)
  chest(48.5, 6.5)
  arm(48.5, 5.5, D.north)
  cell.silo = put("rocket-silo", 48.5, 0.5)

  cell.surge_feed = put("fast-inserter", 28.5, 20.5, D.north)
  belts(28.5, 21.5, 1, 0, 2, D.east)
  belts(30.5, 21.5, 0, 1, 7, D.south)
  for _, y in ipairs({23.5, 27.5}) do
    table.insert(cell.surge_furnaces, furnace(33.5, y))
  end
  belts(36.5, 23.5, 0, 1, 4, D.south)
  belts(36.5, 27.5, 0, 0, 1, D.east)
  cell.surge_wire = assembler(39.5, 27.5, "copper-cable", D.north, 1)
  arm(37.5, 27.5, D.east)
  arm(41.5, 27.5, D.east)
  cell.wire_output = chest(42.5, 27.5)
  factory.set_surge(cell, false)

  cell.power_input = put("medium-electric-pole", 29.5, -0.5, nil, {configurable = true})
  for _, position in ipairs({{37, 0}, {29, -14}, {29, 13}, {39, -9}, {45, -11}, {44, 11}, {39, 21}}) do
    put("substation", position[1], position[2])
  end

  ctx.label(28.5, -22, "IRON ORE IN")
  ctx.label(27, 19.5, "COPPER ORE IN")
  ctx.label(29.5, -2, "FACTORY GRID")
  ctx.label(42.5, 29, "SURGE CABLE EXPORT")
  return cell
end

function factory.set_surge(cell, enabled)
  cell.surge_feed.active = enabled
  cell.surge_wire.active = enabled
  for _, furnace in ipairs(cell.surge_furnaces) do
    furnace.active = enabled
  end
end

local function finished(entities)
  local total = 0
  for _, entity in ipairs(entities) do
    if entity.valid then
      total = total + entity.products_finished
    end
  end
  return total
end

function factory.metrics(cell)
  local silo = cell.silo
  local rocket_parts = silo.valid and silo.force.get_item_production_statistics(silo.surface).get_input_count("rocket-part") or 0
  return {
    iron_plate = finished(cell.iron_furnaces),
    steel_plate = finished(cell.steel_furnaces),
    copper_plate = finished(cell.copper_furnaces),
    surge_copper_plate = finished(cell.surge_furnaces),
    surge_copper_cable = 2 * finished({cell.surge_wire}),
    low_density_structure = finished({cell.lds}),
    processing_unit = finished({cell.processing}),
    rocket_fuel = finished({cell.fuel}),
    rocket_part = rocket_parts,
  }
end

return factory
