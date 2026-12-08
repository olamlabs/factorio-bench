local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local ROLLING = {["cargo-wagon"] = true, locomotive = true}

local function at(name, p)
  local e = game.surfaces[1].find_entity(name, {p[1], p[2]})
  local found = assert(e, "missing fixture " .. name .. " at " .. p[1] .. "," .. p[2])
  return found
end

local function inserter_facts(e)
  local filters = {}
  for i = 1, e.filter_slot_count do
    local f = e.get_filter(i)
    filters[i] = f and (f.name .. ":" .. (f.quality or "") .. ":" .. (f.comparator or "")) or ""
  end
  local cb = e.get_control_behavior()
  return {use_filters = e.use_filters, filter_mode = e.inserter_filter_mode, filters = filters,
    circuit_set_filters = cb ~= nil and cb.circuit_set_filters == true}
end

local function scan()
  local rows, characters = {}, {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if e.type == "character" then
        characters[#characters + 1] = {surface = surface.name, force = e.force.name, x = e.position.x, y = e.position.y}
      else
        local b = e.bounding_box
        local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, surface = surface.name,
          force = e.force.name, quality = e.quality.name, direction = e.direction, minable = e.minable,
          destructible = e.destructible, bbox = {b.left_top.x, b.left_top.y, b.right_bottom.x, b.right_bottom.y}}
        if not e.minable and not e.destructible then
          row.rotatable, row.operable = e.rotatable, e.operable
          row.wires = dst.wire_facts(e)
          if e.type == "underground-belt" then row.underground = e.belt_to_ground_type end
          if e.type == "inserter" then row.inserter = inserter_facts(e) end
          if ROLLING[e.type] then
            row.orientation = e.orientation
            row.train = {id = e.train.id, manual = e.train.manual_mode, carriages = #e.train.carriages}
          end
        end
        rows[#rows + 1] = row
      end
    end
  end
  return rows, characters
end

local function export_actions()
  local out = {}
  for _, name in ipairs(spec.export_actions) do
    local action = assert(defines.input_action[name], "unknown input action " .. name)
    local allowed = {}
    for _, group in pairs(game.permissions.groups) do
      if group.allows_action(action) then allowed[#allowed + 1] = group.name end
    end
    out[name] = allowed
  end
  return out
end

local function new_second()
  return {buffer_max = 0, chest_max = 0, energy_min = nil, coal_min = nil, blackout = 0,
    energy_out = 0, inserter_out = 0, radar_out = 0, low_power = 0, radars_active = 0}
end

local function new_wave(name)
  local lanes, closed = {}, {}
  for o = 1, #state.outlets do
    lanes[o] = {{}, {}}
    closed[o] = {}
  end
  return {name = name, ticks = 0, lanes = lanes, closed = closed, arrivals = {}, departures = {},
    empty_at = {-2, -2}, wrong = {}, seconds = {}}
end

local function cargo(wagon)
  return wagon.get_inventory(defines.inventory.cargo_wagon)
end

local function coal()
  local total = 0
  for _, c in ipairs(state.fuel) do total = total + c.get_item_count("coal") end
  for _, b in ipairs(state.boilers) do
    total = total + b.burner.inventory.get_item_count("coal") + b.burner.remaining_burning_fuel / 4000000
  end
  return total
end

local function observe(ev)
  if ev.elapsed == 0 then
    state.wave, state.sec, state.closed = new_wave(ev.wave), new_second(), {}
  end
  local wave = state.wave
  assert(wave and wave.name == ev.wave and wave.ticks == ev.elapsed, "shift event out of order at " .. ev.wave .. ":" .. ev.elapsed)
  local t = ev.elapsed
  wave.ticks = t + 1
  for _, i in ipairs(ev.arrivals) do
    local inv = cargo(state.wagons[i])
    wave.arrivals[#wave.arrivals + 1] = {wagon = i, elapsed = t, iron = inv.get_item_count("iron-ore"), copper = inv.get_item_count("copper-ore")}
    wave.empty_at[i] = -1
  end
  for i, w in ipairs(state.wagons) do
    if wave.empty_at[i] == -1 and cargo(w).get_item_count() == 0 then wave.empty_at[i] = t end
  end
  for _, i in ipairs(ev.departures) do
    wave.departures[#wave.departures + 1] = {wagon = i, elapsed = t, residual = cargo(state.wagons[i]).get_item_count()}
  end
  for o, out in ipairs(state.outlets) do
    local closed = ev.closed[o] == true
    if closed ~= (state.closed[o] or false) then wave.closed[o][#wave.closed[o] + 1] = t end
    state.closed[o] = closed
    for lane = 1, 2 do
      local line = out.entity.get_transport_line(lane)
      local correct = line.get_item_count{name = out.ore, quality = "normal"}
      local wrong = line.get_item_count() - correct
      wave.lanes[o][lane][t + 1] = correct
      if wrong ~= 0 then wave.wrong[#wave.wrong + 1] = {t, o, lane, wrong} end
    end
  end
  local sec = state.sec
  local buffer = 0
  for _, chest in ipairs(state.buffers) do
    local n = chest.get_item_count()
    buffer = buffer + n
    if n > sec.chest_max then sec.chest_max = n end
  end
  if buffer > sec.buffer_max then sec.buffer_max = buffer end
  local energy = 0
  for _, a in ipairs(state.accumulators) do energy = energy + a.energy end
  if sec.energy_min == nil or energy < sec.energy_min then sec.energy_min = energy end
  local inserter_out, low = false, false
  for _, e in ipairs(state.inserters) do
    local st = e.status
    if st == defines.entity_status.no_power then inserter_out = true end
    if st == defines.entity_status.low_power then low = true end
  end
  local radar_out, active = false, 0
  for _, r in ipairs(state.radars) do
    if r.active then
      active = active + 1
      if r.status == defines.entity_status.no_power then radar_out = true end
    end
  end
  if energy <= 0 then sec.energy_out = sec.energy_out + 1 end
  if inserter_out then sec.inserter_out = sec.inserter_out + 1 end
  if radar_out then sec.radar_out = sec.radar_out + 1 end
  if low then sec.low_power = sec.low_power + 1 end
  if energy <= 0 or inserter_out or radar_out then sec.blackout = sec.blackout + 1 end
  if active > sec.radars_active then sec.radars_active = active end
  local fuel = coal()
  if sec.coal_min == nil or fuel < sec.coal_min then sec.coal_min = fuel end
  if (t + 1) % 60 == 0 or ev.wave_end then
    wave.seconds[#wave.seconds + 1] = sec
    state.sec = new_second()
  end
  if ev.wave_end then
    state.waves[#state.waves + 1] = wave
    state.wave = nil
  end
  if ev.shift_end then
    dst.write_trace(input.world_id, {
      schema = "dual-siding-transload-trace-v1",
      init_tick = state.init_tick,
      start_tick = state.start_tick,
      end_n = state.n,
      actor = state.actor,
      export_actions = state.export_actions,
      entities = state.entities,
      characters = state.characters,
      outlets = state.outlet_facts,
      inserters = #state.inserters,
      waves = state.waves,
    }, input.source_sha256)
    state.done = true
  end
end

local function begin()
  local iface = remote.interfaces[spec.interface]
  assert(iface and iface.start_shift and iface.shift_event, "missing remote interface " .. spec.interface)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.export_actions = export_actions()
  state.entities, state.characters = scan()
  local s = game.surfaces[1]
  state.wagons, state.outlets, state.outlet_facts, state.buffers, state.fuel, state.boilers = {}, {}, {}, {}, {}, {}
  for i, p in ipairs(spec.wagons) do state.wagons[i] = at("cargo-wagon", p) end
  for i, o in ipairs(spec.outlets) do
    state.outlets[i] = {entity = at("express-transport-belt", o.position), ore = o.ore}
    state.outlet_facts[i] = {x = o.position[1], y = o.position[2], ore = o.ore}
  end
  for i, p in ipairs(spec.buffers) do state.buffers[i] = at("steel-chest", p) end
  for i, p in ipairs(spec.fuel) do state.fuel[i] = at("steel-chest", p) end
  for i, p in ipairs(spec.boilers) do state.boilers[i] = at("boiler", p) end
  state.accumulators = s.find_entities_filtered{name = "accumulator"}
  state.radars = s.find_entities_filtered{name = "radar"}
  state.inserters = s.find_entities_filtered{name = "bulk-inserter"}
  state.waves = {}
  script.on_event(remote.call(spec.interface, "shift_event"), observe)
  remote.call(spec.interface, "start_shift")
  state.start_tick = game.tick
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  if n == input.ticks and not state.done then
    dst.write_incomplete_trace(input.world_id, "shift did not end within " .. n .. " ticks", {waves = state.waves}, input.source_sha256)
  end
end)
