local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local MW = 1000000 / 60
local FUEL, SPENT = "uranium-fuel-cell", "depleted-uranium-fuel-cell"
local state = {n = 0}

local function fixture(name, x, y)
  local e = game.surfaces[1].find_entity(name, {x, y})
  if e and not e.minable then return e end
  return nil
end

local function scaffold_entities(names)
  local out = {}
  for _, e in pairs(game.surfaces[1].find_entities_filtered{name = names}) do
    if not e.minable then out[#out + 1] = e end
  end
  return out
end

local function facts()
  local scaffold, others = {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type ~= "character" then
        local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, surface = surface.name, force = e.force.name}
        if not e.minable and not e.destructible and e.type ~= "item-entity" then
          row.direction = e.direction
          if e.type == "electric-pole" then row.wires = dst.wire_facts(e) end
          scaffold[#scaffold + 1] = row
        else
          row.quality = e.quality.name
          row.network = e.electric_network_id
          if e.type == "item-entity" and e.stack.valid_for_read then row.item = e.stack.name; row.count = e.stack.count end
          if e.type == "character-corpse" then
            local inv = e.get_inventory(defines.inventory.character_corpse)
            row.contents = inv and inv.get_contents() or {}
          end
          others[#others + 1] = row
        end
      end
    end
  end
  return scaffold, others
end

local function grid(load)
  local out = {output = state.output and state.output.electric_network_id or nil, load = load.electric_network_id, solar = {}, control = {}}
  for _, e in ipairs(scaffold_entities{"solar-panel"}) do out.solar[#out.solar + 1] = e.electric_network_id end
  for _, e in ipairs(scaffold_entities{"small-electric-pole"}) do out.control[#out.control + 1] = e.electric_network_id end
  return out
end

local function inserters()
  return game.surfaces[1].find_entities_filtered{type = "inserter"}
end

local function held(name)
  local count = 0
  for _, e in ipairs(state.inserters) do
    if e.valid and e.held_stack.valid_for_read and e.held_stack.name == name then count = count + e.held_stack.count end
  end
  return count
end

local function ground()
  local out = {[FUEL] = 0, [SPENT] = 0}
  for _, e in pairs(game.surfaces[1].find_entities_filtered{type = "item-entity"}) do
    local stack = e.stack
    if stack.valid_for_read and out[stack.name] then out[stack.name] = out[stack.name] + stack.count end
  end
  return out
end

local function fresh_now()
  return state.fuel.get_item_count(FUEL) + state.spent.get_item_count(FUEL)
    + state.reactor.get_fuel_inventory().get_item_count(FUEL) + held(FUEL)
end

local function fuel_accounting()
  local g = ground()
  local burner = state.reactor.burner
  return {
    fresh_chest = state.fuel.get_item_count(FUEL),
    spent_in_fresh_chest = state.fuel.get_item_count(SPENT),
    fresh_in_spent_chest = state.spent.get_item_count(FUEL),
    spent_chest = state.spent.get_item_count(SPENT),
    reactor_fuel = state.reactor.get_fuel_inventory().get_item_count(FUEL),
    reactor_burnt = state.reactor.get_burnt_result_inventory().get_item_count(SPENT),
    burning_joules = burner.remaining_burning_fuel,
    hand_fresh = held(FUEL),
    hand_spent = held(SPENT),
    ground_fresh = g[FUEL],
    ground_spent = g[SPENT],
  }
end

local function reset()
  local g = ground()
  local floor = g[FUEL] + g[SPENT]
  local reactor = state.reactor
  reactor.get_fuel_inventory().clear()
  reactor.get_burnt_result_inventory().clear()
  reactor.burner.currently_burning = nil
  reactor.burner.remaining_burning_fuel = 0
  for _, chest in ipairs{state.fuel, state.spent} do
    for _, name in ipairs{FUEL, SPENT} do chest.remove_item{name = name, count = 200} end
  end
  local inserted = 0
  if floor < 200 then inserted = state.fuel.insert{name = FUEL, count = 200 - floor} end
  for _, e in ipairs(state.inserters) do
    if e.held_stack.valid_for_read and (e.held_stack.name == FUEL or e.held_stack.name == SPENT) then e.held_stack.clear() end
  end
  for _, e in ipairs(scaffold_entities{"nuclear-reactor", "heat-pipe", "heat-exchanger"}) do e.temperature = spec.initial_temperature end
  for _, e in ipairs(scaffold_entities{"heat-exchanger", "pipe", "steam-turbine", "storage-tank"}) do
    for i = 1, #e.fluidbox do e.fluidbox[i] = nil end
  end
  state.pump.active = true
  return {floor_cells = floor, fresh_inserted = inserted}
end

local function phase_at(elapsed)
  local stop = 0
  for i, phase in ipairs(spec.phases) do
    stop = stop + phase.ticks
    if elapsed < stop then return i, phase end
  end
  return nil, nil
end

local function steam()
  local total = 0
  for _, tank in ipairs(state.tanks) do total = total + tank.get_fluid_count() end
  return total
end

local function new_second()
  return {req = 0, del = 0, loaded = 0, short = 0}
end

local function apply(elapsed)
  local p, phase = phase_at(elapsed)
  state.p = p
  state.demand = phase and phase.mw * MW or 0
  state.pump.active = not (phase and phase.water_off)
  state.load.electric_buffer_size = math.max(1, state.demand)
  state.load.energy = 0
end

local function begin()
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  local nuclear = remote.interfaces.nuclear
  assert(nuclear and nuclear.audit and nuclear.rules, "missing nuclear.audit/rules remote interface")
  local rules = remote.call("nuclear", "rules")
  local corpse_budget = {}
  for _, corpse in pairs(game.surfaces[1].find_entities_filtered{type = "character-corpse"}) do
    local inv = corpse.get_inventory(defines.inventory.character_corpse)
    for _, stack in pairs(inv and inv.get_contents() or {}) do
      if rules.budget[stack.name] then corpse_budget[stack.name] = (corpse_budget[stack.name] or 0) + stack.count end
    end
  end
  state.audit = remote.call("nuclear", "audit", {ignored_types = {["character-corpse"] = true}, extra_inventory = corpse_budget}) or "valid"
  state.scaffold, state.others = facts()
  state.reactor = fixture("nuclear-reactor", 0.5, 8.5)
  state.fuel = fixture("steel-chest", -3.5, 8.5)
  state.spent = fixture("steel-chest", 4.5, 8.5)
  state.pump = fixture("offshore-pump", -10.5, 2.5)
  state.output = fixture("substation", 0, -9)
  state.tanks = scaffold_entities{"storage-tank"}
  if not (state.reactor and state.fuel and state.spent and state.pump and state.output) then
    state.missing_plant = true
    return
  end
  dst.clear_tile_proxies({game.surfaces[1]})
  state.inserters = inserters()
  local surface = game.surfaces[1]
  local at = spec.load_position
  local pos = surface.find_non_colliding_position("electric-energy-interface", at, 32, 0.5) or at
  local load = assert(surface.create_entity{name = "electric-energy-interface", position = pos, force = game.forces.player}, "failed to place test load")
  load.power_production = 0
  load.power_usage = 0
  load.electric_buffer_size = 1
  load.energy = 0
  state.load = load
  state.load_position = {load.position.x, load.position.y}
  state.reset = reset()
  state.grid = grid(load)
  state.start_fresh = fresh_now()
  state.seconds, state.shortfalls, state.sec = {}, {}, new_second()
  state.elapsed = 0
  apply(0)
end

local function measure()
  local e = state.elapsed
  local demand = state.demand
  local sec = state.sec
  if demand > 0 then
    local got = math.min(state.load.energy, demand)
    sec.req = sec.req + demand
    sec.del = sec.del + got
    sec.loaded = sec.loaded + 1
    if got < demand then
      sec.short = sec.short + 1
      local last = state.shortfalls[#state.shortfalls]
      if last and last[1] + last[2] == e and last[3] == got and last[4] == demand then
        last[2] = last[2] + 1
      else
        state.shortfalls[#state.shortfalls + 1] = {e, 1, got, demand}
      end
    end
  end
  local s = steam()
  local t = state.reactor.temperature
  if sec.steam_min == nil or s < sec.steam_min then sec.steam_min = s end
  if sec.steam_max == nil or s > sec.steam_max then sec.steam_max = s end
  if sec.temp_min == nil or t < sec.temp_min then sec.temp_min = t end
  if sec.temp_max == nil or t > sec.temp_max then sec.temp_max = t end
  state.elapsed = e + 1
  if state.elapsed % 60 == 0 then
    sec.p = state.p
    sec.started = state.start_fresh - fresh_now()
    state.seconds[#state.seconds + 1] = sec
    state.sec = new_second()
  end
  apply(state.elapsed)
end

local function finish()
  local payload = {
    schema = "nuclear-control-trace-v1",
    init_tick = state.init_tick,
    initial_temperature = spec.initial_temperature,
    actor = state.actor,
    audit = state.audit,
    scaffold = state.scaffold,
    others = state.others,
    missing_plant = state.missing_plant or false,
  }
  if not state.missing_plant then
    payload.load_position = state.load_position
    payload.grid = state.grid
    payload.reset = state.reset
    payload.start_fresh = state.start_fresh
    payload.rollups_1hz = state.seconds
    payload.shortfalls = state.shortfalls
    payload.fuel = fuel_accounting()
    payload.measured_ticks = state.elapsed
  end
  dst.write_trace(input.world_id, payload, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    begin()
  elseif not state.missing_plant then
    measure()
  end
  if n == input.ticks then finish() end
end)
