local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local GOODS = {"piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel"}
local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, ["splitter"] = true, ["loader"] = true,
  ["loader-1x1"] = true, ["linked-belt"] = true, ["lane-splitter"] = true}
local ROLLING = {["locomotive"] = true, ["cargo-wagon"] = true, ["fluid-wagon"] = true, ["artillery-wagon"] = true}
local FLUID_TYPES = {"storage-tank", "pipe", "pipe-to-ground", "assembling-machine"}
local st = {n = 0}

local function find(name, p)
  return game.surfaces[1].find_entities_filtered{name = name, position = p, radius = 0.6}[1]
end

local function in_area(p, area)
  return p and p.x >= area[1][1] and p.x <= area[2][1] and p.y >= area[1][2] and p.y <= area[2][2]
end

local function lock_fact(e)
  return {minable = e.minable, destructible = e.destructible, rotatable = e.rotatable, operable = e.operable}
end

local function export_actions()
  local out = {}
  for _, name in ipairs(spec.export_actions or {}) do
    local action = assert(defines.input_action[name], "unknown input action " .. name)
    local allowed = {}
    for _, group in pairs(game.permissions.groups) do
      if group.allows_action(action) then allowed[#allowed + 1] = group.name end
    end
    out[name] = allowed
  end
  return out
end

local function signal_m(cycle)
  if not (cycle and cycle.valid) then return false end
  return cycle.get_signal({type = "virtual", name = "signal-M"}, defines.wire_connector_id.combinator_output_green)
end

local function signal_c(counter)
  if not (counter and counter.valid) then return false end
  return counter.get_signal({type = "virtual", name = "signal-C"}, defines.wire_connector_id.combinator_output_red)
end

local function delta_val(cur, prev)
  if cur == false and prev == false then return "M" end
  if cur == false or prev == false then return nil end
  return cur - prev
end

local function sink_fact(arm)
  if not (arm and arm.valid) then return {missing = true} end
  local b = arm.get_control_behavior()
  local c = b and b.circuit_condition or {}
  return {filter = arm.get_filter(1) and arm.get_filter(1).name or "", override = arm.inserter_stack_size_override,
    use_filters = arm.use_filters, enable = b and b.circuit_enable_disable or false,
    signal = c.first_signal and c.first_signal.name or "", comparator = c.comparator or "", constant = c.constant or 0,
    wires = dst.wire_facts(arm)}
end

local function combinator_fact(e)
  if not (e and e.valid) then return {missing = true} end
  local p = e.get_control_behavior().parameters
  return {first = p.first_signal and p.first_signal.name or "", operation = p.operation, second = p.second_constant,
    output = p.output_signal and p.output_signal.name or "", wires = dst.wire_facts(e)}
end

local function holdings(bay)
  local out = {g = {0, 0, 0, 0, 0}, wagon = {0, 0, 0, 0, 0}, loco = {0, 0, 0, 0, 0}, turret = {0, 0, 0, 0, 0},
    parked = {0, 0, 0, 0, 0}, player = {0, 0, 0, 0, 0}, l = 0, rl = 0}
  local barrel = bay.fluid and (bay.fluid .. "-barrel")
  local names = barrel and {GOODS[1], GOODS[2], GOODS[3], GOODS[4], GOODS[5], barrel} or GOODS
  local function add_kind(kind, parked, name, count)
    if count == 0 then return end
    local part = (kind == "locomotive" and out.loco) or (ROLLING[kind] and out.wagon)
      or (kind == "ammo-turret" and out.turret) or (kind == "player" and out.player) or nil
    for i, g in ipairs(GOODS) do
      if g == name then
        out.g[i] = out.g[i] + count
        if part then part[i] = part[i] + count end
        if parked then out.parked[i] = out.parked[i] + count end
      end
    end
    if name == barrel then
      out.l = out.l + 50 * count
      if ROLLING[kind] then out.rl = out.rl + 50 * count end
    end
  end
  local function add(e, name, count)
    local stop = ROLLING[e.type] and e.train.station
    local parked = stop and stop.valid and stop.backer_name == bay.stop
    add_kind(e.type, parked, name, count)
  end
  for _, e in ipairs(game.surfaces[1].find_entities_filtered{area = bay.island}) do
    if e.type == "item-entity" then
      add(e, e.stack.name, e.stack.count)
    elseif e.type == "character-corpse" then
      local inv = e.get_inventory(defines.inventory.character_corpse)
      if inv then
        for _, name in ipairs(names) do add_kind("player", false, name, inv.get_item_count(name)) end
      end
    elseif e.type ~= "character" and e.type ~= "infinity-container" then
      for _, name in ipairs(names) do
        local count = 0
        if BELTS[e.type] then
          for line = 1, e.get_max_transport_line_index() do count = count + e.get_transport_line(line).get_item_count(name) end
        elseif e.get_max_inventory_index() > 0 then
          count = e.get_item_count(name)
        end
        if e.type == "inserter" and e.held_stack.valid_for_read and e.held_stack.name == name then
          count = count + e.held_stack.count
        end
        add(e, name, count)
      end
      if bay.fluid and e.type == "storage-tank" then out.l = out.l + e.get_fluid_count(bay.fluid) end
    end
  end
  for _, p in pairs(game.players) do
    local ch = p.character
    local on_island = (ch and ch.valid and ch.surface.index == 1 and in_area(ch.position, bay.island))
      or (p.physical_surface.index == 1 and in_area(p.physical_position, bay.island))
    if on_island then
      local main = (ch and ch.valid and ch.get_inventory(defines.inventory.character_main)) or p.get_inventory(defines.inventory.character_main)
      local trash = (ch and ch.valid and ch.get_inventory(defines.inventory.character_trash)) or p.get_inventory(defines.inventory.character_trash)
      local cursor = p.cursor_stack
      for _, name in ipairs(names) do
        local count = (main and main.get_item_count(name) or 0) + (trash and trash.get_item_count(name) or 0)
        if cursor and cursor.valid_for_read and cursor.name == name then count = count + cursor.count end
        add_kind("player", false, name, count)
      end
    end
  end
  return out
end

local function update_crafts(k)
  local b, bay = st.bays[k], spec.bays[k]
  if not bay.fluid then return end
  local empty_r, fill_r = "empty-" .. bay.fluid .. "-barrel", bay.fluid .. "-barrel"
  for _, row in pairs(st.crafts[k]) do
    local e = row.entity
    if e and e.valid then
      local rec = e.get_recipe()
      local name = rec and rec.name or ""
      local done = e.products_finished
      if name ~= row.recipe then
        row.recipe, row.last = name, done
      else
        local delta = done - row.last
        row.last = done
        if delta > 0 then
          if name == empty_r then b.emptied = b.emptied + delta
          elseif name == fill_r then b.filled = b.filled + delta end
        end
      end
    end
  end
end

local function liquid_snapshot(bay, k)
  local b, fluid, seen = st.bays[k], 0, {}
  for _, e in ipairs(game.surfaces[1].find_entities_filtered{area = bay.island, type = FLUID_TYPES}) do
    for i = 1, #e.fluidbox do
      local sid = e.fluidbox.get_fluid_segment_id(i)
      if sid then
        if not seen[sid] then
          seen[sid] = true
          local seg = e.fluidbox.get_fluid_segment_contents(i)
          if seg and seg[bay.fluid] then fluid = fluid + seg[bay.fluid] end
        end
      else
        local f = e.fluidbox[i]
        if f and f.name == bay.fluid then fluid = fluid + f.amount end
      end
    end
  end
  return {emptied = b.emptied, filled = b.filled, fluid = fluid, pumped_open = b.pumped_open, pumped_closed = b.pumped_closed}
end

local function find_offshore_pumps()
  local segs = {}
  for k, b in ipairs(st.bays or {}) do
    if b.tank and b.tank.valid and #b.tank.fluidbox > 0 then
      local sid = b.tank.fluidbox.get_fluid_segment_id(1)
      if sid then segs[sid] = spec.bays[k].name end
    end
  end
  local found = {}
  for _, e in ipairs(game.surfaces[1].find_entities_filtered{type = "offshore-pump"}) do
    for _, c in ipairs(e.fluidbox.get_pipe_connections(1)) do
      local sid = c.target and c.target.get_fluid_segment_id(c.target_fluidbox_index)
      if sid and segs[sid] then
        found[#found + 1] = {x = e.position.x, y = e.position.y}
        break
      end
    end
  end
  return found
end

local function snapshot_liquid(reason)
  local row = {n = st.n, reason = reason, bays = {}}
  for k, bay in ipairs(spec.bays) do
    if bay.fluid then row.bays[k] = liquid_snapshot(bay, k) else row.bays[k] = false end
  end
  st.liquid[#st.liquid + 1] = row
end

local function rolling_stock()
  local count, health = 0, 0
  for _, e in ipairs(game.surfaces[1].find_entities_filtered{force = "player", type = {"locomotive", "cargo-wagon", "fluid-wagon", "artillery-wagon"}}) do
    count = count + 1
    health = health + e.health
  end
  return {count = count, health = health}
end

local function status_key(s)
  local parts = {}
  for i = 1, 3 do parts[#parts + 1] = s.closed[i] and "1" or "0" end
  for i = 1, 4 do parts[#parts + 1] = s.surge[i] and "1" or "0" end
  parts[#parts + 1] = (s.bank_a and "1" or "0") .. (s.bank_b and "1" or "0") .. (s.fuel and "1" or "0")
  return table.concat(parts)
end

local function begin()
  local iface = remote.interfaces.crossdock
  st.contract = {interface = iface ~= nil, start_shift = iface ~= nil and iface.start_shift == true,
    status = iface ~= nil and iface.status == true, held_out = iface ~= nil and iface.held_out == true}
  st.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  st.export_actions = export_actions()
  st.rolling_begin = rolling_stock()
  if not (st.contract.start_shift and st.contract.status and st.contract.held_out) then return end
  st.contract.held_out_names = remote.call("crossdock", "held_out")
  local known = false
  for _, name in pairs(st.contract.held_out_names) do known = known or name == spec.roster end
  st.contract.roster_known = known
  if not known then return end
  st.contract.length = remote.call("crossdock", "start_shift", spec.roster)
  st.live = true
  st.bays, st.fixtures, st.crafts = {}, {}, {}
  for k, bay in ipairs(spec.bays) do
    local sinks = {}
    for i, s in ipairs(bay.sinks) do sinks[i] = {arm = find("fast-inserter", {s[1], s[2]}), hand = 0, surge = s[3] == "surge"} end
    local counter, cycle = find("arithmetic-combinator", bay.counter), find("arithmetic-combinator", bay.cycle)
    local pump = bay.pump and find("pump", bay.pump) or nil
    local tank = bay.tank and find("storage-tank", bay.tank) or nil
    st.bays[k] = {sinks = sinks, counter = counter, cycle = cycle, pump = pump, tank = tank,
      prev_m = nil, prev_c = nil, run_dm = nil, run_dc = nil, clock_rle = {}, periods = {},
      emptied = 0, filled = 0, pumped_open = 0, pumped_closed = 0}
    local facts = {counter = combinator_fact(counter), cycle = combinator_fact(cycle), sinks = {}}
    for i, s in ipairs(sinks) do facts.sinks[i] = sink_fact(s.arm) end
    if bay.fluid then
      local u = find("assembling-machine-3", bay.unpacker)
      local recipe = u and u.get_recipe()
      facts.unpacker = u and {recipe = recipe and recipe.name or "", lock = lock_fact(u)} or {missing = true}
      facts.tank = tank and {direction = tank.direction, lock = lock_fact(tank)} or {missing = true}
      local pb = pump and pump.get_control_behavior()
      facts.pump = pump and {direction = pump.direction, lock = lock_fact(pump), wires = dst.wire_facts(pump),
        circuit_enable_disable = pb and pb.circuit_enable_disable or false,
        connect_to_logistic_network = pb and pb.connect_to_logistic_network or false} or {missing = true}
      local outf = find("infinity-pipe", bay.outfall)
      local flt = outf and outf.get_infinity_pipe_filter()
      facts.outfall = outf and {lock = lock_fact(outf),
        filter = flt and {name = flt.name, percentage = flt.percentage, mode = flt.mode} or false} or {missing = true}
      local pipes = {}
      for i, ppos in ipairs(bay.pipes) do
        local pe = find("pipe", ppos)
        pipes[i] = pe and {lock = lock_fact(pe)} or {missing = true}
      end
      facts.pipes = pipes
    end
    st.fixtures[k] = facts
    st.crafts[k] = {}
    if bay.fluid then
      for _, e in ipairs(game.surfaces[1].find_entities_filtered{area = bay.island, type = "assembling-machine"}) do
        local rec = e.get_recipe()
        st.crafts[k][e.unit_number] = {entity = e, recipe = rec and rec.name or "", last = e.products_finished}
      end
    end
  end
  st.offshore_pumps = find_offshore_pumps()
  st.edges = {}
  st.seconds = {}
  st.liquid = {}
  st.damage = {}
end

local function step()
  local n = st.n
  local s = remote.call("crossdock", "status")
  if n > 1 then
    for k, b in ipairs(st.bays) do
      if spec.bays[k].fluid then
        update_crafts(k)
        local p = b.pump
        -- Factorio freezes pumped_last_tick when a pump is inactive, so only sample while active & energized.
        local moved = (p and p.valid and p.active and p.energy > 0) and (p.pumped_last_tick or 0) or 0
        if moved > 0 then
          if s.closed[k] then b.pumped_closed = b.pumped_closed + moved else b.pumped_open = b.pumped_open + moved end
        end
      end
    end
  end
  local key = status_key(s)
  if key ~= st.key then
    st.key = key
    st.edges[#st.edges + 1] = {n = n, closed = {s.closed[1], s.closed[2], s.closed[3]},
      surge = {s.surge[1], s.surge[2], s.surge[3], s.surge[4]}, bank_a = s.bank_a, bank_b = s.bank_b, fuel = s.fuel,
      elapsed = s.elapsed}
    if n > 1 then snapshot_liquid("edge") end
  end
  local wrapped = false
  for _, b in ipairs(st.bays) do
    local m = signal_m(b.cycle)
    local c = signal_c(b.counter)
    if (b.prev_m ~= nil and b.prev_m ~= false and m ~= false and m < b.prev_m) or (n == 1 and m == 0) then
      b.periods[#b.periods + 1] = {n = n, m = m, sunk = {0, 0, 0, 0, 0}, surge_sunk = 0}
      wrapped = true
    end
    if n == 1 then
      b.clock_rle[1] = {1, m, c}
    else
      local dm, dc = delta_val(m, b.prev_m), delta_val(c, b.prev_c)
      if dm == nil or dc == nil or (b.run_dm ~= nil and (dm ~= b.run_dm or dc ~= b.run_dc)) then
        if b.clock_rle[#b.clock_rle][1] ~= n - 1 then
          b.clock_rle[#b.clock_rle + 1] = {n - 1, b.prev_m, b.prev_c}
        end
        b.clock_rle[#b.clock_rle + 1] = {n, m, c}
        b.run_dm, b.run_dc = nil, nil
      elseif b.run_dm == nil then
        b.run_dm, b.run_dc = dm, dc
      end
    end
    b.prev_m, b.prev_c = m, c
    local period = b.periods[#b.periods]
    for i, sink in ipairs(b.sinks) do
      local arm = sink.arm
      if arm and arm.valid then
        local hand = arm.held_stack
        local count = hand.valid_for_read and hand.count or 0
        if count < sink.hand and period then
          for g, name in ipairs(GOODS) do
            if name == sink.name then
              period.sunk[g] = period.sunk[g] + sink.hand - count
              if sink.surge then period.surge_sunk = period.surge_sunk + sink.hand - count end
            end
          end
        end
        if count > 0 then sink.name = hand.name end
        sink.hand = count
      end
    end
  end
  if wrapped then snapshot_liquid("period") end
  if n % 60 == 0 then
    local row = {n = n, bays = {}}
    for k, bay in ipairs(spec.bays) do row.bays[k] = holdings(bay) end
    st.seconds[#st.seconds + 1] = row
  end
end

local function finish()
  local payload = {schema = "crossdock-backpressure-trace-v2", roster = spec.roster, init_tick = st.init_tick,
    ticks = st.n, contract = st.contract, actor = st.actor, export_actions = st.export_actions, rolling_begin = st.rolling_begin}
  if st.live then
    snapshot_liquid("end")
    payload.rolling_end = rolling_stock()
    payload.fixtures = st.fixtures
    payload.offshore_pumps = st.offshore_pumps
    payload.edges = st.edges
    payload.seconds = st.seconds
    payload.liquid = st.liquid
    payload.damage = st.damage
    payload.bays = {}
    for k, b in ipairs(st.bays) do
      if #b.clock_rle > 0 and b.clock_rle[#b.clock_rle][1] ~= st.n then
        b.clock_rle[#b.clock_rle + 1] = {st.n, b.prev_m, b.prev_c}
      end
      payload.bays[k] = {name = spec.bays[k].name, clock_rle = b.clock_rle, periods = b.periods}
    end
  end
  dst.write_trace(input.world_id, payload, input.source_sha256)
end

script.on_init(function() st.init_tick = game.tick end)

script.on_event(defines.events.on_entity_damaged, function(e)
  if st.live and e.entity.valid and ROLLING[e.entity.type] then
    st.damage[#st.damage + 1] = {n = st.n, name = e.entity.name, damage = e.final_damage_amount,
      cause = e.cause and e.cause.valid and e.cause.name or (e.damage_type and e.damage_type.name) or ""}
  end
end)

script.on_event(defines.events.on_tick, function()
  st.n = st.n + 1
  if st.n == 1 then
    begin()
    if st.live then snapshot_liquid("begin") end
  end
  if st.live then step() end
  if st.n == input.ticks then finish() end
end)
