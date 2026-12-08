local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local SKIP = {['character'] = true, ['character-corpse'] = true, ['item-entity'] = true, ['entity-ghost'] = true,
  ['tile-ghost'] = true, ['deconstructible-tile-proxy'] = true}
local NETWORK_TYPES = {['electric-pole'] = true, ['electric-energy-interface'] = true, ['radar'] = true}
local state = {n = 0}

local function find(role)
  local r = world.roles[role]
  local e = game.surfaces[1].find_entity(r[1], {r[2], r[3]})
  local found = assert(e, 'missing fixture ' .. role)
  return found
end

local function signal(s)
  return s and ((s.type or 'item') .. ':' .. s.name) or ''
end

local function enabled_condition(e)
  local b = e.get_control_behavior()
  if not (b and b.circuit_enable_disable) then return nil end
  local c = b.circuit_condition
  return table.concat({signal(c.first_signal), c.comparator or '', signal(c.second_signal), tostring(c.constant)}, '|')
end

local function config(e)
  if e.type == 'power-switch' then
    local circuit = enabled_condition(e)
    return {circuit = circuit or 'off', state = circuit == nil and e.power_switch_state or nil}
  end
  if e.type == 'inserter' then
    local filters = {}
    for i = 1, e.filter_slot_count do filters[i] = signal(e.get_filter(i)) end
    return {circuit = enabled_condition(e) or 'off', filters = table.concat(filters, ','),
      use_filters = e.filter_slot_count > 0 and tostring(e.use_filters) or nil,
      filter_mode = e.filter_slot_count > 0 and e.inserter_filter_mode or nil,
      stack_override = e.inserter_stack_size_override}
  end
  if e.type == 'accumulator' then
    local b = e.get_control_behavior()
    return {output = b and signal(b.output_signal) or 'virtual:signal-A'}
  end
  if e.type == 'container' then return {bar = e.get_inventory(defines.inventory.chest).get_bar()} end
  if e.type == 'electric-energy-interface' then
    return {power_production = e.power_production, power_usage = e.power_usage, buffer = e.electric_buffer_size}
  end
  return {}
end

local function kit_holdings(s)
  local held, seen = {}, {}
  for name in pairs(world.kit) do held[name] = 0 end
  local function stack(st)
    if st and st.valid_for_read and held[st.name] then held[st.name] = held[st.name] + st.count end
  end
  local function inventory(inv)
    if not inv then return end
    for _, other in ipairs(seen) do if other == inv then return end end
    seen[#seen + 1] = inv
    for name in pairs(held) do held[name] = held[name] + inv.get_item_count(name) end
  end
  local cursors = {}
  local function cursor(c)
    if not c then return end
    for _, other in ipairs(cursors) do if other == c then return end end
    cursors[#cursors + 1] = c
    stack(c)
  end
  for _, p in pairs(game.players) do
    inventory(p.get_main_inventory())
    inventory(p.get_inventory(defines.inventory.character_trash))
    cursor(p.cursor_stack)
  end
  for _, c in pairs(s.find_entities_filtered{type = 'character'}) do
    inventory(c.get_main_inventory())
    inventory(c.get_inventory(defines.inventory.character_trash))
    cursor(c.cursor_stack)
  end
  for _, c in pairs(s.find_entities_filtered{type = 'character-corpse'}) do inventory(c.get_inventory(defines.inventory.character_corpse)) end
  for _, c in pairs(s.find_entities_filtered{type = 'container'}) do inventory(c.get_inventory(defines.inventory.chest)) end
  for _, i in pairs(s.find_entities_filtered{type = 'inserter'}) do stack(i.held_stack) end
  for _, g in pairs(s.find_entities_filtered{type = 'item-entity'}) do stack(g.stack) end
  return held
end

local function inspect()
  local s = game.surfaces[1]
  local entities = {}
  for _, e in pairs(s.find_entities()) do
    if not SKIP[e.type] then
      entities[#entities + 1] = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, force = e.force.name,
        direction = e.direction, wires = dst.wire_facts(e), config = config(e),
        network = NETWORK_TYPES[e.type] and e.electric_network_id or nil}
    end
  end
  local r = world.roles.critical
  local critical = s.find_entity(r[1], {r[2], r[3]})
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    world_inspect = dst.world_inspect(false),
    actor = dst.actor_audit{expected_seats = 1, denied_actions = world.denied_actions},
    entities = entities, held = kit_holdings(s),
    ghosts = s.count_entities_filtered{type = {'entity-ghost', 'tile-ghost'}},
    critical_active = critical ~= nil and critical.active,
  }
end

local function fuel()
  local hand = state.inserter.held_stack
  return {
    chest = state.chest.get_item_count('coal'),
    hand = (hand.valid_for_read and hand.name == 'coal') and hand.count or 0,
    boiler = state.boiler.burner.inventory.get_item_count('coal'),
    inserter = state.inserter.burner.inventory.get_item_count('coal'),
    burning = state.boiler.burner.remaining_burning_fuel + state.inserter.burner.remaining_burning_fuel,
  }
end

local function charge()
  local sum = 0
  for _, a in ipairs(state.accumulators) do sum = sum + a.energy end
  return sum
end

local function hold_charge()
  for _, a in ipairs(state.accumulators) do a.energy = a.electric_buffer_size * world.start_charge end
end

local function begin()
  state.rehearsal_stopped = dst.stop_rehearsal(false)
  local s = game.surfaces[1]
  dst.clear_tile_proxies({s})
  state.surface = s
  state.accumulators, state.noncritical, state.engines = {}, {}, {}
  for i = 1, 5 do state.accumulators[i] = find('accumulator_' .. i) end
  for i = 1, 3 do state.noncritical[i] = find('noncritical_' .. i) end
  for i = 1, 2 do state.engines[i] = find('engine_' .. i) end
  state.critical, state.steam, state.load = find('critical'), find('steam_switch'), find('load_switch')
  state.boiler, state.chest, state.inserter, state.tank = find('boiler'), find('coal_chest'), find('burner_inserter'), find('water_tank')
  state.usage = prototypes.entity['radar'].energy_usage
  s.freeze_daytime = true
  s.daytime = 0
  for i, r in ipairs(state.noncritical) do
    r.active = i == 1
    r.energy = r.electric_buffer_size
  end
  state.critical.energy = state.critical.electric_buffer_size
end

local function apply_phase(tick)
  local plan = world.phases
  while state.next_phase <= #plan and tick >= plan[state.next_phase][1] do
    local p = plan[state.next_phase]
    state.surface.daytime = p[2]
    for i, r in ipairs(state.noncritical) do r.active = i <= p[3] end
    state.phases[#state.phases + 1] = {tick, p[2], p[3]}
    state.next_phase = state.next_phase + 1
  end
end

local function reset()
  for _, e in pairs(state.surface.find_entities_filtered{type = {'boiler', 'generator', 'pipe', 'storage-tank'}}) do
    e.clear_fluid_inside()
  end
  state.tank.fluidbox[1] = {name = 'water', amount = world.water, temperature = 15}
  state.chest.get_inventory(defines.inventory.chest).clear()
  state.coal_inserted = state.chest.insert{name = 'coal', count = world.start_coal.chest}
  state.inserter.held_stack.clear()
  for _, e in ipairs({state.boiler, state.inserter}) do
    e.burner.inventory.clear()
    e.burner.currently_burning = nil
    e.burner.remaining_burning_fuel = 0
    e.burner.heat = 0
  end
  state.inserter.burner.inventory.insert{name = 'coal', count = world.start_coal.inserter}
  hold_charge()
  for _, r in ipairs(state.noncritical) do r.energy = r.electric_buffer_size end
  state.critical.energy = state.critical.electric_buffer_size
  state.initial_fuel = fuel()
  state.steam_initial, state.load_initial = state.steam.power_switch_state, state.load.power_switch_state
  state.steam_edges, state.load_edges, state.served_edges, state.phases, state.seconds = {}, {}, {}, {}, {}
  state.last = {steam = state.steam_initial, load = state.load_initial}
  state.next_phase = 1
  apply_phase(0)
end

local function new_second()
  return {gen = 0, crit_short = 0, nc_delivered = 0, nc_demand = 0}
end

local function measure(e)
  local c = charge()
  local steam, load = state.steam.power_switch_state, state.load.power_switch_state
  if steam ~= state.last.steam then state.steam_edges[#state.steam_edges + 1] = {e, steam, c} end
  if load ~= state.last.load then state.load_edges[#state.load_edges + 1] = {e, load, c} end
  state.last.steam, state.last.load = steam, load
  local sec = state.sec or new_second()
  state.sec = sec
  for _, engine in ipairs(state.engines) do sec.gen = sec.gen + engine.energy_generated_last_tick end
  local crit = state.critical.energy
  if sec.crit_min == nil or crit < sec.crit_min then sec.crit_min = crit end
  if crit < state.usage then sec.crit_short = sec.crit_short + 1 end
  local served = load
  for _, r in ipairs(state.noncritical) do
    if r.active then
      sec.nc_delivered = sec.nc_delivered + math.min(r.energy, state.usage)
      sec.nc_demand = sec.nc_demand + state.usage
      if r.energy < state.usage then served = false end
    end
  end
  if state.last.served ~= served then state.served_edges[#state.served_edges + 1] = {e, served} end
  state.last.served = served
  if sec.charge_min == nil or c < sec.charge_min then sec.charge_min = c end
  if sec.charge_max == nil or c > sec.charge_max then sec.charge_max = c end
  if (e + 1) % 60 == 0 or e == world.duration - 1 then
    sec.t = e
    sec.charge_end = c
    sec.fuel = fuel()
    state.seconds[#state.seconds + 1] = sec
    state.sec = nil
  end
  apply_phase(e + 1)
end

local function payload(final)
  local capacity = 0
  for _, a in ipairs(state.accumulators or {}) do capacity = capacity + a.electric_buffer_size end
  return {
    kind = 'profile', profile = world.profile, duration = world.duration, settle_ticks = world.settle_ticks,
    loaded_tick = storage.loaded_tick, rehearsal_stopped = state.rehearsal_stopped, radar_usage = state.usage,
    critical_buffer = state.critical and state.critical.electric_buffer_size,
    accumulator_capacity = capacity, coal_fuel_value = prototypes.item['coal'].fuel_value,
    coal_inserted = state.coal_inserted, initial_fuel = state.initial_fuel, final_fuel = final and fuel() or nil,
    final_charge = final and charge() or nil,
    steam_initial = state.steam_initial, steam_edges = state.steam_edges,
    load_initial = state.load_initial, load_edges = state.load_edges,
    served_edges = state.served_edges, phases = state.phases, seconds = state.seconds,
  }
end

local function tick()
  if state.written then return end
  if world.kind == 'inspect' then
    dst.write_trace(world.id, inspect(), input.source_sha256)
    state.written = true
    return
  end
  state.n = state.n + 1
  if state.n == 1 then begin() end
  local e = state.n - world.settle_ticks - 1
  if e < 0 then
    hold_charge()
    if e == -1 then reset() end
  else
    measure(e)
    if e == world.duration - 1 then
      dst.write_trace(world.id, payload(true), input.source_sha256)
      state.written = true
      return
    end
  end
  if state.n >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted at shift tick ' .. e, payload(false), input.source_sha256)
    state.written = true
  end
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)
script.on_event(defines.events.on_tick, tick)
