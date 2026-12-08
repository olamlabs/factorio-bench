local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local IFACE = "scarceparts"
local ITEMS = {"coal", "iron-ore", "copper-ore", "stone", "iron-plate", "copper-plate", "stone-brick"}
local STREAMS = {"coal", "iron-ore", "copper-ore", "stone"}
local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, splitter = true, loader = true, ["loader-1x1"] = true}
local HOLDERS = {"transport-belt", "underground-belt", "splitter", "loader", "loader-1x1", "container", "logistic-container",
  "infinity-container", "cargo-wagon", "locomotive", "boiler", "furnace"}
local SKIP = {["cargo-wagon"] = true, locomotive = true, boiler = true, furnace = true}
local state = {n = 0, samples = {}, segments = {}, deaths = {}, raids = {}, spawned = {}, carry = {}, cold = {}, aboard = {}}

local function surface() return game.surfaces[1] end

local function target(known, position)
  if known or not position then return known end
  return surface().find_entities_filtered{position = position, type = HOLDERS, limit = 1}[1]
end

local function downstream(roots)
  local from = {}
  for _, arm in pairs(surface().find_entities_filtered{type = "inserter"}) do
    local pickup = target(arm.pickup_target, arm.pickup_position)
    if pickup and pickup.unit_number then
      from[pickup.unit_number] = from[pickup.unit_number] or {}
      table.insert(from[pickup.unit_number], arm)
    end
  end
  local pending, seen = {}, {}
  local function add(e)
    if not e or not e.unit_number or seen[e.unit_number] or SKIP[e.type] then return end
    seen[e.unit_number] = true
    pending[#pending + 1] = e
  end
  local function expand(e) for _, arm in ipairs(from[e.unit_number] or {}) do add(arm) end end
  for _, root in ipairs(roots) do
    expand(root)
    if root.type == "inserter" or root.type == "mining-drill" then
      add(target(root.drop_target, root.drop_position))
    end
  end
  local head = 1
  while head <= #pending do
    local e = pending[head]
    head = head + 1
    expand(e)
    if e.type == "inserter" or e.type == "mining-drill" then
      add(target(e.drop_target, e.drop_position))
    elseif BELTS[e.type] then
      if e.type == "underground-belt" and e.belt_to_ground_type == "input" then add(e.neighbours) end
      for _, next in pairs(e.belt_neighbours.outputs) do add(next) end
    end
  end
  return pending
end

local function near_stops(position, radius)
  local r2 = radius * radius
  for _, stops in pairs(spec.receivers) do
    for _, stop in ipairs(stops) do
      if (position.x - stop[1]) ^ 2 + (position.y - stop[2]) ^ 2 < r2 then return true end
    end
  end
  return false
end

local function near_receiver(position)
  return near_stops(position, spec.destination_radius)
end

local function build_buffers()
  local drills = {}
  for _, drill in pairs(surface().find_entities_filtered{type = "mining-drill", force = "player"}) do
    if drill.mining_target and drill.mining_target.name == "coal" then drills[#drills + 1] = drill end
  end
  state.coal_buffers = downstream(drills)
  for _, drill in ipairs(drills) do table.insert(state.coal_buffers, drill) end
  local dest_roots, seen_dest = {}, {}
  local function add_dest(e)
    if not e or not e.unit_number or seen_dest[e.unit_number] then return end
    seen_dest[e.unit_number] = true
    state.destination_buffers[#state.destination_buffers + 1] = e
  end
  state.destination_buffers = {}
  for _, wagon in pairs(surface().find_entities_filtered{type = "cargo-wagon", force = "player"}) do
    dest_roots[#dest_roots + 1] = wagon
  end
  for _, arm in pairs(surface().find_entities_filtered{type = "inserter", force = "player"}) do
    if near_stops(arm.position, spec.receiver_radius or 24) then
      local pickup = arm.pickup_target
      if not pickup or pickup.type == "cargo-wagon" then
        dest_roots[#dest_roots + 1] = arm
        add_dest(arm)
      end
    end
  end
  for _, e in ipairs(downstream(dest_roots)) do
    if e.type ~= "mining-drill" and near_receiver(e.position) then add_dest(e) end
  end
end

local function stock(buffers)
  local out = {0, 0, 0, 0}
  for _, entity in ipairs(buffers) do
    if entity.valid then
      for i, name in ipairs(STREAMS) do
        local n = 0
        for index = 1, entity.get_max_inventory_index() do
          local inv = entity.get_inventory(index)
          if inv then n = n + inv.get_item_count(name) end
        end
        if entity.type == "inserter" then
          local held = entity.held_stack
          if held.valid_for_read and held.name == name then n = n + held.count end
        elseif BELTS[entity.type] then
          for line = 1, entity.get_max_transport_line_index() do n = n + entity.get_transport_line(line).get_item_count(name) end
        end
        out[i] = out[i] + n
      end
    end
  end
  return out
end

local function furnace_fuel()
  local total = 0
  for _, furnace in pairs(surface().find_entities_filtered{type = "furnace", force = "player"}) do
    local burner = furnace.burner
    if burner then
      total = total + burner.remaining_burning_fuel
      for _, item in pairs(burner.inventory.get_contents()) do total = total + item.count * prototypes.item[item.name].fuel_value end
    end
  end
  return total / prototypes.item.coal.fuel_value
end

local function cargo(train)
  local map = {}
  for _, item in pairs(train.get_contents()) do map[item.name] = (map[item.name] or 0) + item.count end
  local out = {}
  for i, name in ipairs(STREAMS) do out[i] = map[name] or 0 end
  return out
end

local function board(train)
  state.aboard[train.id] = {x = train.station.position.x, y = train.station.position.y, cargo = cargo(train)}
end

local function close_segment(id, after, kind)
  local seg = state.aboard[id]
  state.segments[#state.segments + 1] = {n = state.n, kind = kind, x = seg.x, y = seg.y, before = seg.cargo, after = after}
  seg.cargo = after
end

local function control(e)
  local b = e.get_control_behavior()
  if not b then return {} end
  if e.type == "constant-combinator" then
    local filters = {}
    for _, section in pairs(b.sections) do
      for _, f in pairs(section.filters) do filters[#filters + 1] = {f.value and f.value.name or "", f.min or 0} end
    end
    return {sections = b.sections_count, filters = filters}
  end
  local c = b.circuit_condition or {}
  local out = {signal = c.first_signal and c.first_signal.name or "", comparator = c.comparator or "", constant = c.constant or 0,
    second = c.second_signal and c.second_signal.name or ""}
  if e.type == "rail-signal" then out.close_signal = b.close_signal else out.enable_disable = b.circuit_enable_disable end
  return out
end

local function hardware()
  local fx = remote.call(IFACE, "fixtures")
  local roles = {valve = {"constant-combinator", fx.valve}, gate = {"constant-combinator", fx.gate_combinator},
    signal = {"rail-signal", fx.gate_signal}, pole_grid = {"medium-electric-pole", fx.pole_grid},
    pole_bank = {"medium-electric-pole", fx.pole_bank}, pole_surge = {"medium-electric-pole", fx.pole_surge}}
  for i, p in ipairs(fx.belts or {}) do roles["belt_" .. i] = {"transport-belt", p} end
  for i, p in ipairs(fx.radars or {}) do roles["radar_" .. i] = {"radar", p} end
  for i, p in ipairs(fx.surge_radars or {}) do roles["surge_radar_" .. i] = {"radar", p} end
  local out = {}
  for role, r in pairs(roles) do
    local e = r[2] and surface().find_entities_filtered{name = r[1], position = r[2], radius = 0.5}[1]
    if e then
      out[role] = {name = e.name, x = e.position.x, y = e.position.y, destructible = e.destructible, minable = e.minable,
        operable = e.operable, rotatable = e.rotatable, direction = e.direction, network = e.electric_network_id,
        wires = dst.wire_facts(e), control = control(e)}
    else
      out[role] = {missing = true, name = r[1]}
    end
  end
  local engines = {}
  for _, e in pairs(surface().find_entities_filtered{name = "steam-engine", area = spec.plant_area}) do engines[#engines + 1] = e.electric_network_id end
  return {roles = out, plant_networks = engines}
end

local function raid_command(c)
  local cmd = c and c.command
  if not (cmd and cmd.type == defines.command.attack_area and cmd.destination) then return false end
  for _, t in ipairs(spec.raid_targets) do
    if math.abs(cmd.destination.x - t[1]) < 1 and math.abs(cmd.destination.y - t[2]) < 1 then return true end
  end
  return false
end

local function in_rect(area, e)
  local p = e.position
  return p.x >= area[1][1] and p.x <= area[2][1] and p.y >= area[1][2] and p.y <= area[2][2]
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

local function sites()
  local out, remnants = {}, {}
  for site, area in pairs(spec.protected) do
    local rows = {}
    for _, e in pairs(surface().find_entities_filtered{area = area, force = "player", type = spec.critical_types}) do
      if in_rect(area, e) then rows[#rows + 1] = {e.name, e.position.x, e.position.y} end
    end
    for _, e in pairs(surface().find_entities_filtered{area = area, type = "corpse"}) do
      if in_rect(area, e) and e.name:sub(-9) == "-remnants" then
        local base = e.name:sub(1, -10)
        local proto = prototypes.entity[base]
        rows[#rows + 1] = {e.name, e.position.x, e.position.y}
        remnants[#remnants + 1] = {site, base, proto and proto.type or "", e.position.x, e.position.y}
      end
    end
    out[site] = rows
  end
  return out, remnants
end

local function losses()
  local out = {}
  for name, count in pairs(game.forces.player.get_kill_count_statistics(surface()).output_counts) do
    local proto = prototypes.entity[name]
    out[#out + 1] = {name, proto and proto.type or "", count}
  end
  return out
end

local function sample(k)
  local stats = game.forces.player.get_item_production_statistics(surface())
  local s = {k = k, i = {}, o = {}, fuel = furnace_fuel(), w = state.min_working}
  for j, name in ipairs(ITEMS) do
    s.i[j] = stats.get_input_count(name)
    s.o[j] = stats.get_output_count(name)
  end
  if state.coal_buffers then
    s.coal = stock(state.coal_buffers)[1]
    s.dest = stock(state.destination_buffers)
  end
  state.samples[#state.samples + 1] = s
  state.min_working = nil
end

local function write(extra)
  local payload = {schema = "rail-hub-trace-v1", init_tick = state.init_tick, ticks = state.n, perm = spec.perm.id}
  for k, v in pairs(extra) do payload[k] = v end
  dst.write_trace(input.world_id, payload, input.source_sha256)
  state.done = true
end

local function begin()
  local iface = remote.interfaces[IFACE]
  state.contract = iface ~= nil and iface.start_permutation == true and iface.shift_event == true and iface.fixtures == true
  if not state.contract then
    local names = {}
    for name in pairs(iface or {}) do names[#names + 1] = name end
    table.sort(names)
    write({contract = false, interface = names})
    return
  end
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.export_actions = export_actions()
  state.hardware_start = hardware()
  state.losses = losses()
  state.sites, state.remnants = sites()
  for _, u in pairs(surface().find_entities_filtered{force = "enemy", type = "unit"}) do
    local c = u.commandable
    if c and (raid_command(c) or raid_command(c.parent_group)) then state.carry[#state.carry + 1] = u end
  end
  state.boilers = surface().find_entities_filtered{name = "boiler", force = "player"}
  for _, train in pairs(game.train_manager.get_trains{surface = surface()}) do
    if train.state == defines.train_state.wait_station and train.station then board(train) end
  end
  script.on_event(remote.call(IFACE, "shift_event"), function(event)
    state.raids[#state.raids + 1] = {n = state.n, route = event.route, source = event.source, count = #event.spawned}
    for _, unit in ipairs(event.spawned) do state.spawned[#state.spawned + 1] = {unit, #state.raids} end
  end)
  remote.call(IFACE, "start_permutation", spec.perm)
end

local function boilers(n)
  local working = 0
  for _, b in ipairs(state.boilers) do
    if b.valid and b.status == defines.entity_status.working then working = working + 1 end
  end
  if state.min_working == nil or working < state.min_working then state.min_working = working end
  if working == 0 and not state.cold_from then state.cold_from = n end
  if working > 0 and state.cold_from then
    state.cold[#state.cold + 1] = {state.cold_from, n}
    state.cold_from = nil
  end
end

local function finish(n)
  if state.cold_from then state.cold[#state.cold + 1] = {state.cold_from, n + 1} end
  local alive, carry_alive = {}, 0
  for i = 1, #state.raids do alive[i] = 0 end
  for _, entry in ipairs(state.spawned) do
    if entry[1].valid then alive[entry[2]] = alive[entry[2]] + 1 end
  end
  for i, raid in ipairs(state.raids) do raid.alive = alive[i] end
  for _, u in ipairs(state.carry) do if u.valid then carry_alive = carry_alive + 1 end end
  write({contract = true, actor = state.actor, export_actions = state.export_actions, hardware_start = state.hardware_start, hardware_end = hardware(),
    losses = state.losses, remnants = state.remnants, sites = state.sites, carryover = {count = #state.carry, alive = carry_alive},
    raids = state.raids, deaths = state.deaths, cold = state.cold, segments = state.segments, samples = state.samples})
end

script.on_init(function() state.init_tick = game.tick end)

script.on_event(defines.events.on_train_changed_state, function(event)
  if state.n == 0 or state.done then return end
  local train = event.train
  if event.old_state == defines.train_state.wait_station and state.aboard[train.id] then
    close_segment(train.id, cargo(train), "leave")
    state.aboard[train.id] = nil
  end
  if train.state == defines.train_state.wait_station and train.station then board(train) end
end)

script.on_event(defines.events.on_entity_died, function(event)
  local e = event.entity
  if state.n == 0 or state.done or e.force.name ~= "player" then return end
  state.deaths[#state.deaths + 1] = {n = state.n, name = e.name, type = e.type, x = e.position.x, y = e.position.y}
end)

script.on_event(defines.events.on_tick, function()
  if state.done then return end
  local n = state.n + 1
  state.n = n
  if n == 1 then
    begin()
    if state.done then return end
  end
  boilers(n)
  local elapsed = n - 1
  if elapsed == spec.settle then build_buffers() end
  if elapsed % 60 == 0 then sample(math.floor(elapsed / 60)) end
  if elapsed > 0 and elapsed % 3600 == 0 then
    for id in pairs(state.aboard) do
      local train = game.train_manager.get_train_by_id(id)
      if train then close_segment(id, cargo(train), "cut") else state.aboard[id] = nil end
    end
  end
  if n == input.ticks then finish(n) end
end)
