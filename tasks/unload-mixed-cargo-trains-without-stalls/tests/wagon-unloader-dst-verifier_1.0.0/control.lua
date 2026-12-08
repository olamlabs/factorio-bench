local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world
local HOOKS = {"fixtures", "refill", "set_backup", "dispatch", "dispatch_notice", "rejection_intact", "terminal_intact", "audit_permissions"}
local WIRE = {[defines.wire_type.red] = "red", [defines.wire_type.green] = "green", [defines.wire_type.copper] = "copper"}
local state = {n = 0}
local cloning

script.on_event(defines.events.on_entity_cloned, function(event)
  if cloning then cloning[#cloning + 1] = {event.source.unit_number, event.destination} end
end)

local function key(e)
  return e.unit_number or (e.name .. "@" .. e.position.x .. "," .. e.position.y)
end

local function call(method, ...)
  return remote.call("wagon-world", method, ...)
end

local function filter_text(f)
  if not f then return "" end
  return table.concat({f.name or "", f.quality or "", f.comparator or ""}, ":")
end

local function hooks()
  local out = {dst_world = dst.has_world_hook("inspect")}
  local iface = remote.interfaces["wagon-world"] or {}
  for _, name in ipairs(HOOKS) do out[name] = iface[name] == true end
  return out
end

local function compatible(h)
  for _, name in ipairs(HOOKS) do if not h[name] then return false end end
  return true
end

local function wires(e, fixed, ports)
  local out = {}
  for _, connector in pairs(e.get_wire_connectors(false)) do
    for _, c in pairs(connector.real_connections) do
      local o = c.target.owner
      out[#out + 1] = {
        id = connector.wire_connector_id, wire = WIRE[connector.wire_type], target = c.target.wire_connector_id,
        peer = o.name, peer_type = o.type, x = o.position.x, y = o.position.y,
        fixed = fixed[key(o)] == true, port = ports[key(o)] or 0,
      }
    end
  end
  return out
end

local function fixture_row(e, ref, fixed)
  local row = {name = e.name, x = e.position.x, y = e.position.y, direction = e.direction, force = e.force.name}
  if e.type == "cargo-wagon" then
    row.orientation = e.orientation
    local inv = e.get_inventory(defines.inventory.cargo_wagon)
    local f = {}
    for slot = 1, #inv do f[slot] = filter_text(inv.get_filter(slot)) end
    row.settings = table.concat(f, ",")
  elseif e.type == "inserter" then
    row.settings = table.concat({tostring(e.use_filters), e.inserter_filter_mode or "", tostring(e.inserter_stack_size_override), filter_text(e.get_filter(1))}, "|")
  elseif e.type == "container" then
    local inv = e.get_inventory(defines.inventory.chest)
    row.settings = #inv .. "|" .. inv.get_bar()
  end
  if ref.terminal then row.intact = call("terminal_intact", e) end
  if ref.rejector then row.intact = call("rejection_intact", e) end
  local links = {}
  for _, w in ipairs(wires(e, fixed, {})) do
    if w.fixed then links[#links + 1] = table.concat({w.id, w.peer, w.x, w.y, w.target}, ":") end
  end
  table.sort(links)
  row.wires = table.concat(links, ",")
  if e.type == "inserter" or e.type == "electric-pole" or e.type == "electric-energy-interface" then
    row.grid = e.electric_network_id or 0
    row.powered = e.type == "electric-pole" or e.is_connected_to_electric_network()
  end
  return row
end

local function condition(c)
  if not c then return nil end
  return {comparator = c.comparator, first_signal = c.first_signal, second_signal = c.second_signal, constant = c.constant}
end

local function circuit(e)
  local b = e.get_control_behavior()
  if not b then return nil end
  if e.type == "transport-belt" then
    if not (b.circuit_enable_disable or b.read_contents or b.connect_to_logistic_network) then return nil end
    return {enable = b.circuit_enable_disable, condition = b.circuit_enable_disable and condition(b.circuit_condition) or nil,
      read = b.read_contents, read_mode = b.read_contents and b.read_contents_mode or nil,
      logistics = b.connect_to_logistic_network, logistic_condition = b.connect_to_logistic_network and condition(b.logistic_condition) or nil}
  end
  if e.type == "arithmetic-combinator" or e.type == "decider-combinator" then return b.parameters end
  return nil
end

local function build_row(e, fixed, ports)
  local row = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, force = e.force.name}
  if e.type == "entity-ghost" or e.type == "tile-ghost" then row.ghost = e.ghost_name end
  if spec.unbuilt_types[e.type] then return row end
  local box = e.bounding_box
  row.quality = e.quality.name
  row.direction = e.direction
  row.box = {box.left_top.x, box.left_top.y, box.right_bottom.x, box.right_bottom.y}
  if e.type == "underground-belt" then
    row.settings = e.belt_to_ground_type
    local n = e.neighbours
    if n then row.neighbour = {n.position.x, n.position.y} end
  elseif e.type == "splitter" then
    row.settings = table.concat({e.splitter_input_priority, e.splitter_output_priority, filter_text(e.splitter_filter)}, "|")
  elseif e.type == "inserter" then
    local s = {tostring(e.use_filters), e.inserter_filter_mode or "", tostring(e.inserter_stack_size_override)}
    for slot = 1, e.filter_slot_count do s[#s + 1] = filter_text(e.get_filter(slot)) end
    row.settings = table.concat(s, "|")
  end
  row.circuit = circuit(e)
  row.wires = wires(e, fixed, ports)
  return row
end

local function collect(probe)
  local surface = game.surfaces[1]
  local live, fixed, ports, rows, twins = {}, {}, {}, {}, {}
  local per_module = #probe.fixed / spec.copies
  for i, ref in ipairs(probe.fixed) do
    if i <= 2 * per_module then
      local found
      for _, e in pairs(surface.find_entities_filtered{name = ref.name, area = {{ref.x - 0.01, ref.y - 0.01}, {ref.x + 0.01, ref.y + 0.01}}}) do
        if e.position.x == ref.x and e.position.y == ref.y then found = e end
      end
      live[i] = found or false
      if found then fixed[key(found)] = true end
    end
  end
  for i, out in ipairs(probe.outputs) do
    if i <= 8 then
      local e = surface.find_entity("constant-combinator", out.terminal.position)
      if e then ports[key(e)] = (i - 1) % 4 + 1 end
    end
  end
  local twin_fixed = {}
  for _, ref in ipairs(probe.fixed) do twin_fixed[key(ref.entity)] = true end
  for i, ref in ipairs(probe.fixed) do
    if i <= 2 * per_module then
      twins[#twins + 1] = fixture_row(ref.entity, ref, twin_fixed)
      rows[#rows + 1] = live[i] and fixture_row(live[i], ref, fixed) or {name = ref.name, x = ref.x, y = ref.y, missing = true}
    end
  end
  local build, entities, links = {}, {}, {}
  for _, e in pairs(surface.find_entities()) do
    if not fixed[key(e)] and e.type ~= "character" then
      local row = build_row(e, fixed, ports)
      build[#build + 1] = row
      if not spec.unbuilt_types[e.type] then
        entities[#entities + 1] = e
        links[key(e)] = row.wires
      end
    end
  end
  return {fixtures = rows, twins = twins, build = build, entities = entities, links = links}
end

local function actors()
  local out = {}
  for _, p in pairs(game.players) do
    out[#out + 1] = {index = p.index, name = p.name, admin = p.admin, cheat_mode = p.cheat_mode, connected = p.connected,
      controller = p.controller_type, physical_controller = p.physical_controller_type,
      character = p.character ~= nil, ticks_to_respawn = p.ticks_to_respawn or 0,
      permission_group = p.permission_group and p.permission_group.name or "",
      force = p.force.name, surface = p.physical_surface.index}
  end
  return out
end

local function new_probe(copies)
  local surface = game.create_surface("dst-probe-" .. copies, {seed = 1, width = 128, height = 256, water = 0,
    cliff_settings = {cliff_elevation_interval = 0, cliff_elevation_0 = 0},
    autoplace_settings = {entity = {treat_missing_as_default = false, settings = {}}, decorative = {treat_missing_as_default = false, settings = {}}}})
  local f = call("fixtures", surface, copies)
  f.surface = surface
  return f
end

local function empty(e)
  e.clear_items_inside()
  if e.type == "inserter" then e.held_stack.clear() end
  if e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" then
    for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
  end
end

local function clone_build(f, c)
  local sources = {}
  for _, e in ipairs(c.entities) do sources[e.unit_number] = e end
  local groups = {}
  if f.copies == 2 then
    groups[1] = {entities = c.entities, offset = 0}
  else
    local module = {}
    for _, e in ipairs(c.entities) do if e.position.y < 21 then module[#module + 1] = e end end
    for i = 0, f.copies - 1 do groups[#groups + 1] = {entities = module, offset = 40 * i} end
  end
  local cloned, expected = 0, 0
  for _, g in ipairs(groups) do
    expected = expected + #g.entities
    cloning = {}
    game.surfaces[1].clone_entities{entities = g.entities, destination_offset = {0, g.offset}, destination_surface = f.surface, snap_to_grid = false}
    for _, pair in ipairs(cloning) do
      local e = pair[2]
      local src = sources[pair[1]]
      cloned = cloned + 1
      e.cancel_deconstruction(e.force)
      empty(e)
      for _, w in ipairs(c.links[key(src)] or {}) do
        if w.port > 0 then
          local module = math.floor((e.position.y + 19) / 40)
          local terminal = f.outputs[4 * module + w.port].terminal
          local ok = e.get_wire_connector(w.id, true).connect_to(terminal.get_wire_connector(w.target, true), true, defines.wire_origin.script)
          assert(ok, "could not reattach dispatch link")
        end
      end
    end
    cloning = nil
  end
  dst.clear_tile_proxies({f.surface})
  return {cloned = cloned, expected = expected}
end

local function quarantine(out)
  local held = out.rejector.held_stack
  return out.bin.get_inventory(defines.inventory.chest).get_item_count()
    + out.spill.get_transport_line(1).get_item_count() + out.spill.get_transport_line(2).get_item_count()
    + (held.valid_for_read and held.count or 0)
end

local function levels(f)
  local q, r = {}, {}
  for i, out in ipairs(f.outputs) do q[i] = quarantine(out) end
  for i, s in ipairs(f.sources) do r[i] = s.energy end
  return {e = state.e, quarantine = q, reserve = r}
end

local function as_set(list)
  local s = {}
  for _, i in ipairs(list or {}) do s[i] = true end
  return s
end

local function start_phase(k)
  local f, p = state.f, spec.schedule[k]
  state.k, state.phase_end = k, state.e + p.ticks
  state.blocked = as_set(p.blocked)
  if p.backup and not state.backup then
    call("set_backup", f.sources, true)
    state.backup = true
  end
  call("dispatch", f.outputs, state.blocked, state.blocked, p.backup == true)
  state.phases[k] = {name = p.name, start = levels(f)}
end

local function new_second(f)
  local s = {lanes = {}, drain = {}, reserve = {}}
  for k = 1, 2 * #f.outputs do s.lanes[k] = 0 end
  for k = 1, 2 * #f.wagons do s.drain[k] = 0 end
  return s
end

local function step()
  local f, sec = state.f, state.sec
  for i, w in ipairs(f.wagons) do
    local inv = w.get_inventory(defines.inventory.cargo_wagon)
    local iron, copper = inv.get_item_count("iron-ore"), inv.get_item_count("copper-ore")
    call("refill", w)
    sec.drain[2 * i - 1] = sec.drain[2 * i - 1] + inv.get_item_count("iron-ore") - iron
    sec.drain[2 * i] = sec.drain[2 * i] + inv.get_item_count("copper-ore") - copper
  end
  for i, out in ipairs(f.outputs) do
    for lane = 1, 2 do
      local line = out.entity.get_transport_line(lane)
      local count = line.get_item_count()
      local k = 2 * (i - 1) + lane
      if count > 0 then
        local wrong
        if state.blocked[i] then
          wrong = count - line.get_item_count{name = out.item, quality = "normal", comparator = "="}
        else
          local n = line.remove_item{name = out.item, quality = "normal", count = 100}
          sec.lanes[k] = sec.lanes[k] + n
          wrong = count - n
          if wrong > 0 then line.clear() end
        end
        if wrong > 0 then
          local c = state.wrong[k] or {state.e, 0}
          c[2] = math.max(c[2], wrong)
          state.wrong[k] = c
        end
      end
    end
  end
  for i, s in ipairs(f.sources) do
    sec.reserve[i] = math.min(sec.reserve[i] or s.energy, s.energy)
  end
end

local function begin()
  local h = hooks()
  state.hooks = h
  state.inspect = dst.world_inspect(false)
  if h.audit_permissions then state.permissions = call("audit_permissions") end
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = "Default"}
  state.players = actors()
  dst.stop_rehearsal(false)
  if not compatible(h) then return end
  local f = new_probe(spec.copies)
  local c = collect(f)
  if spec.kind == "audit" then
    state.audit = {fixtures = c.fixtures, twins = c.twins, build = c.build}
    return
  end
  f.copies = spec.copies
  state.clone = clone_build(f, c)
  state.f = f
  state.notice = call("dispatch_notice")
  state.e = 0
  state.phases, state.seconds, state.contamination, state.wrong = {}, {}, {}, {}
  state.sec = new_second(f)
  start_phase(1)
end

local function tick()
  local f = state.f
  state.e = state.e + 1
  step()
  if state.e % 60 == 0 then
    local s = state.sec
    state.seconds[#state.seconds + 1] = {s.lanes, s.drain, s.reserve}
    for k, w in pairs(state.wrong) do
      state.contamination[#state.contamination + 1] = {second = #state.seconds, lane = k, first_tick = w[1], max_wrong = w[2]}
    end
    state.wrong = {}
    state.sec = new_second(f)
  end
  local nxt = spec.schedule[state.k + 1]
  if nxt and state.e == state.phase_end - state.notice then
    call("dispatch", f.outputs, state.blocked, as_set(nxt.blocked), spec.schedule[state.k].backup == true)
  end
  if state.e == state.phase_end then
    state.phases[state.k].finish = levels(f)
    if nxt then start_phase(state.k + 1) end
  end
end

local function finish()
  dst.write_trace(input.world_id, {
    schema = "wagon-unloader-trace-v1",
    kind = spec.kind,
    init_tick = state.init_tick,
    hooks = state.hooks,
    inspect = state.inspect,
    permissions = state.permissions,
    actor = state.actor,
    players = state.players,
    audit = state.audit,
    clone = state.clone,
    notice = state.notice,
    phases = state.phases,
    seconds = state.seconds,
    contamination = state.contamination,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  state.n = state.n + 1
  if state.n == 1 then begin() elseif state.f then tick() end
  if state.n == input.ticks then finish() end
end)
