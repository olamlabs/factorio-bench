local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local PRODUCTS = spec.products
local WS = defines.train_state
local n, init_tick = 0, nil
local refs, role, stack = nil, {}, {}
local flow, epoch, limit = {}, {}, {}
local hands, origin, delivered, last_station = {}, {}, {0, 0, 0, 0}, {}
local visits, open_visit, fuel_visit, siding, at_station = {}, {}, {}, {}, {}
local seeded, payload_seen, demands = nil, {}, nil
local blackstart, regulation, await_outage, fault, fault_train = nil, false, false, nil, nil
local step, step_index, step_start = nil, 0, 0
local T = {schema = "interrupt-trains-trace-v1", receipts = {}, wrong = {}, stations = {}, visits = visits, fuel_visits = {},
  siding = {}, payload_log = {}, marks = {}, untils = {}, closures = {}, seeds = {}}

local function yard(method, ...) return remote.call("dst_verifier_yard", method, ...) end

local function contents(train)
  local out = {}
  for _, item in pairs(train.get_contents()) do out[item.name] = (out[item.name] or 0) + item.count end
  return out
end

local function slots(train)
  local wagon = train.cargo_wagons[1]
  local cap = wagon and refs.capacities[wagon.unit_number]
  return cap and cap / 100
end

local function in_box(b, box)
  return b.left_top.x > box[1] and b.right_bottom.x < box[3] and b.left_top.y > box[2] and b.right_bottom.y < box[4]
end

local function stopped_on(train, boxes)
  if train.speed ~= 0 or (train.state ~= WS.wait_station and train.state ~= WS.wait_signal and train.state ~= WS.destination_full) then return false end
  for _, e in pairs(train.carriages) do
    local inside = false
    for _, box in ipairs(boxes) do inside = inside or in_box(e.bounding_box, box) end
    if not inside then return false end
  end
  return true
end

local function set_source(i, mode, cap)
  epoch[i] = yard("source", i, mode, cap)
  flow[i], limit[i] = mode, cap
end

local function close_source(i)
  epoch[i], limit[i] = yard("close_source", i), 0
end

local function train_rows()
  local rows = {}
  for _, t in pairs(game.train_manager.get_trains{}) do
    local st = t.station and role[t.station.unit_number]
    rows[#rows + 1] = {id = t.id, cargo = contents(t), manual = t.manual_mode, station = st and st[1] or "", station_index = st and st[2] or 0,
      fuel = t.front_stock.get_fuel_inventory().get_item_count("coal")}
  end
  return rows
end

local update_siding

local function mark(label)
  for _, t in pairs(game.train_manager.get_trains{}) do update_siding(t) end
  T.marks[#T.marks + 1] = {label = label, tick = n, delivered = {delivered[1], delivered[2], delivered[3], delivered[4]}, trains = train_rows(),
    bunker = refs.bunker.get_inventory(defines.inventory.chest).get_item_count("coal")}
end

local function audit_fleet()
  local pair = {}
  for i, e in ipairs(refs.rolling) do if e.valid and e.type == "locomotive" then pair[e.unit_number] = refs.rolling[i + 1] end end
  local trains = {}
  for _, t in pairs(game.train_manager.get_trains{}) do
    local schedule = t.get_schedule()
    local records, interrupts = {}, {}
    for _, r in ipairs(schedule.get_records()) do
      records[#records + 1] = {station = r.station or "", temporary = r.temporary == true, interrupt = r.created_by_interrupt == true}
    end
    for _, it in ipairs(schedule.get_interrupts()) do
      local targets = {}
      for _, r in ipairs(it.targets) do targets[#targets + 1] = r.station or "" end
      interrupts[#interrupts + 1] = {name = it.name, targets = targets}
    end
    local wagon = t.cargo_wagons[1]
    local inv = wagon and wagon.get_inventory(defines.inventory.cargo_wagon)
    local filters = 0
    if inv then for s = 1, #inv do if inv.get_filter(s) then filters = filters + 1 end end end
    trains[#trains + 1] = {id = t.id, group = t.group or "", manual = t.manual_mode, carriages = #t.carriages, wagons = #t.cargo_wagons,
      front = #t.locomotives.front_movers, back = #t.locomotives.back_movers,
      paired = t.front_stock ~= nil and wagon ~= nil and pair[t.front_stock.unit_number] == wagon,
      bar = inv and inv.get_bar() or 0, slots = slots(t) or 0, wagon_filters = filters, records = records, interrupts = interrupts}
  end
  return trains
end

local function far(a, b) return math.abs(a.x - b.x) > 0.01 or math.abs(a.y - b.y) > 0.01 end

local function audit_fixtures()
  local diffs, known = {}, {}
  local function diff(f, field) diffs[#diffs + 1] = f.name .. "@" .. f.position.x .. "," .. f.position.y .. ":" .. field end
  for _, f in ipairs(refs.fixture) do
    local e = f.entity
    if not e.valid then diff(f, "missing") else
      known[e.unit_number] = true
      if e.name ~= f.name or e.force.name ~= f.force or e.direction ~= f.direction or far(e.position, f.position) then diff(f, "moved") end
      if e.type == "inserter" then
        local filter = e.get_filter(1)
        if (filter and filter.name) ~= f.filter or far(e.pickup_position, f.pickup) or far(e.drop_position, f.drop) then diff(f, "inserter") end
      end
      if e.type == "train-stop" and e.train_stop_priority ~= f.priority then diff(f, "priority") end
      local wires = {}
      for id, connector in pairs(e.get_wire_connectors(false)) do
        for _, c in pairs(connector.real_connections) do
          local key = id .. ":" .. c.target.owner.unit_number .. ":" .. c.target.wire_connector_id
          wires[key] = true
          if not f.wires[key] then diff(f, "new-wire") end
        end
      end
      for key in pairs(f.wires) do if not wires[key] then diff(f, "removed-wire") end end
    end
  end
  for _, e in ipairs(refs.rolling) do if e.valid then known[e.unit_number] = true end end
  for i, s in ipairs(refs.sources) do
    local filters = s.chest.infinity_container_filters
    local f = filters[1]
    if #filters ~= 1 or f.name ~= PRODUCTS[s.product] or f.count ~= 1000 or f.mode ~= "at-least" then diffs[#diffs + 1] = "provider-chest-" .. i end
  end
  for _, msg in ipairs(yard("audit_seals")) do diffs[#diffs + 1] = msg end
  local extra, characters = {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type == "character" then characters[#characters + 1] = e.unit_number
      elseif not (known[e.unit_number] or e.type == "item-entity" or e.type == "entity-ghost" or e.type == "tile-ghost"
        or e.type == "character-corpse" or e.type == "deconstructible-tile-proxy") then
        extra[#extra + 1] = e.name .. "@" .. surface.name .. ":" .. e.position.x .. "," .. e.position.y
      end
    end
  end
  return diffs, extra, characters
end

local function audit()
  local actor = dst.actor_audit{expected_seats = 1, denied_actions = spec.denied_actions}
  refs = yard("refs")
  for i, s in ipairs(refs.sources) do role[s.stop.unit_number] = {"src", i} end
  for i, r in ipairs(refs.requests) do role[r.stop.unit_number] = {"rcv", i} end
  role[refs.fuel_stop.unit_number] = {"fuel", 0}
  role[refs.depot.unit_number] = {"depot", 0}
  for _, name in ipairs(PRODUCTS) do stack[name] = prototypes.item[name].stack_size end
  local diffs, extra, characters = audit_fixtures()
  local player = game.players[1]
  local names = {sources = {}, source_products = {}, receivers = {}, fuel = refs.fuel_stop.backer_name, depot = refs.depot.backer_name}
  for i, s in ipairs(refs.sources) do names.sources[i], names.source_products[i] = s.stop.backer_name, s.product end
  for i, r in ipairs(refs.requests) do names.receivers[i] = r.stop.backer_name end
  T.audit = {actor = actor, initial_character = refs.initial_character or 0, characters = characters,
    attached_character = player and player.character and player.character.unit_number or 0,
    fixture_diffs = diffs, extra_entities = extra, trains = audit_fleet(), names = names}
  T.stack = stack
end

local function full_payload(p)
  for _, t in pairs(game.train_manager.get_trains{}) do
    local s = slots(t)
    if s and t.get_item_count(PRODUCTS[p]) >= s * stack[PRODUCTS[p]] then return true end
  end
  return false
end

local function fleet_cargo()
  local coal, other = 0, 0
  for _, t in pairs(game.train_manager.get_trains{}) do
    coal = coal + t.get_item_count("coal")
    for p = 1, 3 do other = other + t.get_item_count(PRODUCTS[p]) end
  end
  return coal, other
end

local CONDITIONS = {
  bunker_carried = function() return refs.bunker.get_inventory(defines.inventory.chest).get_item_count("coal") >= seeded.carried_coal end,
  receiver4_clear = function() return refs.requests[4].stop.trains_count == 0 end,
  source8_clear = function() return refs.sources[8].stop.trains_count == 0 end,
  full_copper = function() return full_payload(2) end,
  full_steel = function() return full_payload(3) end,
  coal_captured = function()
    local coal, other = fleet_cargo()
    return coal >= 200 and other > 0
  end,
}

local function seed(payloads, coal_source, keep_cargo)
  local bunker = refs.bunker.get_inventory(defines.inventory.chest).get_item_count("coal")
  yard("seed", payloads, keep_cargo == true)
  local loaded, carried = {}, 0
  for _, t in pairs(game.train_manager.get_trains{}) do
    carried = carried + t.get_item_count("coal")
    local payload = {}
    for p = 1, 3 do
      local amount = t.get_item_count(PRODUCTS[p])
      if amount > 0 then payload[PRODUCTS[p]] = amount end
    end
    if next(payload) then loaded[tostring(t.id)] = payload end
  end
  seeded = {tick = n, carried_coal = carried, loaded = loaded, bunker_before = bunker}
  payload_seen = {}
  T.seeds[#T.seeds + 1] = seeded
  if coal_source ~= 0 then blackstart = {base = delivered[4], carried = carried, source = coal_source} end
end

local OPS = {
  sources = function(on, continuous, cap)
    local selected, steady = {}, {}
    for _, i in ipairs(on) do selected[i] = true end
    for _, i in ipairs(continuous) do steady[i] = true end
    for i = 1, #refs.sources do
      set_source(i, selected[i] and (steady[i] and "continuous" or "burst") or "off", selected[i] and cap or 0)
    end
  end,
  source_limit = function(i, cap) set_source(i, flow[i], cap) end,
  close_source = function(i) close_source(i) end,
  receiver = function(i, open) yard("receiver", i, open) end,
  fuel_limit = function(v) yard("fuel_limit", v) end,
  feeder = function(single) yard("feeder", single) end,
  demand = function(products, volume)
    demands = {}
    for _, p in ipairs(products) do demands[p] = delivered[p] + volume end
  end,
  demand_off = function() demands = nil end,
  arm_outage = function() await_outage = true end,
  seed = seed,
  regulation_off = function() regulation = false end,
  mark = mark,
}

local function advance_plan()
  while true do
    if step then
      if step[1] == "run" and n - step_start < step[2] then return end
      if step[1] == "until" then
        local met = CONDITIONS[step[2]]()
        if not met and n - step_start < step[3] then return end
        T.untils[#T.untils + 1] = {label = step[4], start = step_start, tick = n, met = met}
      end
      step = nil
    end
    local s = spec.plan[step_index + 1]
    if not s then return end
    step_index = step_index + 1
    if s[1] == "run" or s[1] == "until" then
      step, step_start = s, n
    else
      OPS[s[1]](table.unpack(s, 2))
    end
  end
end

local function close_visit(t, reason, cargo)
  local v = open_visit[t.id]
  v.finish, v.reason, v.cargo = n, reason, cargo
  open_visit[t.id] = nil
end

local function on_arrive(t, st, r)
  local cargo = contents(t)
  T.stations[#T.stations + 1] = {n, t.id, "a", r[1], r[2], cargo}
  if r[1] == "rcv" then
    local schedule = t.get_schedule()
    local record = schedule.get_record{schedule_index = schedule.current}
    origin[r[2]] = {train = t.id, param = record ~= nil and record.temporary == true and record.created_by_interrupt == true
      and record.station == st.backer_name}
    for name, count in pairs(cargo) do
      if name ~= PRODUCTS[r[2]] then T.wrong[#T.wrong + 1] = {n, t.id, r[2], name, count} end
    end
  elseif r[1] == "fuel" then
    fuel_visit[t.id] = {train = t.id, arrive = n, samples = {}}
  end
end

local function watch_payload(t, payload, r)
  local seen = payload_seen[t.id] or {}
  for name in pairs(payload) do
    local count = t.get_item_count(name)
    if count ~= seen[name] then
      T.payload_log[#T.payload_log + 1] = {n, t.id, name, count, r and r[1] or "", r and r[2] or 0}
      seen[name] = count
    end
  end
  payload_seen[t.id] = seen
end

local function on_depart(t, r)
  local payload = seeded and seeded.loaded[tostring(t.id)]
  if payload then watch_payload(t, payload, r) end
  local cargo = contents(t)
  T.stations[#T.stations + 1] = {n, t.id, "d", r[1], r[2], cargo}
  local v = open_visit[t.id]
  if v then close_visit(t, "depart", cargo[PRODUCTS[refs.sources[v.src].product]] or 0) end
  if fault and fault.train == t.id and r[1] == "src" and r[2] == 2 and not fault.departure then fault.departure = n end
end

local function sample_fuel(t)
  local v = fuel_visit[t.id]
  if not v then return end
  local loco = t.front_stock
  local inv = loco.get_fuel_inventory().get_item_count("coal")
  local burning = loco.burner.currently_burning
  local incl = inv + ((burning and burning.name.name == "coal" and loco.burner.remaining_burning_fuel > 0) and 1 or 0)
  local last = v.samples[#v.samples]
  if not last or last[2] ~= incl or last[3] ~= inv then v.samples[#v.samples + 1] = {n, incl, inv} end
end

local function watch_loader(t, i)
  local v = open_visit[t.id]
  local healthy = flow[i] == "burst" and limit[i] > 0
  if v and (not healthy or v.src ~= i or v.epoch ~= epoch[i]) then close_visit(t, "supplier", nil) v = nil end
  if not healthy then return end
  local product = PRODUCTS[refs.sources[i].product]
  if not v then
    v = {train = t.id, src = i, epoch = epoch[i], arrival = n, capacity = (slots(t) or 0) * stack[product]}
    visits[#visits + 1] = v
    open_visit[t.id] = v
  end
  if not v.full and t.get_item_count(product) >= v.capacity then v.full = n end
end

local function watch_fault(t)
  local stop = refs.sources[2].stop.position
  for _, e in pairs(t.carriages) do
    local b = e.bounding_box
    if b.left_top.x < stop.x + 8 and b.right_bottom.x > stop.x - 20 and b.left_top.y < stop.y + 4 and b.right_bottom.y > stop.y - 6 then return end
  end
  fault.cleared = n
end

update_siding = function(t)
  local id = t.id
  local idle = t.speed == 0 and t.get_item_count() == 0 and stopped_on(t, spec.depot_boxes)
  local safe = t.speed == 0 and stopped_on(t, spec.safe_boxes)
  local s = siding[id] or {false, false}
  if idle ~= s[1] then T.siding[#T.siding + 1] = {n, id, "idle", idle} end
  if safe ~= s[2] then T.siding[#T.siding + 1] = {n, id, "safe", safe} end
  siding[id] = {idle, safe}
end

local function train_changed(t)
  local id, st = t.id, t.station
  local prev = last_station[id]
  if st ~= prev then
    local pr = prev and prev.valid and role[prev.unit_number]
    if pr then
      if pr[1] == "fuel" then
        sample_fuel(t)
        T.fuel_visits[#T.fuel_visits + 1] = fuel_visit[id]
        fuel_visit[id] = nil
      end
      on_depart(t, pr)
    end
    local r = st and role[st.unit_number]
    if r then on_arrive(t, st, r) end
    last_station[id] = st
    at_station[id] = r and t or nil
  end
  update_siding(t)
end

local function begin()
  local required = spec.require_dst_world
  T.inspect = dst.world_inspect(required)
  assert(remote.interfaces.dst_verifier_yard, "replay copy lacks the dst_verifier_yard actuator")
  audit()
  if spec.audit_only then return end
  dst.stop_rehearsal(required)
  yard("reset")
  for i = 1, #refs.sources do set_source(i, "off", 0) end
  for _, t in pairs(game.train_manager.get_trains{}) do train_changed(t) end
  mark("reset")
end

local function watch_stations()
  for id, t in pairs(at_station) do
    local r = t.valid and t.station and role[t.station.unit_number]
    if not r then
      if t.valid then train_changed(t) else at_station[id] = nil end
    else
      if r[1] == "fuel" then sample_fuel(t) end
      if r[1] == "src" then watch_loader(t, r[2])
      elseif open_visit[id] then close_visit(t, "supplier", nil) end
      local payload = seeded and seeded.loaded[tostring(id)]
      if payload then watch_payload(t, payload, r) end
    end
  end
  if fault and fault.departure and not fault.cleared then watch_fault(fault_train) end
end

local function watch_receivers()
  for i, r in ipairs(refs.requests) do
    local hand = r.inserter.held_stack
    local amount = hand.valid_for_read and hand.count or 0
    local gained = amount - (hands[i] or 0)
    if gained > 0 then
      local wagon = r.inserter.pickup_target
      local o = origin[i]
      local tid = wagon and wagon.valid and wagon.type == "cargo-wagon" and wagon.train.id or (o and o.train) or 0
      local param = (o and o.train == tid and o.param) and 1 or 0
      if hand.name == PRODUCTS[i] then
        delivered[i] = delivered[i] + gained
        T.receipts[#T.receipts + 1] = {n, i, gained, param, tid}
      else
        T.wrong[#T.wrong + 1] = {n, tid, i, hand.name, gained}
      end
    end
    hands[i] = amount
  end
end

local function coal_stock()
  local coal = refs.bunker.get_inventory(defines.inventory.chest).get_item_count("coal")
    + refs.requests[4].chest.get_inventory(defines.inventory.chest).get_item_count("coal")
  for _, e in ipairs(refs.coal_belts) do for line = 1, 2 do coal = coal + e.get_transport_line(line).get_item_count() end end
  for _, e in ipairs(refs.coal_chain) do if e.held_stack.valid_for_read then coal = coal + e.held_stack.count end end
  return coal
end

local function react()
  if blackstart and not blackstart.restored and delivered[4] - blackstart.base >= blackstart.carried then
    blackstart.restored = n
    T.restored = n
    set_source(blackstart.source, "burst", 6)
    set_source(6, "burst", 6)
    regulation = true
  end
  if n % 15 ~= 0 then return end
  for _, t in pairs(game.train_manager.get_trains{}) do
    local s = siding[t.id]
    if t.speed == 0 or (s and (s[1] or s[2])) then update_siding(t) end
  end
  if n % 30 ~= 0 then return end
  if regulation then
    local coal, i = coal_stock(), blackstart.source
    if coal >= 1500 and limit[i] > 0 then close_source(i)
    elseif coal < 900 and limit[i] == 0 then set_source(i, "burst", 6) end
  end
  for p, target in pairs(demands or {}) do
    if delivered[p] >= target then
      for i, s in ipairs(refs.sources) do
        if s.product == p and limit[i] > 0 then
          close_source(i)
          T.closures[#T.closures + 1] = {n, p, i}
        end
      end
    end
  end
end

script.on_init(function() init_tick = game.tick end)

script.on_event(defines.events.on_train_changed_state, function(event)
  if not refs or spec.audit_only then return end
  local t = event.train
  train_changed(t)
  if await_outage and t.station == refs.sources[2].stop then
    await_outage = false
    fault = {tick = n, train = t.id}
    T.fault = fault
    fault_train = t
    set_source(2, "trickle", 0)
    set_source(6, "burst", 6)
  end
end)

script.on_event(defines.events.on_tick, function()
  n = n + 1
  if n == 1 then begin() end
  if not spec.audit_only then
    watch_receivers()
    watch_stations()
    react()
    advance_plan()
  end
  if n == input.ticks then
    for _, v in pairs(open_visit) do v.open = true end
    for _, v in pairs(fuel_visit) do T.fuel_visits[#T.fuel_visits + 1] = v end
    local manual = 0
    for _, t in pairs(game.train_manager.get_trains{}) do if t.manual_mode then manual = manual + 1 end end
    T.schema, T.init_tick, T.ticks, T.manual_trains_end, T.plan_steps_done = "interrupt-trains-trace-v2", init_tick, n, manual, step_index
    dst.write_trace(input.world_id, T, input.source_sha256)
  end
end)
