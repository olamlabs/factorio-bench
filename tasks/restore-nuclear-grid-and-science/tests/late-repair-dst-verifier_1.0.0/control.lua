local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local MINUTE = 3600
local MACHINES = {"assembling-machine", "beacon", "pump"}
local SHORT = {[defines.entity_status.low_power] = true, [defines.entity_status.no_power] = true}
local COUNTERS = {
  {"usp_made", "item", "utility-science-pack", "input"},
  {"battery_made", "item", "battery", "input"},
  {"battery_used", "item", "battery", "output"},
  {"engine_made", "item", "electric-engine-unit", "input"},
  {"engine_used", "item", "electric-engine-unit", "output"},
  {"frame_made", "item", "flying-robot-frame", "input"},
  {"frame_used", "item", "flying-robot-frame", "output"},
  {"copper_used", "item", "copper-plate", "output"},
  {"lubricant_used", "fluid", "lubricant", "output"},
  {"cells_used", "item", "uranium-fuel-cell", "output"},
}

local function counters()
  local surface, force = game.surfaces.nauvis, game.forces.player
  local stats = {item = force.get_item_production_statistics(surface), fluid = force.get_fluid_production_statistics(surface)}
  local out = {}
  for _, c in ipairs(COUNTERS) do
    local s = stats[c[2]]
    out[c[1]] = c[4] == "input" and s.get_input_count(c[3]) or s.get_output_count(c[3])
  end
  return out
end

local function bank_radars()
  local surface = game.surfaces.nauvis
  local bank = {a = {}, b = {}}
  for row, by in ipairs(spec.bank.rows) do
    for _, bx in ipairs(spec.bank.columns) do
      for i = 0, 5 do
        for j = 0, 5 do
          if i < 2 or i > 3 or j < 2 or j > 3 then
            local half = row <= spec.bank.a_rows and bank.a or bank.b
            local radar = surface.find_entity("radar", {bx + 1.5 + i * 3, by + 1.5 + j * 3})
            if radar then half[#half + 1] = radar end
          end
        end
      end
    end
  end
  return bank
end

local function grid_facts()
  local by_network = {}
  local function row(id)
    by_network[id] = by_network[id] or {network = id, radars = 0, turbines = 0}
    return by_network[id]
  end
  for _, half in ipairs({state.bank.a, state.bank.b}) do
    for _, radar in ipairs(half) do
      if radar.valid then local r = row(radar.electric_network_id or -1) r.radars = r.radars + 1 end
    end
  end
  for _, turbine in pairs(game.surfaces.nauvis.find_entities_filtered{name = "steam-turbine", force = "player"}) do
    local r = row(turbine.electric_network_id or -1)
    r.turbines = r.turbines + 1
  end
  local out = {}
  for _, r in pairs(by_network) do if r.radars > 0 then out[#out + 1] = r end end
  return out
end

local function dispatch_containers()
  return game.surfaces.nauvis.find_entities_filtered{
    area = spec.dispatch_area,
    type = {"container", "logistic-container"},
    force = "player",
  }
end

local function dispatch_facts()
  local out = {}
  for _, chest in ipairs(dispatch_containers()) do
    if chest.valid then
      out[#out + 1] = {name = chest.name, type = chest.type, x = chest.position.x, y = chest.position.y, unit = chest.unit_number}
    end
  end
  return out
end

local function seal_facts()
  local unsealed = 0
  for _, half in ipairs({state.bank.a, state.bank.b}) do
    for _, radar in ipairs(half) do
      if not radar.valid or radar.destructible or radar.minable or radar.operable then unsealed = unsealed + 1 end
    end
  end
  local sealed = 0
  for _, sub in pairs(game.surfaces.nauvis.find_entities_filtered{name = "substation", force = "player"}) do
    if not sub.destructible and not sub.minable and not sub.operable then sealed = sealed + 1 end
  end
  return {bank_a = #state.bank.a, bank_b = #state.bank.b, unsealed_radars = unsealed, sealed_substations = sealed,
    grid = grid_facts(), dispatch_chests = dispatch_facts()}
end

local function set_bank(n, a, b)
  remote.call("yard_shift", "set_bank", a, b)
  state.edges[#state.edges + 1] = {n = n, a = a, b = b}
end

local function drain()
  local got = 0
  for _, chest in ipairs(dispatch_containers()) do
    if chest.valid then got = got + chest.remove_item{name = "utility-science-pack", count = 1000000} end
  end
  return got
end

local function begin()
  local surface = game.surfaces.nauvis
  local yard = remote.interfaces.yard_shift
  assert(yard and yard.hold and yard.set_bank, "world has no yard_shift hold/set_bank interface")
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.bank = bank_radars()
  state.seals = seal_facts()
  state.dispatch_chests = dispatch_facts()
  state.dispatch_initial = drain()
  state.machines = {}
  for _, e in pairs(surface.find_entities_filtered{type = MACHINES, force = "player"}) do state.machines[#state.machines + 1] = e end
  state.reactors = surface.find_entities_filtered{type = "reactor", force = "player"}
  state.edges = {}
  remote.call("yard_shift", "hold")
  state.changes = {}
  for _, change in ipairs(spec.schedule) do
    if change[1] == 0 then set_bank(1, change[2], change[3]) else state.changes[change[1] * MINUTE + 1] = change end
  end
  state.base = counters()
  state.cell_fuel = prototypes.item["uranium-fuel-cell"].fuel_value
  state.dispatched = 0
  state.series = {n = {}, dispatched = {}, active_radars = {}, short_radars = {}, short_machines = {}, heat_min = {}, cells_burning = {}}
  for _, c in ipairs(COUNTERS) do state.series[c[1]] = {} end
end

local function sample(n)
  local s = state.series
  local now = counters()
  for _, c in ipairs(COUNTERS) do table.insert(s[c[1]], now[c[1]] - state.base[c[1]]) end
  local active, short_radars = 0, 0
  for _, half in ipairs({state.bank.a, state.bank.b}) do
    for _, radar in ipairs(half) do
      if radar.valid and radar.active then
        active = active + 1
        if radar.status ~= defines.entity_status.working then short_radars = short_radars + 1 end
      end
    end
  end
  local short_machines = 0
  for _, e in ipairs(state.machines) do
    if e.valid and SHORT[e.status] then short_machines = short_machines + 1 end
  end
  local heat, burning = nil, 0
  for _, r in ipairs(state.reactors) do
    if r.valid then
      if heat == nil or r.temperature < heat then heat = r.temperature end
      local b = r.burner
      if b and b.currently_burning and b.currently_burning.name.name == "uranium-fuel-cell" then
        burning = burning + b.remaining_burning_fuel / state.cell_fuel
      end
    end
  end
  table.insert(s.n, n)
  table.insert(s.dispatched, state.dispatched)
  table.insert(s.active_radars, active)
  table.insert(s.short_radars, short_radars)
  table.insert(s.short_machines, short_machines)
  table.insert(s.heat_min, heat or 0)
  table.insert(s.cells_burning, burning)
end

local function finish(n)
  dst.write_trace(input.world_id, {
    schema = "late-repair-trace-v2",
    init_tick = state.init_tick,
    ticks = n,
    actor = state.actor,
    seals_begin = state.seals,
    seals_end = seal_facts(),
    dispatch_chests = state.dispatch_chests,
    dispatch_initial = state.dispatch_initial,
    machines = #state.machines,
    reactors = #state.reactors,
    edges = state.edges,
    series = state.series,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_robot_built_entity, function(event)
  local e = event.entity
  if state.machines and e.valid and e.force.name == "player" then
    if e.type == "reactor" then
      state.reactors[#state.reactors + 1] = e
      return
    end
    for _, t in ipairs(MACHINES) do
      if e.type == t then state.machines[#state.machines + 1] = e end
    end
  end
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  local change = state.changes[n]
  if change then set_bank(n, change[2], change[3]) end
  state.dispatched = state.dispatched + drain()
  if n % 60 == 0 then sample(n) end
  if n == input.ticks then finish(n) end
end)
