local M = {
  kit = {pipe = 3, ["pipe-to-ground"] = 1, pump = 5, ["transport-belt"] = 1},
}

function M.build(ctx, q)
  local N, E, S, W = defines.direction.north, defines.direction.east, defines.direction.south, defines.direction.west
  local function put(name, x, y, direction, key, operable)
    return ctx.put(name, x, y, direction or N, key and {key = key, operable = operable} or nil)
  end
  local function tank(key, x, y, direction, fluid, amount)
    local e = put("storage-tank", x, y, direction, key, not fluid)
    if fluid then e.fluidbox[1] = {name = fluid, amount = amount} end
    return e
  end
  local function machine(name, key, x, y, recipe)
    local e = put(name, x, y, N, key)
    assert(e.set_recipe(recipe) ~= false, recipe)
    return e
  end
  local pipes = {}
  local function line(x, y, xx, yy)
    assert(x == xx or y == yy)
    local dx, dy = xx == x and 0 or (xx > x and 1 or -1), yy == y and 0 or (yy > y and 1 or -1)
    while true do
      local key = x .. "," .. y
      if not pipes[key] then pipes[key] = put("pipe", x, y) end
      if x == xx and y == yy then return end
      x, y = x + dx, y + dy
    end
  end
  local function under(x, y, xx, yy)
    local d1, d2 = W, E
    if x == xx then d1, d2 = N, S end
    put("pipe-to-ground", x, y, d1)
    put("pipe-to-ground", xx, yy, d2)
  end
  local function connect(a, b)
    local copper = defines.wire_connector_id.pole_copper
    local ac, bc = a.get_wire_connector(copper, true), b.get_wire_connector(copper, true)
    if not ac.is_connected_to(bc) then assert(ac.connect_to(bc), "oil power backbone") end
  end

  local o = {boilers = {}, engines = {}, light_fuel = {}, gas_fuel = {}}
  q.oil = o
  o.crude = tank("oil-crude", -21.5, -11.5, E, "crude-oil", 25000)
  o.water = tank("oil-water", 26.5, -13.5, N, "water", 25000)
  o.crack_water = tank("oil-cracker-water", 8.5, -36.5, N, "water", 25000)
  o.heavy = tank("oil-heavy", 9.5, -21.5, N)
  o.light = tank("oil-light", 15.5, -31.5, N)
  o.gas = tank("oil-gas", 40.5, -22.5, N)
  o.refinery = machine("oil-refinery", "oil-refinery", 18.5, -21.5, "advanced-oil-processing")
  o.cracker = machine("chemical-plant", "oil-cracker", 10.5, -29.5, "heavy-oil-cracking")

  under(-19.5, -12.5, -10.5, -12.5)
  line(-9.5, -12.5, -9.5, -12.5)
  put("pipe-to-ground", -8.5, -12.5, W)
  line(1.5, -12.5, 6.5, -12.5)
  line(6.5, -12.5, 6.5, -15.5)
  line(6.5, -15.5, 7.5, -15.5)
  o.intake = put("pump", 9, -15.5, E, "oil-intake")
  line(10.5, -15.5, 19.5, -15.5)
  line(19.5, -15.5, 19.5, -18.5)

  line(17.5, -18.5, 17.5, -18.5)
  under(18.5, -18.5, 22.5, -18.5)
  line(23.5, -18.5, 23.5, -14.5)
  line(23.5, -14.5, 24.5, -14.5)

  line(16.5, -24.5, 12.5, -24.5)
  line(12.5, -24.5, 12.5, -20.5)
  line(12.5, -20.5, 11.5, -20.5)
  line(10.5, -19.5, 10.5, -17.5)
  line(10.5, -17.5, 5.5, -17.5)
  under(5.5, -16.5, 5.5, -11.5)
  line(5.5, -10.5, 5.5, -6.5)
  line(5.5, -6.5, 3.5, -6.5)
  o.heavy_handoff = put("pipe", 1.5, -6.5, N, "oil-heavy-handoff")

  line(7.5, -22.5, 6.5, -22.5)
  line(6.5, -22.5, 6.5, -23.5)
  line(6.5, -26.5, 6.5, -33.5)
  line(6.5, -33.5, 11.5, -33.5)
  line(11.5, -33.5, 11.5, -31.5)
  under(9.5, -34.5, 9.5, -32.5)
  line(9.5, -31.5, 9.5, -31.5)

  line(9.5, -27.5, 16.5, -27.5)
  line(18.5, -24.5, 18.5, -27.5)
  line(18.5, -27.5, 16.5, -27.5)
  line(14.5, -35.5, 14.5, -36.5)
  line(14.5, -36.5, 31.5, -36.5)
  for i, x in ipairs({22.5, 27.5, 32.5}) do
    o.light_fuel[i] = machine("chemical-plant", "oil-light-fuel-" .. i, x, -32.5, "solid-fuel-from-light-oil")
    line(x - 1, -35.5, x - 1, -34.5)
    put("inserter", x, -30.5, N)
  end

  line(20.5, -24.5, 30.5, -24.5)
  line(33.5, -24.5, 33.5, -24.5)
  under(34.5, -24.5, 37.5, -24.5)
  line(38.5, -24.5, 38.5, -23.5)
  line(39.5, -24.5, 39.5, -24.5)
  line(39.5, -27.5, 40.5, -27.5)
  under(40.5, -35.5, 40.5, -28.5)
  line(37.5, -36.5, 42.5, -36.5)
  for i, x in ipairs({38.5, 43.5}) do
    o.gas_fuel[i] = machine("chemical-plant", "oil-gas-fuel-" .. i, x, -32.5, "solid-fuel-from-petroleum-gas")
    line(x - 1, -35.5, x - 1, -34.5)
    put("inserter", x, -30.5, N)
  end

  for x = 22.5, 35.5 do put("transport-belt", x, -29.5, E) end
  for x = 37.5, 43.5 do put("transport-belt", x, -29.5, W) end
  for y = -28.5, -4.5 do put("transport-belt", 36.5, y, S) end
  o.restart_coal = put("wooden-chest", 34.5, -22.5, N, "oil-restart-coal", true)
  assert(o.restart_coal.insert{name = "coal", count = 24} == 24)

  line(28.5, -12.5, 33.5, -12.5)
  line(33.5, -12.5, 33.5, -19.5)
  under(34.5, -19.5, 37.5, -19.5)
  line(38.5, -19.5, 38.5, -19.5)
  line(38.5, -14.5, 38.5, -14.5)
  line(38.5, -12.5, 38.5, -12.5)
  line(38.5, -8.5, 38.5, -6.5)
  for i, y in ipairs({-16.5, -10.5, -4.5}) do
    local b = put("boiler", 39, y, E, "oil-boiler-" .. i, true)
    assert(b.get_fuel_inventory().insert{name = "coal", count = 16} == 16)
    local stoker = put("burner-inserter", 37.5, y, W)
    assert(stoker.get_fuel_inventory().insert{name = "coal", count = 1} == 1)
    o.boilers[i] = b
    line(40.5, y, 40.5, y)
    for j = 1, 2 do
      o.engines[#o.engines + 1] = put("steam-engine", 43.5 + (j - 1) * 5, y, E, "oil-engine-" .. i .. "-" .. j)
    end
  end

  local grid = {}
  for i, v in ipairs({{13,-30}, {23,-27}, {31,-26}, {43,-26}, {43,-13}, {31,-3}, {15,-17}, {10,-5}}) do
    grid[i] = put("substation", v[1], v[2], N, "oil-grid-" .. i)
  end
  for _, v in ipairs({{1,2}, {2,3}, {3,4}, {4,5}, {5,6}, {2,7}, {7,8}}) do connect(grid[v[1]], grid[v[2]]) end
  o.power, o.bridge_power = grid[6], grid[8]
  ctx.tag(-19.5, -13.5, "Crude transfer", "oil-refinery")
  ctx.tag(5.5, -24.5, "Cracker reserve pump", "pump")
  ctx.tag(14.5, -34.5, "Light oil reserve pump", "pump")
  ctx.tag(16.5, -29.5, "Light oil inlet pump", "pump")
  ctx.tag(39.5, -26.5, "Petroleum gas reserve pump", "pump")
  ctx.tag(32.5, -24.5, "Petroleum gas inlet pump", "pump")
  ctx.tag(2.5, -5.5, "Heavy oil to mainland", "flamethrower-turret")
  ctx.tag(35.5, -31.5, "Shared boiler fuel", "solid-fuel")
  ctx.tag(34.5, -21.5, "Restart coal", "coal")
end

return M
