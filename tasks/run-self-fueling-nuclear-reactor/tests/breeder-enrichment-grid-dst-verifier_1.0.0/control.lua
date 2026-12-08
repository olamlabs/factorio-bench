local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local I = defines.inventory
local U235, U238 = "uranium-235", "uranium-238"
local CELL, FUEL, SPENT = "uranium-fuel-cell", "nuclear-fuel", "depleted-uranium-fuel-cell"
local MILL, RECYCLE = "uranium-processing", "nuclear-fuel-reprocessing"
local belts = {["transport-belt"] = true, ["underground-belt"] = true, ["splitter"] = true}
local inert = {
  ["character"] = true, ["character-corpse"] = true, ["entity-ghost"] = true, ["tile-ghost"] = true,
  ["item-request-proxy"] = true, ["item-entity"] = true, ["deconstructible-tile-proxy"] = true,
}
local unpowered = {
  [defines.entity_status.no_power] = true, [defines.entity_status.low_power] = true,
  [defines.entity_status.not_plugged_in_electric_network] = true,
  [defines.entity_status.recharging_after_power_outage] = true,
}
local state = {n = 0}

local function recipe_name(e)
  local recipe = e.get_recipe()
  return recipe and recipe.name or nil
end

local function belt_count(e, item)
  local n = 0
  for i = 1, e.get_max_transport_line_index() do n = n + e.get_transport_line(i).get_item_count(item) end
  return n
end

local function holding(e, item)
  if belts[e.type] then return belt_count(e, item) end
  if e.type == "inserter" then
    local stack = e.held_stack
    return (stack.valid_for_read and stack.name == item) and stack.count or 0
  end
  if e.type == "container" or e.type == "reactor" then return e.get_item_count(item) end
  if e.type == "assembling-machine" then
    local n = e.get_item_count(item)
    local recipe = e.is_crafting() and e.get_recipe()
    if recipe then
      for _, ingredient in ipairs(recipe.ingredients) do
        if ingredient.name == item then n = n + ingredient.amount end
      end
    end
    return n
  end
  return 0
end

local function facts(surface, sealed)
  local rows, entities, ghosts = {}, {}, 0
  for _, e in ipairs(surface.find_entities_filtered{force = "player"}) do
    if e.type == "entity-ghost" or e.type == "tile-ghost" then ghosts = ghosts + 1 end
    if not inert[e.type] then
      entities[#entities + 1] = e
      local b = e.bounding_box
      local row = {
        unit = e.unit_number, name = e.name, type = e.type, x = e.position.x, y = e.position.y,
        direction = e.direction, box = {b.left_top.x, b.left_top.y, b.right_bottom.x, b.right_bottom.y},
        minable = e.minable, destructible = e.destructible, rotatable = e.rotatable,
        sealed = sealed[e.unit_number] == true,
        electric = e.type ~= "electric-energy-interface" and (e.get_electric_input_flow_limit() or 0) > 0,
      }
      if e.type == "assembling-machine" then row.recipe = recipe_name(e) or "" end
      if e.type == "inserter" then
        row.pickup = e.pickup_target and e.pickup_target.unit_number or nil
        row.pickup_position = {e.pickup_position.x, e.pickup_position.y}
        row.drop = e.drop_target and e.drop_target.unit_number or nil
      end
      if e.type == "infinity-pipe" then
        local f = e.get_infinity_pipe_filter()
        row.filter = f and {f.name, f.temperature, f.mode, f.percentage} or {}
      end
      if row.sealed then row.wires = dst.wire_facts(e) end
      rows[#rows + 1] = row
    end
  end
  return rows, entities, ghosts
end

local function paving(surface)
  local runs = {}
  local p = spec.paving
  for y = p[2], p[4] do
    local start, name = p[1], surface.get_tile(p[1], y).name
    for x = p[1] + 1, p[3] + 1 do
      local current = x <= p[3] and surface.get_tile(x, y).name or nil
      if current ~= name then
        runs[#runs + 1] = {y, start, x - 1, name}
        start, name = x, current
      end
    end
  end
  return runs
end

local function cold_reset(surface, entities, sealed, ports)
  for _, e in ipairs(entities) do
    if belts[e.type] then
      for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
    elseif e.type == "inserter" then
      e.held_stack.clear()
    elseif e.type == "assembling-machine" then
      local recipe = recipe_name(e)
      if recipe then
        e.set_recipe(nil)
        e.set_recipe(recipe)
      end
      e.clear_items_inside()
      e.crafting_progress = 0
      e.bonus_progress = 0
      e.products_finished = 0
    elseif e.type == "reactor" then
      e.burner.currently_burning = nil
      e.burner.inventory.clear()
      e.burner.burnt_result_inventory.clear()
    elseif e.type == "container" then
      e.clear_items_inside()
    end
    if e.fluidbox and #e.fluidbox > 0 then e.clear_fluid_inside() end
    if e.temperature then e.temperature = sealed[e.unit_number] and spec.opening.reactor_temperature or 15 end
    if e.energy > 0 then e.energy = 0 end
  end
  for _, e in ipairs(surface.find_entities_filtered{type = "item-entity"}) do e.destroy() end
  return {
    seed = ports["Breeder"].get_inventory(I.assembling_machine_input).insert{name = U235, count = spec.opening.reserve},
    iron = ports["Iron supply"].insert{name = "iron-plate", count = spec.opening.iron},
    steam = ports["Commissioning steam"].insert_fluid{name = "steam", amount = spec.opening.steam, temperature = 500},
  }
end

local function set_load(e, demand)
  e.power_production = 0
  e.power_usage = demand
  e.electric_buffer_size = demand
  if e.energy > demand then e.energy = demand end
end

local function new_second()
  return {cells = 0, fuel = 0, foreign = 0, reserve_min = nil, customer_j = 0, customer_demand_j = 0, north_j = 0, generated_j = 0}
end

local function phase_start(index, t)
  local p = spec.phases[index]
  local ports = state.ports
  local ore = p.ore > 0 and ports["Raw uranium ore"].insert{name = "uranium-ore", count = p.ore} or 0
  set_load(ports["External customer"], p.customer_mw * 1000000 / 60)
  set_load(ports["North grid meter"], spec.witness_load)
  if index == 1 then
    for _, label in ipairs({"External customer", "North grid meter"}) do
      ports[label].energy = ports[label].power_usage
    end
  end
  state.phase = index
  state.phase_end = t + p.seconds * 60
  state.ore[#state.ore + 1] = {name = p.name, requested = p.ore, inserted = ore}
end

local function begin()
  remote.call("breeder-grid", "stop_rehearsal")
  local surface = game.surfaces[1]
  local ports, sealed = {}, {}
  for _, f in ipairs(spec.fixtures) do
    local e = surface.find_entity(f[1], {f[2], f[3]})
    if e then
      sealed[e.unit_number] = true
      if f[4] then ports[f[4]] = e end
    end
  end
  for _, label in ipairs(spec.ports) do assert(ports[label], "missing fixture " .. label) end
  state.ports = ports
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  local rows, entities, ghosts = facts(surface, sealed)
  state.entities, state.ghosts, state.tiles = rows, ghosts, paving(surface)
  state.reset = cold_reset(surface, entities, sealed, ports)
  state.machines, state.consumers, state.north, state.reactors = {}, {}, {}, {}
  for _, e in ipairs(entities) do
    if e.type == "reactor" then state.reactors[#state.reactors + 1] = e end
    if e.type == "assembling-machine" then state.machines[#state.machines + 1] = {entity = e, recipe = recipe_name(e), finished = 0} end
    if e.type ~= "electric-energy-interface" and (e.get_electric_input_flow_limit() or 0) > 0 then state.consumers[#state.consumers + 1] = e end
    if e.position.y < spec.north_below_y then state.north[#state.north + 1] = e end
  end
  state.stats = game.forces.player.get_item_production_statistics(surface)
  state.base = {burn = state.stats.get_output_count(CELL), spent = state.stats.get_input_count(SPENT), used = state.stats.get_output_count(U238)}
  state.crafts = {}
  state.last = {mill = 0, recycle = 0, used = 0}
  state.events, state.recipe_changes, state.seconds, state.ore = {}, {}, {}, {}
  state.open, state.intervals = {}, {customer = {}, north = {}, meters = {}, plant = {}}
  state.sec = new_second()
  local mill, recycle, cell = prototypes.recipe[MILL], prototypes.recipe[RECYCLE], prototypes.recipe[CELL]
  state.yields = {
    mill = mill.products[1].amount, recycle = recycle.products[1].amount,
    spent_per_recycle = recycle.ingredients[1].amount, cell = cell.products[1].amount,
    cell_fuel_value = prototypes.item[CELL].fuel_value,
  }
  phase_start(1, 0)
end

local function burn_remaining()
  local sum = 0
  for _, e in ipairs(state.reactors) do
    local b = e.burner
    if b.currently_burning and b.currently_burning.name.name == CELL then sum = sum + b.remaining_burning_fuel end
  end
  return sum
end

local function edge(kind, t, bad, detail)
  local open = state.open[kind]
  if bad and open and detail.key ~= open.key then
    state.intervals[kind][#state.intervals[kind] + 1] = {open.start, t, open.max_deficit, open.first}
    state.open[kind], open = nil, nil
  end
  if bad then
    if open then
      if detail.deficit and detail.deficit > open.max_deficit then open.max_deficit = detail.deficit end
    else
      state.open[kind] = {start = t, max_deficit = detail.deficit or 0, first = detail.first, key = detail.key}
    end
  elseif open then
    state.intervals[kind][#state.intervals[kind] + 1] = {open.start, t, open.max_deficit, open.first}
    state.open[kind] = nil
  end
end

local function drain(chest, item)
  local inv = chest.get_inventory(I.chest)
  local count = inv.get_item_count(item)
  local foreign = inv.get_item_count() - count
  if count > 0 then assert(inv.remove{name = item, count = count} == count, "dispatch drain failed") end
  return count, foreign
end

local function sample(t)
  local ports, sec, crafts = state.ports, state.sec, state.crafts
  for _, m in ipairs(state.machines) do
    local e = m.entity
    local finished = e.products_finished
    if finished > m.finished and m.recipe then crafts[m.recipe] = (crafts[m.recipe] or 0) + finished - m.finished end
    m.finished = finished
    local recipe = recipe_name(e)
    if recipe ~= m.recipe then
      state.recipe_changes[#state.recipe_changes + 1] = {t, e.unit_number, recipe or ""}
      m.recipe = recipe
    end
  end
  local used = state.stats.get_output_count(U238) - state.base.used
  local mill, recycle = crafts[MILL] or 0, crafts[RECYCLE] or 0
  local last = state.last
  if mill ~= last.mill or recycle ~= last.recycle or used ~= last.used then
    state.events[#state.events + 1] = {t, mill - last.mill, recycle - last.recycle, used - last.used}
    last.mill, last.recycle, last.used = mill, recycle, used
  end
  local cells, foreign_cells = drain(ports["Fuel-cell dispatch"], CELL)
  local fuel, foreign_fuel = drain(ports["Nuclear-fuel dispatch"], FUEL)
  sec.cells, sec.fuel = sec.cells + cells, sec.fuel + fuel
  sec.foreign = math.max(sec.foreign, foreign_cells + foreign_fuel)
  local reserve = 0
  for _, e in ipairs(state.north) do reserve = reserve + holding(e, U235) end
  if sec.reserve_min == nil or reserve < sec.reserve_min then sec.reserve_min = reserve end
  local customer, north, turbine = ports["External customer"], ports["North grid meter"], ports["Island turbine"]
  sec.customer_j = sec.customer_j + math.min(customer.power_usage, customer.energy)
  sec.customer_demand_j = sec.customer_demand_j + customer.power_usage
  sec.north_j = sec.north_j + math.min(north.power_usage, north.energy)
  sec.generated_j = sec.generated_j + turbine.energy_generated_last_tick
  local tolerance = spec.deficit_tolerance_j
  edge("customer", t, customer.power_usage - customer.energy > tolerance, {deficit = customer.power_usage - customer.energy})
  edge("north", t, north.power_usage - north.energy > tolerance, {deficit = north.power_usage - north.energy})
  local network, offender = turbine.electric_network_id, nil
  for _, meter in ipairs({customer, north}) do
    if not offender and (not network or meter.electric_network_id ~= network) then
      offender = {name = meter.name, network = meter.electric_network_id or -1, turbine_network = network or -1}
    end
  end
  edge("meters", t, offender ~= nil, {first = offender, key = offender and offender.name})
  offender = nil
  for _, e in ipairs(state.consumers) do
    if not network or e.electric_network_id ~= network or unpowered[e.status] then
      offender = {name = e.name, x = e.position.x, y = e.position.y, status = e.status, network = e.electric_network_id or -1}
      break
    end
  end
  edge("plant", t, offender ~= nil, {first = offender, key = offender and (offender.name .. "@" .. offender.x .. "," .. offender.y)})
  if t % 60 == 0 then
    sec.t, sec.phase = t, state.phase
    sec.crafts = {}
    for recipe, count in pairs(crafts) do sec.crafts[recipe] = count end
    sec.burn_started = state.stats.get_output_count(CELL) - state.base.burn
    sec.spent_produced = state.stats.get_input_count(SPENT) - state.base.spent
    sec.used_238 = used
    sec.burn_remaining_j = burn_remaining()
    state.seconds[#state.seconds + 1] = sec
    state.sec = new_second()
  end
  if t == state.phase_end and state.phase < #spec.phases then phase_start(state.phase + 1, t) end
end

local function finish(t)
  for kind, _ in pairs(state.intervals) do edge(kind, t + 1, false, {}) end
  dst.write_trace(input.world_id, {
    schema = "breeder-enrichment-grid-trace-v1",
    init_tick = state.init_tick,
    ticks = t,
    actor = state.actor,
    entities = state.entities,
    ghosts = state.ghosts,
    tiles = state.tiles,
    reset = state.reset,
    yields = state.yields,
    ore = state.ore,
    rollups_1hz = state.seconds,
    u238_events = state.events,
    recipe_changes = state.recipe_changes,
    intervals = state.intervals,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    begin()
    return
  end
  sample(n - 1)
  if n == input.ticks then finish(n - 1) end
end)
