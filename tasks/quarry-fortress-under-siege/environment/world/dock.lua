local s, f = game.surfaces[1], game.forces.player
local w = defines.wire_connector_id
local N, S = defines.direction.north, defines.direction.south
local GOODS = {"stone-brick", "stone-wall", "landfill"}
local function item(name) return {type = "item", name = name} end
local function virtual(name) return {type = "virtual", name = name} end
local EACH, A, B, SUM, LOAD, HAND = virtual("signal-each"), virtual("signal-A"), virtual("signal-B"), virtual("signal-S"), virtual("signal-L"), virtual("signal-H")
local RED, GREEN = {red = true, green = false}, {red = false, green = true}

local works = storage.brick_dispatch.works
for _, old in ipairs{works.intake, works.order} do
  if old and old.valid then old.destroy() end
end
for _, at in ipairs{{37.5, 43.5}, {39.5, 42.5}} do
  for _, e in ipairs(s.find_entities_filtered{position = at, radius = 0.4}) do e.destroy() end
end

local function put(name, x, y, direction)
  return assert(s.create_entity{name = name, position = {x, y}, direction = direction or N, force = f}, name .. " at " .. x .. "," .. y)
end
local function lock(entity, operable)
  entity.minable, entity.destructible, entity.rotatable, entity.operable = false, false, false, operable
  return entity
end
local function wire(a, ca, b, cb)
  assert(a.get_wire_connector(ca, true).connect_to(b.get_wire_connector(cb, true), false, defines.wire_origin.script), "wire " .. a.name .. " -> " .. b.name)
end
local function decider(x, y, conditions, outputs)
  local e = lock(put("decider-combinator", x, y), false)
  e.get_or_create_control_behavior().parameters = {conditions = conditions, outputs = outputs}
  return e
end
local function arithmetic(x, y, parameters)
  local e = lock(put("arithmetic-combinator", x, y), false)
  e.get_or_create_control_behavior().parameters = parameters
  return e
end
local function cond(first, comparator, constant, networks, compare_type)
  return {first_signal = first, first_signal_networks = networks, comparator = comparator, constant = constant, compare_type = compare_type}
end
local function copy(signal, networks) return {signal = signal, copy_count_from_input = true, networks = networks} end
local function one(signal) return {signal = signal, copy_count_from_input = false, constant = 1} end

local intake = lock(put("steel-chest", 37.5, 43.5), false)
intake.get_inventory(defines.inventory.chest).set_bar(3)
local order = lock(put("constant-combinator", 39.5, 42.5), false)
local board = lock(put("constant-combinator", 41.5, 43.5), true)
if not s.find_entity("medium-electric-pole", {40.5, 44.5}) then put("medium-electric-pole", 40.5, 44.5) end
lock(put("medium-electric-pole", 38.5, 39.5), true)
local sink = lock(put("infinity-chest", 37.5, 41.5), false)
sink.remove_unfiltered_items = true
local unloader = lock(put("bulk-inserter", 37.5, 42.5, S), false)
unloader.use_filters = true

local sat = {}
for i, good in ipairs(GOODS) do
  sat[i] = decider(39.5 + 2 * i, 40, {
    cond(item(good), ">", 0, RED),
    {first_signal = item(good), first_signal_networks = GREEN, comparator = ">=", second_signal = item(good), second_signal_networks = RED, compare_type = "and"},
  }, {copy(item(good), RED)})
end
local satisfied = arithmetic(47.5, 34, {first_signal = EACH, first_signal_networks = RED, operation = "+", second_constant = 0, output_signal = A})
local need = arithmetic(47.5, 40, {first_signal = EACH, first_signal_networks = RED, operation = "+", second_constant = 0, output_signal = B})
local held = arithmetic(41.5, 38, {first_signal = EACH, first_signal_networks = RED, operation = "+", second_constant = 0, output_signal = SUM})
local load = decider(43.5, 38, {
  {first_signal = A, comparator = "=", second_signal = B},
  cond(B, ">", 0, nil, "and"),
  cond(SUM, "=", 0, nil, "and"),
}, {one(LOAD)})
local set = decider(45.5, 38, {cond(EACH, ">", 0, RED), cond(LOAD, ">", 0, GREEN, "and")}, {copy(EACH, RED)})
local hold = decider(47.5, 38, {cond(EACH, ">", 0, RED), cond(EACH, ">", 0, GREEN, "and"), cond(B, ">", 0, GREEN, "and"), cond(LOAD, "=", 0, GREEN, "and")}, {copy(EACH, RED)})
local mirror = arithmetic(49.5, 36, {first_signal = EACH, first_signal_networks = RED, operation = "+", second_constant = 0, output_signal = EACH})
local gate = {}
gate[1] = decider(41.5, 36, {cond(item(GOODS[1]), ">", 0)}, {copy(item(GOODS[1]))})
gate[2] = decider(43.5, 36, {cond(item(GOODS[1]), "=", 0), cond(item(GOODS[2]), ">", 0, nil, "and")}, {copy(item(GOODS[2]))})
gate[3] = decider(45.5, 36, {cond(item(GOODS[1]), "=", 0), cond(item(GOODS[2]), "=", 0, nil, "and"), cond(item(GOODS[3]), ">", 0, nil, "and")}, {copy(item(GOODS[3]))})
local hand = arithmetic(47.5, 36, {first_signal = EACH, operation = "+", second_constant = 0, output_signal = HAND})
local deduct = arithmetic(39.5, 38, {first_signal = EACH, operation = "*", second_constant = -1, output_signal = EACH})
local count = arithmetic(39.5, 35, {first_signal = EACH, operation = "+", second_constant = 0, output_signal = EACH})

local i_red, i_green, o_red, o_green = w.combinator_input_red, w.combinator_input_green, w.combinator_output_red, w.combinator_output_green
wire(order, w.circuit_red, sat[1], i_red)
wire(sat[1], i_red, sat[2], i_red)
wire(sat[2], i_red, sat[3], i_red)
wire(sat[3], i_red, need, i_red)
wire(need, i_red, set, i_red)
wire(need, i_red, mirror, i_red)
wire(mirror, o_green, hold, i_green)
wire(intake, w.circuit_green, sat[1], i_green)
wire(sat[1], i_green, sat[2], i_green)
wire(sat[2], i_green, sat[3], i_green)
wire(sat[1], o_red, sat[2], o_red)
wire(sat[2], o_red, sat[3], o_red)
wire(sat[3], o_red, satisfied, i_red)
wire(satisfied, o_green, need, o_green)
wire(need, o_green, held, o_green)
wire(held, o_green, load, i_green)
wire(load, i_green, load, o_green)
wire(load, o_green, set, i_green)
wire(set, i_green, hold, i_green)
wire(set, o_red, hold, o_red)
wire(hold, o_red, hold, i_red)
wire(set, o_red, gate[3], i_red)
wire(gate[3], i_red, gate[2], i_red)
wire(gate[2], i_red, gate[1], i_red)
wire(gate[1], i_red, held, i_red)
wire(held, i_red, deduct, o_red)
wire(gate[1], o_green, gate[2], o_green)
wire(gate[2], o_green, gate[3], o_green)
wire(gate[3], o_green, hand, i_green)
wire(gate[1], o_red, gate[2], o_red)
wire(gate[2], o_red, gate[3], o_red)
wire(gate[3], o_red, hand, o_red)
wire(unloader, w.circuit_red, gate[1], o_red)
wire(unloader, w.circuit_green, deduct, i_green)
wire(deduct, i_green, count, i_green)
wire(count, i_red, count, o_red)

local behavior = unloader.get_or_create_control_behavior()
behavior.circuit_enable_disable = true
behavior.circuit_condition = {first_signal = HAND, comparator = ">", constant = 0}
behavior.circuit_set_filters = true
behavior.circuit_set_stack_size = true
behavior.circuit_stack_control_signal = HAND
behavior.circuit_read_hand_contents = true
behavior.circuit_hand_read_mode = defines.control_behavior.inserter.hand_read_mode.pulse

local clock = lock(put("constant-combinator", 42.5, 138.5), false)
clock.get_or_create_control_behavior().add_section().set_slot(1, {value = {type = "virtual", name = "signal-D", quality = "normal"}, min = 1})
local locked = {order, sink, unloader, clock, satisfied, need, held, load, set, hold, mirror, hand, deduct, count}
for _, entity in ipairs(storage.brick_dispatch.depot_fixtures or {}) do
  locked[#locked + 1] = entity
end
for _, group in ipairs{sat, gate} do
  for _, e in ipairs(group) do locked[#locked + 1] = e end
end
storage.brick_dispatch.locked = locked
local loaders = {storage.brick_dispatch.reclamation_loader}
for _, y in ipairs{141.5, 144.5, 147.5, 150.5, 153.5, 156.5} do
  loaders[#loaders + 1] = s.find_entity("fast-inserter", {39.5, y})
end
local feeder = clock
for i = 1, 7 do
  local loader = loaders[i]
  if loader then
  locked[#locked + 1] = loader
  local behavior = lock(loader, false).get_or_create_control_behavior()
  behavior.circuit_enable_disable = true
  behavior.circuit_condition = {first_signal = virtual("signal-D"), comparator = ">", constant = 0}
  wire(i <= 2 and clock or feeder, w.circuit_red, loader, w.circuit_red)
  feeder = loader
  end
end
storage.brick_dispatch.clock = clock
works.intake, works.order, works.board, works.count = intake, order, board, count
works.parts = {order = order, need = need, count = count, set = set, hold = hold, load = load, held = held, hand = hand, deduct = deduct, unloader = unloader}
