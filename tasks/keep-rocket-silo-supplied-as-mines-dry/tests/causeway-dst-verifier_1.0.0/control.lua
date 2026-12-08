local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local S = {n = 0, edges = {}, seconds = {}, cum = {plant = 0, yard = 0, merge = 0}, phase_max = {stage = 0, inlet = 0, contam = 0}}

local function call(method, ...)
  return remote.call("causeway", method, ...)
end

local function key(e)
  return e.unit_number or (e.name .. ":" .. e.position.x .. ":" .. e.position.y)
end

local function place_item(e)
  local items = e.prototype.items_to_place_this or {}
  for _, item in pairs(items) do
    if spec.kit[item.name] then return item end
  end
  return items[1]
end

local function handoff_facts()
  local fixed = {}
  for _, entry in ipairs(S.world.fixed) do
    if entry.entity.valid then fixed[key(entry.entity)] = true end
  end
  local others, wires = {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type ~= "character" and e.type ~= "resource" then
        local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y,
          surface = surface.name, force = e.force.name, quality = e.quality.name}
        if fixed[key(e)] then
          local circuit = {}
          for _, w in ipairs(dst.wire_facts(e)) do
            if w[1] <= 4 then circuit[#circuit + 1] = w end
          end
          if #circuit > 0 then
            row.wires = circuit
            local cb = e.type == "inserter" and e.get_control_behavior()
            if cb then row.enable_disable = cb.circuit_enable_disable end
            wires[#wires + 1] = row
          end
        else
          if e.type == "entity-ghost" then
            row.ghost = e.ghost_name
          elseif e.type == "item-entity" then
            row.item, row.count = e.stack.name, e.stack.count
          else
            local item = place_item(e)
            if item then row.item, row.count = item.name, item.count end
          end
          others[#others + 1] = row
        end
      end
    end
  end
  return others, wires
end

local function supply_items()
  local out = {}
  for name, proto in pairs(prototypes.item) do
    if proto.fuel_value > 0 then out[name] = true end
  end
  local function add(ingredients)
    for _, ing in ipairs(ingredients) do
      if ing.type == "item" then out[ing.name] = true end
    end
  end
  for _, entry in ipairs(S.world.fixed) do
    local e = entry.entity
    if e.valid and (e.type == "assembling-machine" or e.type == "rocket-silo") then add(e.get_recipe().ingredients) end
  end
  for _, plate in ipairs{"iron-plate", "copper-plate", "steel-plate"} do add(prototypes.recipe[plate].ingredients) end
  return out
end

local function ground_feed()
  local surface = game.surfaces[1]
  local supply = supply_items()
  local tiles = {}
  for _, e in pairs(surface.find_entities_filtered{type = "inserter"}) do
    local p = e.pickup_position
    tiles[math.floor(p.x) .. ":" .. math.floor(p.y)] = true
  end
  local out = {}
  for _, e in pairs(surface.find_entities_filtered{type = "item-entity"}) do
    if tiles[math.floor(e.position.x) .. ":" .. math.floor(e.position.y)] then
      out[#out + 1] = {item = e.stack.name, count = e.stack.count, x = e.position.x, y = e.position.y,
        supply = supply[e.stack.name] == true}
    end
  end
  return out
end

local function consumers()
  local w = S.world
  local main = w.steam.main_output.electric_network_id
  local plant_net = w.factory.power_input.electric_network_id
  local reserve = w.reserve.output.electric_network_id
  local yard_net = w.connections.yard_input.electric_network_id
  local fixed, yard_arms, loaders = {}, {}, {}
  for _, port in pairs(w.rail.ports) do
    for _, e in ipairs(port.arms) do yard_arms[e.unit_number] = true end
  end
  for _, rec in ipairs(w.rail.trains) do
    for _, e in ipairs(rec.loaders) do loaders[e.unit_number] = true end
  end
  for _, entry in ipairs(w.fixed) do
    if entry.entity.valid and entry.entity.unit_number then fixed[entry.entity.unit_number] = true end
  end
  local plant, yard = {}, {}
  for _, e in ipairs(game.surfaces[1].find_entities_filtered{force = "player"}) do
    local source = e.prototype.electric_energy_source_prototype
    if source and (source.usage_priority == "primary-input" or source.usage_priority == "secondary-input") then
      local unit, net = e.unit_number, e.electric_network_id
      if yard_arms[unit] or (not fixed[unit] and net and (net == reserve or net == yard_net)) then
        yard[#yard + 1] = e
      elseif not loaders[unit] and (fixed[unit] or (net and (net == main or net == plant_net))) then
        plant[#plant + 1] = e
      end
    end
  end
  return plant, yard
end

local function unserved(list, net)
  local demand, missing = 0, 0
  for _, e in ipairs(list) do
    if e.valid and e.active then
      demand = demand + 1
      if e.electric_network_id ~= net or e.status == defines.entity_status.no_power then missing = missing + 1 end
    end
  end
  return demand > 0 and missing / demand or 0
end

local function measure_power()
  local w = S.world
  local main = w.steam.main_output.electric_network_id
  local reserve = w.reserve.output.electric_network_id
  if main == reserve then S.cum.merge = S.cum.merge + 1 end
  S.cum.plant = S.cum.plant + (w.factory.power_input.electric_network_id == main and unserved(S.plant, main) or 1)
  S.cum.yard = S.cum.yard + (w.connections.yard_input.electric_network_id == reserve and unserved(S.yard, reserve) or 1)
end

local function chest_tally(chest, item)
  local inv = chest.get_inventory(defines.inventory.chest)
  local n = inv.get_item_count()
  return n, n - inv.get_item_count{name = item, quality = "normal"}
end

local function measure_stock()
  local w, sec = S.world, S.sec
  local staged, wrong = 0, 0
  for item, port in pairs(w.rail.ports) do
    for _, chest in ipairs(port.chests) do
      local n, bad = chest_tally(chest, item)
      staged, wrong = staged + n, wrong + bad
    end
  end
  local iron, iron_bad = chest_tally(w.factory.iron_input, "iron-ore")
  local copper, copper_bad = chest_tally(w.factory.copper_input, "copper-ore")
  local joules = 0
  for _, a in ipairs(w.steam.accumulators) do joules = joules + a.energy end
  sec.stage = math.max(sec.stage or 0, staged)
  sec.inlet = math.max(sec.inlet or 0, iron + copper)
  sec.contam = math.max(sec.contam or 0, wrong + iron_bad + copper_bad)
  sec.acc = math.min(sec.acc or joules, math.floor(joules))
  local pm = S.phase_max
  pm.stage = math.max(pm.stage, staged)
  pm.inlet = math.max(pm.inlet, iron + copper)
  pm.contam = math.max(pm.contam, wrong + iron_bad + copper_bad)
end

local function seam(points)
  local n = 0
  for _, point in ipairs(points) do
    if point.entity.valid then n = n + point.entity.amount end
  end
  return n
end

local function cargo(rec)
  return rec.wagon.get_inventory(defines.inventory.cargo_wagon)
end

local function edge(kind, train, extra, tick)
  local row = extra or {}
  row.t, row.kind, row.train = tick or S.rel, kind, train
  S.edges[#S.edges + 1] = row
end

local function poll_trains()
  for j, rec in ipairs(S.world.rail.trains) do
    local prev = S.trains[j]
    local active = not rec.locomotive.train.manual_mode
    if active and not prev.active then
      edge("dispatch", j)
      prev.cleared = false
    elseif prev.active and not active then
      local pm = S.phase_max
      edge("return", j, {plant = S.cum.plant, yard = S.cum.yard, merge = S.cum.merge,
        stage = pm.stage, inlet = pm.inlet, contam = pm.contam})
    end
    if active and not prev.cleared and cargo(rec).get_item_count(rec.item) == 0 then
      edge("clear", j)
      prev.cleared = true
    end
    prev.active = active
  end
end

local function sample()
  local w = S.world
  local unshipped, trains = {}, {}
  for j, rec in ipairs(w.rail.trains) do
    local n = cargo(rec).get_item_count(rec.item)
    for _, stock in ipairs(rec.stocks) do n = n + stock.get_item_count(rec.item) end
    for _, arm in ipairs(rec.loaders) do
      if arm.held_stack.valid_for_read then n = n + arm.held_stack.count end
    end
    unshipped[rec.item] = n
    trains[j] = {active = not rec.locomotive.train.manual_mode, cargo = cargo(rec).get_item_count()}
  end
  local sec = S.sec
  S.seconds[#S.seconds + 1] = {t = S.rel, prod = call("production"), unshipped = unshipped, trains = trains,
    iron_seam = seam(w.iron_seam), coal_seam = seam(w.steam.seam),
    plant = S.cum.plant, yard = S.cum.yard, merge = S.cum.merge,
    stage = sec.stage, inlet = sec.inlet, contam = sec.contam, acc = sec.acc}
  S.sec = {}
end

local function profile(index)
  local p = spec.phases[index]
  call("profile", p.radars, p.surge)
  S.phase_max = {stage = 0, inlet = 0, contam = 0}
  edge("profile", 0, {phase = index, radars = p.radars, surge = p.surge})
end

local function fleet_idle()
  return call("fleet_idle")
end

local function begin()
  S.init_tick = game.tick
  S.world = call("observe")
  S.inspect = dst.world_inspect(false)
  S.actor = dst.actor_audit{expected_seats = 1, permission_group = "Default", denied_actions = spec.denied_actions}
  S.env_check = call("check", true, spec.inert_types)
  S.others, S.fixed_wires = handoff_facts()
  if dst.has_world_hook("reset_shift") then
    dst.stop_rehearsal(true)
    S.reset = dst.reset_shift({}, true)
    S.start_mode = "cold_reset"
  else
    assert(not spec.require_world_hook, "world is missing dst_world.reset_shift")
    call("prepare_shift")
    S.start_mode = "warm_continuation"
  end
  S.prep_tick = game.tick
end

local function start()
  if S.start_mode == "cold_reset" then
    S.started_with = dst.start_shift({}, true)
  else
    call("start_shift")
  end
  S.start_tick, S.rel = game.tick, 0
  S.settle_ticks = game.tick - S.prep_tick
  S.world = call("observe")
  S.plant, S.yard = consumers()
  S.trains, S.initial_trains = {}, {}
  for j, rec in ipairs(S.world.rail.trains) do
    local active = not rec.locomotive.train.manual_mode
    local n = cargo(rec).get_item_count(rec.item)
    S.trains[j] = {active = active, cleared = n == 0}
    S.initial_trains[j] = {active = active, cargo = n}
  end
  S.ground_feed = ground_feed()
  S.bounds = {0}
  for i, p in ipairs(spec.phases) do S.bounds[i + 1] = S.bounds[i] + p.ticks end
  S.sec = {}
  profile(1)
  measure_stock()
  sample()
end

local function phase_at(rel)
  for i = 1, #spec.phases do
    if rel <= S.bounds[i + 1] then return i end
  end
  return nil
end

local function step()
  S.rel = game.tick - S.start_tick
  local rel, p = S.rel, phase_at(S.rel)
  if p then
    for _, r in ipairs(spec.phases[p].releases) do
      if rel - S.bounds[p] == r[1] then
        call("dispatch", r[2] ~= 0 and r[2] or nil)
        edge("release", r[2])
      end
    end
  end
  measure_power()
  measure_stock()
  poll_trains()
  if rel % 60 == 0 then sample() end
  local last = S.bounds[#S.bounds]
  if p and p < #spec.phases and rel == S.bounds[p + 1] then
    profile(p + 1)
  elseif rel == last then
    call("prepare_shift")
    edge("cancel_queued", 0)
  elseif rel == last + spec.drain_ticks then
    S.done = true
    dst.write_trace(input.world_id, {
      schema = "causeway-dst-trace-v1",
      init_tick = S.init_tick,
      prep_tick = S.prep_tick,
      start_tick = S.start_tick,
      settle_ticks = S.settle_ticks,
      start_mode = S.start_mode,
      inspect = S.inspect,
      actor = S.actor,
      env_check = S.env_check,
      others = S.others,
      fixed_wires = S.fixed_wires,
      ground_feed = S.ground_feed,
      initial_trains = S.initial_trains,
      consumers = {plant = #S.plant, yard = #S.yard},
      edges = S.edges,
      seconds = S.seconds,
    }, input.source_sha256)
  end
end

script.on_event(defines.events.on_train_changed_state, function(event)
  if not S.start_tick or S.done or event.train.state ~= defines.train_state.wait_station then return end
  for j, rec in ipairs(S.world.rail.trains) do
    local train = rec.locomotive.train
    if event.train.id == train.id and train.station == rec.source then edge("source", j, nil, event.tick - S.start_tick) end
  end
end)

script.on_event(defines.events.on_tick, function()
  S.n = S.n + 1
  if S.n == 1 then begin() end
  if S.done then return end
  if S.start_tick then
    step()
  elseif game.tick % 15 == 0 and (game.tick - S.prep_tick >= spec.settle_max_ticks or fleet_idle()) then
    start()
  end
  if S.n == input.ticks and not S.done then
    dst.write_incomplete_trace(input.world_id, "tick budget exhausted before drain end", {start_mode = S.start_mode}, input.source_sha256)
  end
end)
