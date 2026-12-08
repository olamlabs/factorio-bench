local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}

local function find(role)
  local r = spec.roles[role]
  local e = game.surfaces[1].find_entity(r[1], {r[2], r[3]})
  local found = assert(e, "missing fixture " .. role)
  return found
end

local function signal(s)
  if not s then return nil end
  return (s.type or "item") .. ":" .. s.name
end

local function wires(e)
  local out = {}
  for id, connector in pairs(e.get_wire_connectors(false)) do
    for _, c in pairs(connector.real_connections) do
      local o = c.target.owner
      out[#out + 1] = {id, o.name, o.position.x, o.position.y, c.target.wire_connector_id}
    end
  end
  return out
end

local function config(e)
  if e.type == "assembling-machine" then
    local recipe = e.get_recipe()
    return {recipe = recipe and recipe.name or ""}
  end
  if e.type == "infinity-pipe" then
    local f = e.get_infinity_pipe_filter()
    return {filter = f and (f.name .. ":" .. f.percentage .. ":" .. f.mode) or ""}
  end
  if e.type == "pump" then
    local b = e.get_control_behavior()
    if not b then return {cb = ""} end
    local c = b.circuit_condition
    return {cb = table.concat({tostring(b.circuit_enable_disable), tostring(b.set_filter), signal(c.first_signal) or "", c.comparator or "", signal(c.second_signal) or "", tostring(c.constant)}, "|")}
  end
  return {}
end

local function facts()
  local scaffold, others, entities = {}, {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type ~= "character" and e.type ~= "character-corpse" then
        local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, surface = surface.name, force = e.force.name, quality = e.quality.name}
        if not e.minable and not e.destructible then
          row.direction = e.direction
          row.wires = wires(e)
          for k, v in pairs(config(e)) do row[k] = v end
          scaffold[#scaffold + 1] = row
          entities[#entities + 1] = e
        else
          others[#others + 1] = row
        end
      end
    end
  end
  return scaffold, others, entities
end

local function reset(entities)
  for _, e in ipairs(entities) do
    for i = 1, #e.fluidbox do e.fluidbox[i] = nil end
    if e.electric_buffer_size then e.energy = 0 end
  end
  for _, tank in ipairs(state.crude_tanks) do
    local added = tank.insert_fluid{name = "crude-oil", amount = spec.crude_budget / 2}
    assert(added == spec.crude_budget / 2, "crude refill failed")
  end
  for _, role in ipairs({"refinery", "heavy_cracker", "light_cracker", "fuel_plant"}) do
    find(role).crafting_progress = 0
  end
  find("fuel_plant").get_output_inventory().clear()
  find("fuel_inserter").held_stack.clear()
  local boiler_inserter = find("boiler_inserter")
  boiler_inserter.held_stack.clear()
  for _, e in ipairs({find("boiler"), boiler_inserter}) do
    e.burner.inventory.clear()
    e.burner.currently_burning = nil
    e.burner.remaining_burning_fuel = 0
  end
  assert(boiler_inserter.burner.inventory.insert{name = "solid-fuel", count = 1} == 1, "boiler inserter priming failed")
  state.reserve.clear()
  assert(state.reserve.insert{name = "solid-fuel", count = spec.starter_fuel} == spec.starter_fuel, "starter fuel failed")
  for _, load in ipairs(state.radars) do load.active = false end
end

local function counters()
  local surface = game.surfaces[1]
  local fluids = game.forces.player.get_fluid_production_statistics(surface)
  local items = game.forces.player.get_item_production_statistics(surface)
  return {fluids.get_input_count("heavy-oil"), items.get_input_count("solid-fuel"), fluids.get_output_count("crude-oil")}
end

local function new_second()
  return {tsum = {0, 0, 0}, tmin = {}, tmax = {}, req = {0, 0, 0}, del = {0, 0, 0}, waste = 0, blocked = 0, outage = 0, reserve_min = nil}
end

local function begin()
  dst.stop_rehearsal(true)
  state.inspect = dst.world_inspect(true)
  state.actor = dst.actor_audit{expected_seats = 1, denied_actions = spec.denied_actions}
  state.tanks = {find("heavy_tank"), find("light_tank"), find("petroleum_tank")}
  state.crude_tanks = {find("crude_tank_1"), find("crude_tank_2")}
  state.sinks = {find("heavy_sink"), find("light_sink"), find("petroleum_sink")}
  state.radars = {find("radar_1"), find("radar_2"), find("radar_3")}
  state.refinery = find("refinery")
  state.engine = find("engine_1")
  state.reserve = find("reserve").get_inventory(defines.inventory.chest)
  local scaffold, others, entities = facts()
  state.scaffold, state.others = scaffold, others
  reset(entities)
  state.base = counters()
  state.phase_end = {spec.warmup_ticks}
  for i, p in ipairs(spec.phases) do state.phase_end[i + 1] = state.phase_end[i] + p.ticks end
  state.seconds, state.outages, state.sec = {}, {}, new_second()
end

local function phase_of(n)
  for i, last in ipairs(state.phase_end) do
    if n <= last then return i - 1 end
  end
  error("tick beyond schedule: " .. n)
end

local function step(n)
  local p = phase_of(n)
  local demand = p == 0 and {0, 0, 0} or spec.phases[p].demand
  local surge = demand[3] >= 25
  for _, load in ipairs(state.radars) do load.active = surge end
  local sec = state.sec
  for i, tank in ipairs(state.tanks) do
    local requested = demand[i] / 60
    local got = 0
    if requested > 0 then got = tank.remove_fluid{name = spec.products[i], amount = requested} end
    sec.req[i] = sec.req[i] + requested
    sec.del[i] = sec.del[i] + got
  end
  for _, sink in ipairs(state.sinks) do
    local fluid = sink.fluidbox[1]
    if fluid then sec.waste = sec.waste + sink.remove_fluid{name = fluid.name, amount = 1000000000} end
  end
  for i, tank in ipairs(state.tanks) do
    local amount = tank.get_fluid_count()
    sec.tsum[i] = sec.tsum[i] + amount
    if sec.tmin[i] == nil or amount < sec.tmin[i] then sec.tmin[i] = amount end
    if sec.tmax[i] == nil or amount > sec.tmax[i] then sec.tmax[i] = amount end
  end
  local status = state.refinery.status
  if status == defines.entity_status.full_output or status == defines.entity_status.not_enough_space_in_output then
    sec.blocked = sec.blocked + 1
  end
  local loads = {state.refinery}
  if surge then for _, load in ipairs(state.radars) do loads[#loads + 1] = load end end
  local powered = dst.sentinel_loads_powered(loads, state.engine.electric_network_id)
  if not powered then
    sec.outage = sec.outage + 1
    state.out_start = state.out_start or n
  elseif state.out_start then
    state.outages[#state.outages + 1] = {state.out_start, n}
    state.out_start = nil
  end
  local reserve = state.reserve.get_item_count("solid-fuel")
  if sec.reserve_min == nil or reserve < sec.reserve_min then sec.reserve_min = reserve end
  if n % 60 == 0 then
    local c = counters()
    sec.p = p
    sec.heavy = c[1] - state.base[1]
    sec.fuel = c[2] - state.base[2]
    sec.crude = c[3] - state.base[3]
    state.seconds[#state.seconds + 1] = sec
    state.sec = new_second()
  end
end

local function finish(n)
  if state.out_start then
    state.outages[#state.outages + 1] = {state.out_start, n + 1}
    state.out_start = nil
  end
  local crude_left = 0
  for _, tank in ipairs(state.crude_tanks) do crude_left = crude_left + tank.get_fluid_count() end
  dst.write_trace(input.world_id, {
    schema = "oil-cracking-trace-v1",
    init_tick = state.init_tick,
    ticks = n,
    inspect = state.inspect,
    actor = state.actor,
    scaffold = state.scaffold,
    others = state.others,
    rollups_1hz = state.seconds,
    outages = state.outages,
    crude_left = crude_left,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  step(n)
  if n == input.ticks then finish(n) end
end)
