local IFACE = "scarceparts"
local TICKS = 3600
local VALVE = {name = "signal-A", type = "virtual"}
local GATE = {name = "signal-B", type = "virtual"}

local FIXED = {
  belts = {{-113.5, 31.5}, {-112.5, 31.5}},
  valve = {-112.5, 30.5},
  pole_grid = {290.5, 29.5},
  pole_bank = {296.5, 30.5},
  radars = {{294.5, 27.5}, {298.5, 27.5}, {294.5, 30.5}, {298.5, 30.5}, {294.5, 33.5}, {298.5, 33.5}},
  gate_signal = {-124.5, 11.5},
  gate_combinator = {-126.5, 5.5},
  pole_surge = {304.5, 30.5},
  surge_radars = {{302.5, 27.5}, {306.5, 27.5}, {302.5, 30.5}, {306.5, 30.5}, {302.5, 33.5}, {306.5, 33.5}},
}

local LIVE = {
  valve = {period = 12 * TICKS, windows = {{3 * TICKS, 10 * TICKS}}},
  gate = {period = 8 * TICKS, windows = {{5.5 * TICKS, 7 * TICKS}}},
  pulse = {period = 6 * TICKS, windows = {{2 * TICKS, 3.5 * TICKS}}},
  surge = {period = 9 * TICKS, windows = {{4 * TICKS, 5.5 * TICKS}}},
  raids = {first = 20 * TICKS, every = 9 * TICKS, cycle = {
    {{route = "seam", units = {["small-biter"] = 10, ["small-spitter"] = 4}}},
    {{route = "crossover", units = {["small-biter"] = 10, ["small-spitter"] = 4}}},
    {{route = "seam", units = {["small-biter"] = 8, ["small-spitter"] = 3}},
     {route = "crossover", units = {["small-biter"] = 8, ["small-spitter"] = 3}}},
  }},
}

local ROUTES = {
  seam = {spawn = {20, 190}, target = {20, 121}, radius = 10},
  crossover = {spawn = {-185, 47}, target = {-112, 40}, radius = 14},
}

local shift_event = script.generate_event_name()

local function surface() return game.surfaces[1] end

local function fixed(entity)
  entity.destructible = false
  entity.minable = false
  entity.operable = false
  entity.rotatable = false
  return entity
end

local function at(name, position)
  return surface().find_entities_filtered{name = name, position = position, radius = 0.1}[1]
end

local function signal_on(entity, signal)
  local behavior = entity.get_or_create_control_behavior()
  local section = behavior.get_section(1) or behavior.add_section()
  section.set_slot(1, {value = {type = signal.type, name = signal.name, quality = "normal"}, min = 1})
  return behavior
end

local function wire(a, b)
  local from = a.get_wire_connector(defines.wire_connector_id.circuit_red, true)
  local to = b.get_wire_connector(defines.wire_connector_id.circuit_red, true)
  assert(from.connect_to(to, true, defines.wire_origin.script))
end

local function create(name, position)
  local entity = assert(surface().create_entity{name = name, position = position, force = game.forces.player},
    name .. " at " .. position[1] .. "," .. position[2])
  return fixed(entity)
end

local function build_fixed()
  local valve = signal_on(create("constant-combinator", FIXED.valve), VALVE)
  for _, position in ipairs(FIXED.belts) do
    local belt = assert(at("transport-belt", position), "crossover belt")
    fixed(belt)
    local behavior = belt.get_or_create_control_behavior()
    behavior.circuit_enable_disable = true
    behavior.circuit_condition = {first_signal = VALVE, comparator = ">", constant = 0}
    wire(belt, valve.entity)
  end
  local gate = signal_on(create("constant-combinator", FIXED.gate_combinator), GATE)
  local signal = fixed(assert(surface().find_entities_filtered{type = "rail-signal", position = FIXED.gate_signal, radius = 0.5}[1],
    "iron approach signal"))
  local behavior = signal.get_or_create_control_behavior()
  behavior.close_signal = true
  behavior.circuit_condition = {first_signal = GATE, comparator = ">", constant = 0}
  wire(signal, gate.entity)
  create("medium-electric-pole", FIXED.pole_grid)
  create("medium-electric-pole", FIXED.pole_bank)
  create("medium-electric-pole", FIXED.pole_surge)
  for _, position in ipairs(FIXED.radars) do create("radar", position) end
  for _, position in ipairs(FIXED.surge_radars) do create("radar", position) end
  storage.scarce = {t0 = game.tick, units = {}, groups = {}, raids_done = 0}
end

local function inside(windows, elapsed)
  for _, window in ipairs(windows) do
    if elapsed >= window[1] and elapsed < window[2] then return true end
  end
  return false
end

local function attack(commandable, route)
  commandable.set_command{type = defines.command.attack_area, destination = route.target, radius = route.radius,
    distraction = defines.distraction.by_enemy}
end

local function launch(specs, source)
  local state = storage.scarce
  for _, spec in ipairs(specs) do
    local route = ROUTES[spec.route]
    local group = surface().create_unit_group{position = route.spawn, force = "enemy"}
    local names = {}
    for name in pairs(spec.units) do names[#names + 1] = name end
    table.sort(names)
    local created = {}
    for _, name in ipairs(names) do
      for _ = 1, spec.units[name] do
        local position = assert(surface().find_non_colliding_position(name, route.spawn, 30, 0.5), spec.route)
        local unit = assert(surface().create_entity{name = name, position = position, force = "enemy"})
        group.add_member(unit)
        created[#created + 1] = unit
        state.units[#state.units + 1] = {unit = unit, route = spec.route}
      end
    end
    state.groups[group.unique_id] = {group = group, route = spec.route}
    attack(group, route)
    group.start_moving()
    script.raise_event(shift_event, {kind = "raid", source = source, route = spec.route, units = spec.units, spawned = created, tick = game.tick})
  end
end

local function apply(flags)
  local state = storage.scarce
  if state.valve ~= flags.valve then
    state.valve = flags.valve
    at("constant-combinator", FIXED.valve).get_or_create_control_behavior().enabled = not flags.valve
  end
  if state.gate ~= flags.gate then
    state.gate = flags.gate
    at("constant-combinator", FIXED.gate_combinator).get_or_create_control_behavior().get_section(1).active = flags.gate
  end
  if state.pulse ~= flags.pulse then
    state.pulse = flags.pulse
    for _, position in ipairs(FIXED.radars) do at("radar", position).active = flags.pulse end
  end
  if state.surge ~= flags.surge then
    state.surge = flags.surge
    for _, position in ipairs(FIXED.surge_radars) do at("radar", position).active = flags.surge end
  end
end

local function step_live(state, tick)
  local elapsed = tick - state.t0
  apply({
    valve = inside(LIVE.valve.windows, elapsed % LIVE.valve.period), gate = inside(LIVE.gate.windows, elapsed % LIVE.gate.period),
    pulse = inside(LIVE.pulse.windows, elapsed % LIVE.pulse.period), surge = inside(LIVE.surge.windows, elapsed % LIVE.surge.period),
  })
  local raids = LIVE.raids
  if elapsed >= raids.first + state.raids_done * raids.every then
    launch(raids.cycle[state.raids_done % #raids.cycle + 1], "live")
    state.raids_done = state.raids_done + 1
  end
end

local function step_perm(state, tick)
  local perm = state.perm
  local elapsed = tick - perm.start
  apply({
    valve = inside(perm.closures, elapsed), gate = inside(perm.gates, elapsed),
    pulse = inside(perm.pulses, elapsed), surge = inside(perm.surges, elapsed),
  })
  for index, raid in ipairs(perm.raids) do
    if not perm.fired[index] and elapsed >= raid.at then
      perm.fired[index] = true
      launch(raid.specs, perm.id)
    end
  end
end

local function rally(state)
  local alive = {}
  for _, entry in ipairs(state.units) do
    local unit = entry.unit
    if unit.valid then
      local commandable = unit.commandable
      if commandable and not commandable.parent_group
          and not (commandable.command and commandable.command.type == defines.command.attack_area) then
        attack(commandable, ROUTES[entry.route])
      end
      alive[#alive + 1] = entry
    end
  end
  state.units = alive
  for id, entry in pairs(state.groups) do
    if not entry.group.valid then
      state.groups[id] = nil
    elseif entry.group.state == defines.group_state.finished then
      attack(entry.group, ROUTES[entry.route])
    end
  end
end

local function on_second(event)
  local state = storage.scarce
  if not state then return end
  if state.perm then step_perm(state, event.tick) else step_live(state, event.tick) end
  if event.tick % 600 == 0 then rally(state) end
end

local function start_permutation(spec)
  local state = assert(storage.scarce, "fixed hardware not built")
  local function windows(list)
    local out = {}
    for _, w in ipairs(list or {}) do out[#out + 1] = {math.floor(w[1] * TICKS), math.floor(w[2] * TICKS)} end
    return out
  end
  local raids = {}
  for _, raid in ipairs(spec.raids or {}) do
    raids[#raids + 1] = {at = math.floor(raid.at * TICKS), specs = raid.specs}
  end
  state.perm = {
    id = spec.id, start = game.tick, closures = windows(spec.closures), gates = windows(spec.gates),
    pulses = windows(spec.pulses), surges = windows(spec.surges), raids = raids, fired = {},
  }
end

remote.add_interface(IFACE, {
  build_fixed = build_fixed,
  start_permutation = start_permutation,
  shift_event = function() return shift_event end,
  fixtures = function() return FIXED end,
})

return {on_nth_tick = {[60] = on_second}}
