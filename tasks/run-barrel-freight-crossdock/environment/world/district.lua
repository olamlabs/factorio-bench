local s, f = game.surfaces[1], game.forces.player
local d, w = defines.direction, defines.wire_connector_id
local goods = {"piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel"}
s.daytime = 0
f.technologies["physical-projectile-damage-7"].level = 7
f.reset_technology_effects()
for _, old in ipairs(f.find_chart_tags(s)) do old.destroy() end

local function put(name, x, y, direction, mode)
  local e = s.create_entity{name = name, position = {x, y}, direction = direction, force = f, type = mode}
  assert(e, ("%s at %s,%s"):format(name, x, y))
  return e
end

local function fix(e)
  e.operable, e.minable_flag, e.rotatable, e.destructible = false, false, false, false
  return e
end

local function stock(entity, name, count)
  assert(entity.insert{name = name, count = count} == count, name)
end

local function request(x, y, orders)
  local box = put("requester-chest", x, y)
  local sections = box.get_logistic_sections()
  local section = sections.get_section(1) or sections.add_section()
  for i, order in ipairs(orders) do
    section.set_slot(i, {value = {type = "item", name = order[1], quality = "normal"}, min = order[2]})
    assert(section.get_slot(i).min == order[2], order[1])
  end
  return box
end

local function tag(text, x, y, icon)
  assert(f.add_chart_tag(s, {position = {x, y}, text = text, icon = icon and {type = "item", name = icon}}))
end

local function pave(x1, y1, x2, y2, name)
  local tiles = {}
  for y = y1, y2 do
    for x = x1, x2 do tiles[#tiles + 1] = {name = name or "refined-concrete", position = {x, y}} end
  end
  s.set_tiles(tiles, true, false, true, false)
end

local function link(a, aw, b, bw)
  assert(a.get_wire_connector(aw, true).connect_to(b.get_wire_connector(bw, true), false))
end

s.request_to_generate_chunks({192, -365}, 7)
s.force_generate_chunk_requests()
for _, e in ipairs(s.find_entities_filtered{area = {{28, -440}, {365, -270}}, type = {"tree", "cliff", "simple-entity", "resource"}}) do
  e.destroy()
end
for _, e in ipairs(s.find_entities_filtered{force = "enemy", area = {{-64, -523}, {448, -231}}}) do e.destroy() end
pave(33, -368, 346, -363)
for x = 34, 340, 2 do put("straight-rail", x, -366, d.east) end

local function stop(name, x, heading)
  local y = heading == d.west and -367 or -363
  local e = put("train-stop", x, y, heading)
  assert(e.connected_rail, name)
  e.backer_name = name
  e.trains_limit = 1
  return e
end

stop("Cross-dock", 79, d.west)
stop("Cross-dock barrels", 109, d.east)
stop("Reserve fuel", 45, d.west)
local ref = {
  {name = "Quarry", x = 161, icon = "stone-wall", order = {54, 24, 40, 9, 24}, fluid = "water", seed = 1800, surge = 27},
  {name = "Relay", x = 233, icon = "repair-pack", order = {43, 38, 24, 7, 38}, fluid = "lubricant", seed = 2400, surge = 22},
  {name = "Breakwater", x = 329, icon = "piercing-rounds-magazine", order = {76, 25, 31, 8, 27}, fluid = "light-oil", seed = 3000, surge = 38},
}
local PERIOD, SWING = 7200, 24

local function counters(x, y)
  local c = {}
  c.counter = put("arithmetic-combinator", x, y, d.north)
  c.counter.get_or_create_control_behavior().parameters = {
    first_signal = {type = "virtual", name = "signal-C"}, operation = "+", second_constant = 1,
    output_signal = {type = "virtual", name = "signal-C"}}
  link(c.counter, w.combinator_input_red, c.counter, w.combinator_output_red)
  c.cycle = put("arithmetic-combinator", x + 2, y, d.north)
  c.cycle.get_or_create_control_behavior().parameters = {
    first_signal = {type = "virtual", name = "signal-C"}, operation = "%", second_constant = PERIOD,
    output_signal = {type = "virtual", name = "signal-M"}}
  link(c.counter, w.combinator_output_red, c.cycle, w.combinator_input_red)
  for _, e in pairs(c) do fix(e) end
  return c
end

local function sink(c, x, y, direction, drop, good, count)
  local arm = fix(put("fast-inserter", x, y, direction))
  arm.inserter_stack_size_override = 1
  arm.use_filters = true
  arm.set_filter(1, good)
  local behavior = arm.get_or_create_control_behavior()
  behavior.circuit_enable_disable = true
  behavior.circuit_condition = {first_signal = {type = "virtual", name = "signal-M"}, comparator = "<",
                                constant = (count - 1) * SWING + 12}
  link(c.cycle, w.combinator_output_green, arm, w.circuit_green)
  local drain = put("infinity-chest", drop[1], drop[2])
  drain.remove_unfiltered_items = true
  fix(drain)
  return arm
end

for _, site in ipairs(ref) do
  local x = site.x
  stop(site.name .. " receiving", x, d.east)
  pave(x - 18, -363, x + 1, -351, "refined-hazard-concrete-left")
  tag(site.name .. " dispatch", x - 8, -356, site.icon)
  local c = counters(x - 5.5, -360)
  for i, name in ipairs(goods) do
    local chest = put("steel-chest", x - 12.5 + i, -362.5)
    stock(chest, name, site.order[i] * 2)
    local arm = put("fast-inserter", x - 12.5 + i, -363.5, d.north)
    arm.use_filters = true
    arm.set_filter(1, goods[i % 5 + 1])
    sink(c, x - 12.5 + i, -361.5, d.north, {x - 12.5 + i, -360.5}, name, site.order[i])
  end
  put("substation", x - 13, -355)
  put("substation", x - 9, -359)
  local tank = fix(put("storage-tank", x - 6.5, -354.5, d.north))
  assert(tank.insert_fluid{name = site.fluid, amount = site.seed} == site.seed)
  local rx = x - 14.5
  local unpacker = fix(put("assembling-machine-3", rx, -359.5, d.north))
  assert(unpacker.set_recipe("empty-" .. site.fluid .. "-barrel"))
  for offset = 0, 7 do fix(put("pipe", rx + offset, -357.5)) end
  fix(put("pipe", rx + 7, -356.5))
  put("express-transport-belt", rx - 3, -359.5, d.north)
  put("express-underground-belt", rx - 3, -360.5, d.north, "input")
  put("express-underground-belt", rx - 3, -368.5, d.north, "output")
  for offset = -3, 2 do put("express-transport-belt", rx + offset, -369.5, d.east) end
  put("substation", rx - 4.5, -360)
  fix(put("pump", x - 5.5, -352, d.south))
  local outfall = fix(put("infinity-pipe", x - 5.5, -350.5))
  outfall.set_infinity_pipe_filter{name = site.fluid, percentage = 0, mode = "exactly"}
end

pave(36, -391, 107, -368)
tag("Cross-dock: loading banks A / B", 84, -373, "cargo-wagon")
tag("Reserve fuel", 51, -371, "solid-fuel")
tag("Maintenance stores", 73, -379, "decider-combinator")
tag("Last coal seam", 98, -370, "coal")
tag("Bank A disconnect", 72, -375, "power-switch")
tag("Cross-dock barrel plant and berth", 104, -361, "barrel")
local supply = {3100, 1900, 2250, 500, 1900}
local bank_b = {240, 180, 180, 120, 180}
for i, name in ipairs(goods) do
  local x = 85.5 + i
  stock(put("steel-chest", x, -367.5), name, supply[i])
  put("fast-inserter", x, -366.5, (i == 2 or i == 4) and d.south or d.north)
  stock(request(x, -362.5, {{name, bank_b[i]}}), name, bank_b[i])
end
for _, x in ipairs{82.5, 92.5, 96.5, 104.5} do
  stock(request(x, -362.5, {{"solid-fuel", 150}}), "solid-fuel", 75)
end

local battery = put("substation", 59, -375)
local bank = put("substation", 89, -374)
local power = put("power-switch", 72, -375)
local conn = defines.wire_connector_id
assert(battery.get_wire_connector(conn.pole_copper, true).connect_to(power.get_wire_connector(conn.power_switch_left_copper, true), false))
assert(power.get_wire_connector(conn.power_switch_right_copper, true).connect_to(bank.get_wire_connector(conn.pole_copper, true), false))
power.power_switch_state = true

for _, x in ipairs{94, 123, 150, 166, 190, 213, 240, 265, 289, 305, 329} do
  put("big-electric-pole", x, -348)
end
put("big-electric-pole", 67, -348)
put("big-electric-pole", 49, -349)
put("big-electric-pole", 49, -368)
put("big-electric-pole", 105, -395)
put("big-electric-pole", 109, -375)
put("big-electric-pole", 107, -362)
put("substation", 89, -355)
put("medium-electric-pole", 80.5, -354.5)
put("substation", 50, -374)

for x = 95, 97 do for y = -372, -370 do
  assert(s.create_entity{name = "coal", position = {x + 0.5, y + 0.5}, amount = 32})
end end
put("steel-chest", 96.5, -367.5)
put("electric-mining-drill", 96.5, -369.5, d.south)
put("fast-inserter", 96.5, -366.5, d.north)
stock(request(54.5, -368.5, {{"solid-fuel", 500}}), "solid-fuel", 500)
stock(put("steel-chest", 68.5, -379.5), "piercing-rounds-magazine", 250)
local parts = put("steel-chest", 73.5, -379.5)
for _, row in ipairs{
  {"fast-inserter", 36}, {"bulk-inserter", 12}, {"burner-inserter", 12}, {"steel-chest", 20},
  {"iron-chest", 30}, {"medium-electric-pole", 35}, {"big-electric-pole", 20}, {"substation", 12},
  {"decider-combinator", 24}, {"constant-combinator", 22}, {"arithmetic-combinator", 18},
  {"selector-combinator", 8}, {"small-lamp", 25}, {"express-transport-belt", 200},
  {"express-underground-belt", 32}, {"express-splitter", 12}, {"train-stop", 5},
  {"rail-signal", 25}, {"rail-chain-signal", 15}, {"rail", 180}, {"cargo-wagon", 1},
  {"assembling-machine-3", 8}, {"pipe", 48},
  {"passive-provider-chest", 8}, {"requester-chest", 8},
  {"gun-turret", 20}, {"stone-wall", 180}, {"repair-pack", 90}, {"car", 1}, {"solid-fuel", 35},
} do stock(parts, row[1], row[2]) end

local back = put("locomotive", 82, -365, d.west)
local wagon = put("cargo-wagon", 89, -365, d.west)
local front = put("locomotive", 96, -365, d.east)
assert(back.train == wagon.train and wagon.train == front.train, "consist must couple")
local inv = wagon.get_inventory(defines.inventory.cargo_wagon)
for slot = 1, #inv do inv.set_filter(slot, slot <= 26 and "stone-brick" or "rail") end
stock(wagon, "stone-brick", 100)
stock(wagon, "rail", 100)
local train = back.train
train.manual_mode = true
train.schedule = {current = 1, records = {
  {station = "Cross-dock", wait_conditions = {{type = "full"}}},
  {station = "Quarry receiving", wait_conditions = {{type = "empty"}}},
  {station = "Relay receiving", wait_conditions = {{type = "empty"}}},
  {station = "Breakwater receiving", wait_conditions = {{type = "empty"}}},
}}

for _, e in ipairs(s.find_entities_filtered{area = {{115, -401}, {123, -294}}, force = "neutral",
    type = {"tree", "cliff", "simple-entity", "resource"}}) do
  e.destroy()
end
pave(115, -399, 122, -295)
for y = -398, -296, 2 do put("straight-rail", 118, y, d.north) end
local arsenal = put("train-stop", 121, -397, d.north)
local exchange = put("train-stop", 117, -299, d.south)
assert(arsenal.connected_rail and exchange.connected_rail)
arsenal.backer_name = "Arsenal"
exchange.backer_name = "Magazine Exchange"
pave(106, -316, 117, -304, "refined-hazard-concrete-left")
tag("Arsenal freight", 121, -392, "piercing-rounds-magazine")
tag("Magazine Exchange", 111, -311, "piercing-rounds-magazine")
tag("Shared-grade crossing", 119, -365, "rail-signal")
put("big-electric-pole", 123, -399)
put("substation", 127, -387)
put("substation", 110, -315)
put("big-electric-pole", 122, -320)
for _, y in ipairs{-387.5, -386.5} do
  stock(request(121.5, y, {{goods[1], 400}}), goods[1], 400)
  put("bulk-inserter", 120.5, y, d.west)
end
put("steel-chest", 116.5, -309.5)
do
  local c = counters(107.5, -308)
  sink(c, 115.5, -309.5, d.east, {114.5, -309.5}, goods[1], 180)
  sink(c, 116.5, -310.5, d.south, {116.5, -311.5}, goods[1], 180).active = false
end
local north = put("locomotive", 119, -394, d.north)
local freight = put("cargo-wagon", 119, -387, d.north)
local south = put("locomotive", 119, -380, d.south)
assert(north.train == freight.train and south.train == freight.train)
stock(north, "solid-fuel", 75)
stock(south, "solid-fuel", 75)
freight.train.manual_mode = true
freight.train.schedule = {current = 1, records = {
  {station = "Arsenal", wait_conditions = {{type = "time", ticks = 720}}},
  {station = "Magazine Exchange", wait_conditions = {{type = "inactivity", ticks = 120}, {type = "time", ticks = 960, compare_type = "or"}}},
}}

local mill = {
  {"firearm-magazine", 3, {{"iron-plate", 160}}},
  {goods[1], 7, {{"firearm-magazine", 80}, {"copper-plate", 200}, {"steel-plate", 80}}},
  {"iron-gear-wheel", 3, {{"iron-plate", 200}}},
  {"copper-cable", 1, {{"copper-plate", 100}}},
  {"electronic-circuit", 1, {{"copper-cable", 150}, {"iron-plate", 100}}},
  {goods[2], 1, {{"iron-gear-wheel", 100}, {"electronic-circuit", 100}}},
  {goods[3], 2, {{"stone-brick", 200}}},
  {goods[4], 2, {{"iron-gear-wheel", 200}, {"copper-plate", 200}, {"iron-plate", 200}}},
}
local column = 0
for _, row in ipairs(mill) do
  local name, count, inputs = table.unpack(row)
  for _ = 1, count do
    local x, y = 137.5 + column % 10 * 8, -398.5 + math.floor(column / 10) * 14
    local machine = put("assembling-machine-3", x, y)
    assert(machine.set_recipe(name), name)
    stock(machine.get_module_inventory(), "speed-module-3", 4)
    request(x - 3, y, inputs)
    put("bulk-inserter", x - 2, y, d.west)
    local provider = put("passive-provider-chest", x + 3, y)
    provider.get_inventory(defines.inventory.chest).set_bar(6)
    put("bulk-inserter", x + 2, y, d.west)
    column = column + 1
  end
end
for _, x in ipairs{140, 156, 172, 188, 204} do put("substation", x, -390) end
for _, robot in ipairs(s.find_entities_filtered{type = "logistic-robot"}) do robot.destroy() end
for _, p in ipairs{{112, -392}, {153, -409}, {189, -409}, {84, -356}} do
  local port = fix(put("roboport", p[1], p[2]))
  stock(port.get_inventory(defines.inventory.roboport_robot), "logistic-robot", 150)
end
for i, row in ipairs{{"iron-plate", 24}, {"copper-plate", 20}, {"steel-plate", 7}, {"stone-brick", 7}, {"solid-fuel", 4}} do
  for n = 0, row[2] - 1 do
    local box = put("passive-provider-chest", 136.5 + n * 3, -396.5 + i)
    stock(box, row[1], 48 * prototypes.item[row[1]].stack_size)
  end
end
tag("Yard fabrication and stores", 163, -392, goods[1])

local bx = 321
pave(bx - 17, -350, bx + 18, -336)
for x = bx - 16, bx + 16 do
  local wall = put("stone-wall", x + 0.5, -338.5)
  if x % 4 == 0 then wall.health = 160 end
end
for x = bx - 16, bx + 16, 8 do
  local turret = put("gun-turret", x, -341)
  stock(turret, "piercing-rounds-magazine", 12)
end
tag("Breakwater patrol front", bx, -342, "gun-turret")

local function pipeline(points)
  for _, point in ipairs(points) do put("pipe", point[1], point[2]) end
end
local function reservoir(fluid, tanks)
  for _, position in ipairs(tanks) do
    local tank = put("storage-tank", position[1], position[2], d.north)
    assert(tank.insert_fluid{name = fluid, amount = 25000} == 25000)
  end
end
for _, unit in ipairs{
  {fluid = "water", x = 98.5, y = -361.5, direction = d.south, input = {97.5, -363.5, d.north}, output = {99.5, -363.5, d.south},
   pipes = {{98.5, -359.5}, {98.5, -358.5}, {98.5, -354.5}, {99.5, -354.5}, {100.5, -354.5}, {98.5, -350.5}, {99.5, -350.5}, {100.5, -350.5},
            {98.5, -346.5}, {99.5, -346.5}, {100.5, -346.5}},
   tanks = {{99.5, -356.5}, {99.5, -352.5}, {99.5, -348.5}, {99.5, -344.5}}},
  {fluid = "lubricant", x = 101.5, y = -361.5, direction = d.south, input = {100.5, -363.5, d.north}, output = {101.5, -363.5, d.south},
   pipes = {{101.5, -359.5}, {101.5, -358.5}, {102.5, -358.5}, {103.5, -358.5}, {104.5, -358.5}, {104.5, -354.5}, {105.5, -354.5},
            {106.5, -354.5}, {104.5, -350.5}, {105.5, -350.5}, {106.5, -350.5}, {104.5, -346.5}, {105.5, -346.5}, {106.5, -346.5}},
   tanks = {{105.5, -356.5}, {105.5, -352.5}, {105.5, -348.5}, {105.5, -344.5}}},
  {fluid = "light-oil", x = 100.5, y = -368.5, direction = d.north, input = {99.5, -366.5, d.south}, output = {101.5, -366.5, d.north},
   pipes = {{100.5, -370.5}, {100.5, -371.5}, {98.5, -375.5}, {99.5, -375.5}, {100.5, -375.5}, {98.5, -379.5}, {99.5, -379.5},
            {100.5, -379.5}, {98.5, -383.5}, {99.5, -383.5}, {100.5, -383.5}},
   tanks = {{99.5, -373.5}, {99.5, -377.5}, {99.5, -381.5}, {99.5, -385.5}}},
} do
  local filler = put("assembling-machine-3", unit.x, unit.y, unit.direction)
  assert(filler.set_recipe(unit.fluid .. "-barrel"))
  filler.direction = unit.direction
  pipeline(unit.pipes)
  reservoir(unit.fluid, unit.tanks)
  put("fast-inserter", table.unpack(unit.input))
  put("fast-inserter", table.unpack(unit.output))
end
stock(put("steel-chest", 98.5, -367.5), "barrel", 240)
put("fast-inserter", 98.5, -366.5, d.north)
put("substation", 107, -359)

for _, name in ipairs{"barrel", "storage-tank", "fluid-wagon", "cargo-wagon", "locomotive", "roboport", "landfill"} do
  f.recipes[name].enabled = false
end
for _, tank in ipairs(s.find_entities_filtered{area = {{28, -410}, {365, -270}}, type = "storage-tank", force = f}) do
  tank.minable_flag = false
end

for _, site in ipairs(ref) do
  local x = site.x
  put("fast-inserter", x - 12.5, -363.5, d.north)
  put("steel-chest", x - 12.5, -362.5)
  put("fast-inserter", x - 13.5, -362.5, d.east)
  put("steel-chest", x - 14.5, -362.5)
  put("fast-inserter", x - 14.5, -361.5, d.north)
  put("fast-inserter", x - 16.5, -359.5, d.east)
  put("fast-inserter", x - 12.5, -368.5, d.north)
  put("steel-chest", x - 12.5, -367.5)
  put("fast-inserter", x - 12.5, -366.5, d.north)
end
for i = 1, #goods do put("bulk-inserter", 85.5 + i, -363.5, d.south) end
tag("Bank B requesters", 88, -361, "requester-chest")

local islands = {
  {138, -371, 170, -346}, {211, -371, 243, -346}, {303, -371, 341, -330}, {100, -322, 128, -290},
}
local moat = 12
local tiles = {}
for _, rect in ipairs(islands) do
  for y = rect[2], rect[4] - 1 do
    for x = rect[1], rect[3] - 1 do
      if s.get_tile(x, y).collides_with("water_tile") then tiles[#tiles + 1] = {name = "dry-dirt", position = {x, y}} end
    end
  end
end
s.set_tiles(tiles, true, false, true, false)
tiles = {}
local trestle = {}
for _, rect in ipairs(islands) do
  local x1, y1, x2, y2 = rect[1] - moat, rect[2] - moat, rect[3] + moat, rect[4] + moat
  local function inside(x, y) return x >= rect[1] and x < rect[3] and y >= rect[2] and y < rect[4] end
  for _, e in ipairs(s.find_entities_filtered{area = {{x1, y1}, {x2, y2}}}) do
    local p = e.position
    if not inside(p.x, p.y) then
      if e.type == "straight-rail" then
        trestle[#trestle + 1] = e
      else
        assert(e.force.name ~= "player", ("%s at %s,%s is in a moat"):format(e.name, p.x, p.y))
        if e.type ~= "character" then e.destroy() end
      end
    end
  end
  for y = y1, y2 - 1 do
    for x = x1, x2 - 1 do
      if not inside(x, y) then
        local rail = ((y == -366 or y == -365) and x > 33 and x < 341) or ((x == 118 or x == 119) and y < -295 and y > -399)
        tiles[#tiles + 1] = {name = rail and "landfill" or "deepwater", position = {x, y}}
      end
    end
  end
end
s.set_tiles(tiles, true, false, true, false)
for _, rail in ipairs(trestle) do if rail.valid then fix(rail) end end

f.chart(s, {{32, -440}, {365, -270}})
f.set_spawn_position({79, -374}, s)
return helpers.table_to_json{seed = s.map_gen_settings.seed, trains = {train.id, freight.train.id}, tick = game.tick}
