local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local SKIP = {}
for _, t in ipairs(spec.skip_types) do SKIP[t] = true end

local function fixture(r)
  local e = game.surfaces[1].find_entity(r[1], {r[2], r[3]})
  if e and not e.minable then return e end
  return false
end

local function group(key)
  local out = {}
  for i, r in ipairs(spec.groups[key]) do out[i] = fixture(r) end
  return out
end

local function config(e)
  local row = {}
  if e.type == "assembling-machine" then
    local recipe = e.get_recipe()
    row.recipe = recipe and recipe.name or ""
  elseif e.type == "inserter" then
    local filter = e.use_filters and e.get_filter(1)
    row.filter = filter and filter.name or ""
  elseif e.type == "container" then
    row.bar = e.get_inventory(defines.inventory.chest).get_bar()
  elseif e.type == "train-stop" then
    row.stop = e.backer_name
    row.limit = e.trains_limit
  elseif e.type == "pump" then
    local b = e.get_control_behavior()
    local c = b and b.circuit_condition
    row.cb = c and table.concat({tostring(b.circuit_enable_disable), c.first_signal and c.first_signal.name or "",
      c.comparator or "", tostring(c.constant or "")}, "|") or ""
  end
  return row
end

local function scan()
  local fixtures, others, carriages = {}, {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities_filtered{force = "player"}) do
      if not SKIP[e.type] then
        if e.type == "locomotive" or e.type == "cargo-wagon" then
          carriages[#carriages + 1] = {name = e.name, built = e.minable, surface = surface.name}
        elseif not e.minable then
          local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, direction = e.direction,
            surface = surface.name, wires = dst.wire_facts(e)}
          for k, v in pairs(config(e)) do row[k] = v end
          fixtures[#fixtures + 1] = row
        else
          local items = e.prototype.items_to_place_this
          others[#others + 1] = {name = e.name, type = e.type, item = items and items[1] and items[1].name or e.name,
            x = e.position.x, y = e.position.y, surface = surface.name, quality = e.quality.name}
        end
      end
    end
  end
  local consists = {}
  for _, wagon in pairs(game.surfaces[1].find_entities_filtered{name = "cargo-wagon", force = "player"}) do
    if not wagon.minable then
      local names = {}
      for _, c in ipairs(wagon.train.carriages) do names[#names + 1] = c.name .. (c.minable and "+built" or "") end
      consists[#consists + 1] = table.concat(names, ",")
    end
  end
  table.sort(consists)
  return fixtures, others, {carriages = carriages, consists = consists}
end

local function gates()
  local bits = {}
  for _, e in ipairs(state.gates) do bits[#bits + 1] = (e and e.valid and e.active) and "1" or "0" end
  return table.concat(bits)
end

local function dark()
  for _, e in ipairs(state.radars) do
    if e and e.valid and e.energy > 0 then return false end
  end
  return true
end

local function alive()
  local n = 0
  for _, e in ipairs(state.bridge) do if e and e.valid then n = n + 1 end end
  return n
end

local function cargo(wagon)
  local inv = wagon.get_inventory(defines.inventory.cargo_wagon)
  local out = {}
  for i, item in ipairs(spec.freight) do out[i] = inv.get_item_count(item) end
  return out
end

local function berthed(wagon)
  local train = wagon.train
  return state.east and train.state == defines.train_state.wait_station and train.station == state.east or false
end

local function unload()
  for i, wagon in ipairs(state.wagons) do
    if wagon.valid then
      local now, at = cargo(wagon), berthed(wagon)
      local visit = state.visit[i]
      if at then
        if visit then
          visit.last = now
        else
          state.visit[i] = {arrival = now, last = now}
        end
      elseif visit then
        for k = 1, #now do
          local net = visit.arrival[k] - visit.last[k]
          if net > 0 then state.unloaded[k] = state.unloaded[k] + net end
        end
        state.visit[i] = nil
      end
    else
      state.visit[i] = nil
    end
  end
end

local function contents(e, fluid)
  local out = {}
  if fluid then
    for name, amount in pairs(e.get_fluid_contents()) do out[name] = (out[name] or 0) + amount end
  else
    for idx = 1, e.get_max_inventory_index() do
      local inv = e.get_inventory(idx)
      if inv then
        for _, stack in ipairs(inv.get_contents()) do out[stack.name] = (out[stack.name] or 0) + stack.count end
      end
    end
  end
  return out
end

local function read_bins()
  local stock, foreign, detail = {}, 0, {}
  for i, bin in ipairs(state.bins) do
    local held = 0
    for _, e in ipairs(bin.entities) do
      if e and e.valid then
        for name, amount in pairs(contents(e, bin.fluid)) do
          if name == bin.allowed then
            held = held + amount
          else
            foreign = foreign + amount
            detail[#detail + 1] = ("%s@%g,%g:%s=%g"):format(bin.key, e.position.x, e.position.y, name, amount)
          end
        end
      end
    end
    stock[i] = held
  end
  return {stock = stock, foreign = foreign, foreign_detail = detail}
end

local function power()
  for i, e in ipairs(state.radars) do
    if e and e.valid and e.active and e.is_connected_to_electric_network() then
      state.supplied[i] = state.supplied[i] + math.min(e.energy, state.demand)
    end
  end
end

local function sample(tick)
  local surface = game.surfaces[1]
  local force = game.forces.player
  local items = force.get_item_production_statistics(surface)
  local fluids = force.get_fluid_production_statistics(surface)
  local kills = force.get_kill_count_statistics(surface)
  local row = {t = tick, prod = {}, burned = items.get_output_count("solid-fuel"), kills = 0, finished = {},
    unloaded = {}, supplied = {}, stock = {}, foreign = 0, alive = alive()}
  for _, name in ipairs(spec.produced_items) do row.prod[#row.prod + 1] = items.get_input_count(name) end
  for _, name in ipairs(spec.produced_fluids) do row.prod[#row.prod + 1] = fluids.get_input_count(name) end
  for _, name in ipairs(spec.raiders) do row.kills = row.kills + kills.get_input_count(name) end
  for i, e in ipairs(state.customers) do row.finished[i] = (e and e.valid) and e.products_finished or 0 end
  for i, v in ipairs(state.unloaded) do
    local pending = 0
    for _, visit in pairs(state.visit) do
      local net = visit.arrival[i] - visit.last[i]
      if net > 0 then pending = pending + net end
    end
    row.unloaded[i] = v + pending
  end
  for i, v in ipairs(state.supplied) do row.supplied[i] = v end
  local bins = read_bins()
  row.stock = bins.stock
  row.foreign = bins.foreign
  if #bins.foreign_detail > 0 then row.foreign_detail = bins.foreign_detail end
  state.samples[#state.samples + 1] = row
end

local function begin()
  state.bins = {}
  for i, bin in ipairs(spec.bins) do
    state.bins[i] = {key = bin.key, allowed = bin.allowed, fluid = bin.fluid, entities = group(bin.key)}
  end
  state.handoff_bins = read_bins()
  local has_reset = dst.has_world_hook("reset_shift")
  if has_reset then
    dst.stop_rehearsal(true)
    state.inspect = dst.world_inspect(true)
    state.reset = dst.reset_shift({}, true)
  else
    state.inspect = {schema_version = "v1"}
  end
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.fixtures, state.others, state.rolling = scan()
  state.radars = group("customer_radars")
  state.bridge = group("bridge")
  state.customers = group("customers")
  state.gates = group("gates")
  state.east = fixture(spec.east_stop) or nil
  for i, bin in ipairs(spec.bins) do
    state.bins[i] = {key = bin.key, allowed = bin.allowed, fluid = bin.fluid, entities = group(bin.key)}
  end
  state.wagons = {}
  for _, wagon in pairs(game.surfaces[1].find_entities_filtered{name = "cargo-wagon", force = "player"}) do
    if not wagon.minable then state.wagons[#state.wagons + 1] = wagon end
  end
  table.sort(state.wagons, function(a, b) return a.unit_number < b.unit_number end)
  state.visit, state.unloaded, state.supplied = {}, {}, {}
  for i = 1, #spec.freight do state.unloaded[i] = 0 end
  for i = 1, #state.radars do state.supplied[i] = 0 end
  state.demand = prototypes.entity.radar.get_max_energy_usage()
  state.samples, state.gate_edges, state.dark_edges, state.alive_edges = {}, {}, {}, {}
  if has_reset then
    state.start_tick = dst.start_shift({phases = spec.schedule, reset = false}, true).start_tick
  else
    state.start_tick = remote.call("blackstart", "start", spec.schedule)
  end
end

local function step(tick)
  unload()
  power()
  local g, d, a = gates(), dark(), alive()
  if g ~= state.last_gates then state.gate_edges[#state.gate_edges + 1] = {tick, g}; state.last_gates = g end
  if d ~= state.last_dark then state.dark_edges[#state.dark_edges + 1] = {tick, d}; state.last_dark = d end
  if a ~= state.last_alive then state.alive_edges[#state.alive_edges + 1] = {tick, a}; state.last_alive = a end
  if tick % spec.sample_ticks == 0 then sample(tick) end
end

local function finish()
  dst.write_trace(input.world_id, {
    schema = "chem-rail-blackstart-trace-v1",
    init_tick = state.init_tick,
    begin_tick = state.begin_tick,
    start_tick = state.start_tick,
    ticks = state.n,
    demand_per_tick = state.demand,
    inspect = state.inspect,
    actor = state.actor,
    reset = state.reset,
    handoff_bins = state.handoff_bins,
    fixtures = state.fixtures,
    others = state.others,
    rolling = state.rolling,
    wagons = #state.wagons,
    east_stop = state.east ~= nil,
    gate_edges = state.gate_edges,
    dark_edges = state.dark_edges,
    alive_edges = state.alive_edges,
    samples = state.samples,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function(event)
  local n = state.n + 1
  state.n = n
  if n == 1 then
    state.begin_tick = event.tick
    begin()
  end
  step(event.tick)
  if n == input.ticks then finish() end
end)
