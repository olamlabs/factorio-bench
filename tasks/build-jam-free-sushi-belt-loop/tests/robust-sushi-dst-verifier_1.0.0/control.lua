local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, splitter = true}

local function sushi(method, ...)
  return remote.call("sushi", method, ...)
end

local function has_sushi(method)
  return remote.interfaces.sushi ~= nil and remote.interfaces.sushi[method] ~= nil
end

local function set_of(list)
  local out = {}
  for _, i in ipairs(list or {}) do out[i] = true end
  return out
end

local function apply(stage)
  if has_sushi("set_mode") then
    sushi("set_mode", stage)
    return "set_mode"
  end
  assert(has_sushi("mode"), "sushi interface exposes neither set_mode nor mode")
  sushi("mode", {missing = set_of(stage.missing), stopped = set_of(stage.stopped), periods = stage.periods, duties = stage.duties})
  return "mode"
end

local function unit(e)
  if e and e.valid then return e.unit_number end
  return nil
end

local function at(q, position)
  for _, e in pairs(game.surfaces[1].find_entities_filtered{position = position}) do
    if q.kit[e.name] or q.boundary[e.unit_number] then return e end
  end
  return nil
end

local function actor(q)
  local audit = dst.actor_audit{expected_seats = 1, denied_actions = spec.denied_actions, permission_group = spec.permission_group}
  local p = game.players[1]
  local char = p and p.character
  if char and char.valid then
    audit.character = {unit = char.unit_number, surface = char.surface.name, force = char.force.name}
  end
  audit.connected = p and p.connected
  audit.controller_type = p and p.controller_type
  audit.ticks_to_respawn = p and p.ticks_to_respawn
  audit.force = p and p.force.name
  audit.admin = p and p.admin
  audit.cheat_mode = p and p.cheat_mode
  return audit
end

local function fixtures(q)
  local out = {}
  for i, r in ipairs(q.fixed) do
    local e = r.entity
    local row = {name = r.name, x = r.x, y = r.y, direction = r.direction, valid = e.valid}
    if e.valid then
      row.actual = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, direction = e.direction, force = e.force.name}
      row.wires = dst.wire_facts(e)
    end
    out[i] = row
  end
  return out
end

local function consumers(q)
  local out = {}
  for i, e in ipairs(q.consumers) do
    local row = {item = q.items[i], valid = e.valid and q.sinks[i].valid}
    if row.valid then
      local f = e.get_filter(1)
      local extra = 0
      for slot = 2, e.filter_slot_count do
        if e.get_filter(slot) then extra = extra + 1 end
      end
      row.filter = f and f.name
      row.quality = f and f.quality
      row.comparator = f and f.comparator
      row.use_filters = e.use_filters
      row.mode = e.inserter_filter_mode
      row.stack = e.inserter_stack_size_override
      row.extra_filters = extra
      row.pickup = {math.floor(e.pickup_position.x), math.floor(e.pickup_position.y)}
      row.drop = {math.floor(e.drop_position.x), math.floor(e.drop_position.y)}
      row.bar = q.sinks[i].get_inventory(defines.inventory.chest).get_bar()
    end
    out[i] = row
  end
  return out
end

local function layout(q)
  local entities, edges, inserters, surfaces = {}, {}, {}, {}
  for _, s in pairs(game.surfaces) do
    surfaces[#surfaces + 1] = s.name
    for _, e in pairs(s.find_entities()) do
      local b = e.bounding_box
      local row = {unit = e.unit_number, name = e.name, type = e.type, force = e.force.name, surface = s.name,
        box = {b.left_top.x, b.left_top.y, b.right_bottom.x, b.right_bottom.y}}
      if e.unit_number then
        row.built = q.built[e.unit_number] == true
        row.fixed = q.boundary[e.unit_number] == true
      end
      if e.type == "character-corpse" then row.corpse_player = e.character_corpse_player_index end
      if e.name == "deconstructible-tile-proxy" then row.tile = s.get_tile(e.position).name end
      entities[#entities + 1] = row
      if s.index == 1 and BELTS[e.type] then
        for _, out in pairs(e.belt_neighbours.outputs) do edges[#edges + 1] = {e.unit_number, out.unit_number} end
        if e.type == "underground-belt" and e.belt_to_ground_type == "input" and e.neighbours then
          edges[#edges + 1] = {e.unit_number, e.neighbours.unit_number}
        end
      elseif s.index == 1 and e.type == "inserter" then
        local pickup, drop = at(q, e.pickup_position), at(q, e.drop_position)
        inserters[#inserters + 1] = {unit = e.unit_number, pickup = unit(pickup), drop = unit(drop), drop_type = drop and drop.type}
      end
    end
  end
  return entities, edges, inserters, surfaces
end

local function inspect()
  local q = sushi("info")
  local entities, edges, inserters, surfaces = layout(q)
  local ids = function(list)
    local out = {}
    for i, e in ipairs(list) do out[i] = unit(e) end
    return out
  end
  dst.write_trace(input.world_id, {
    schema = "robust-sushi-inspect-v1",
    init_tick = state.init_tick,
    interface = has_sushi("set_mode") and "set_mode" or (has_sushi("mode") and "mode" or "none"),
    items = q.items,
    kit = q.kit,
    actor = actor(q),
    fixtures = fixtures(q),
    consumers = consumers(q),
    power = {production = q.power.power_production, buffer = q.power.electric_buffer_size},
    sources = ids(q.sources),
    sinks = ids(q.sinks),
    consumer_units = ids(q.consumers),
    checkpoint = unit(q.checkpoint),
    entities = entities,
    edges = edges,
    inserters = inserters,
    surfaces = surfaces,
  }, input.source_sha256)
end

local function commodity(q)
  local out = {}
  for i, item in ipairs(q.items) do out[item] = i end
  return out
end

local function reset(q)
  local items = commodity(q)
  for _, e in pairs(game.surfaces[1].find_entities()) do
    if BELTS[e.type] then
      for line = 1, e.get_max_transport_line_index() do
        local transport = e.get_transport_line(line)
        for _, content in pairs(transport.get_contents()) do
          transport.remove_item{name = content.name, count = content.count, quality = content.quality}
        end
      end
    elseif e.type == "inserter" then
      e.held_stack.clear()
    elseif e.type == "item-entity" and e.stack.valid_for_read and items[e.stack.name] then
      e.destroy()
    elseif e.type == "character-corpse" then
      local inv = e.get_inventory(defines.inventory.character_corpse)
      for _, item in ipairs(q.items) do inv.remove{name = item, count = inv.get_item_count(item)} end
    end
  end
  for _, p in pairs(game.players) do
    for _, item in ipairs(q.items) do p.remove_item{name = item, count = 1000000} end
    if p.cursor_stack and p.cursor_stack.valid_for_read and items[p.cursor_stack.name] then p.cursor_stack.clear() end
  end
  for _, sink in ipairs(q.sinks) do sink.get_inventory(defines.inventory.chest).clear() end
end

local function physical(q)
  local items, total, counted = commodity(q), {}, {}
  for i = 1, #q.items do total[i] = 0 end
  for _, e in pairs(game.surfaces[1].find_entities()) do
    if BELTS[e.type] then
      for line = 1, e.get_max_transport_line_index() do
        for _, entry in pairs(e.get_transport_line(line).get_detailed_contents()) do
          local i = items[entry.stack.name]
          if i and not counted[entry.unique_id] then
            total[i] = total[i] + entry.stack.count
            counted[entry.unique_id] = true
          end
        end
      end
    elseif e.type == "inserter" and e.held_stack.valid_for_read and items[e.held_stack.name] then
      local i = items[e.held_stack.name]
      total[i] = total[i] + e.held_stack.count
    elseif e.type == "item-entity" and e.stack.valid_for_read and items[e.stack.name] then
      local i = items[e.stack.name]
      total[i] = total[i] + e.stack.count
    end
  end
  for i, sink in ipairs(q.sinks) do total[i] = total[i] + sink.get_inventory(defines.inventory.chest).get_item_count(q.items[i]) end
  return total
end

local function deltas(q)
  local inj, del = {}, {}
  for i = 1, #q.items do
    inj[i] = q.injected[i] - state.base.injected[i]
    del[i] = q.delivered[i] - state.base.delivered[i]
  end
  return inj, del
end

local function new_second()
  return {tot = dst.new_rollup(), tmax = {}}
end

local function start()
  local q = sushi("info")
  state.items, state.index = q.items, commodity(q)
  state.sources, state.checkpoint = q.sources, q.checkpoint
  state.base = {injected = q.injected, delivered = q.delivered}
  state.start_tick = game.tick
  state.k, state.stage, state.t = 0, 1, 0
  state.seen, state.crossed = {}, {}
  for i = 1, #q.items do state.crossed[i] = 0 end
  state.seconds, state.audits, state.sec = {}, {}, new_second()
end

local function cross()
  local counted = {}
  for line = 1, 2 do
    for _, entry in pairs(state.checkpoint.get_transport_line(line).get_detailed_contents()) do
      local i = state.index[entry.stack.name]
      if i and not counted[entry.unique_id] and not state.seen[entry.unique_id] then
        state.crossed[i] = state.crossed[i] + entry.stack.count
      end
      counted[entry.unique_id] = true
    end
  end
  state.seen = counted
end

local function step()
  local stage = spec.stages[state.stage]
  if state.t == 0 then apply(stage) end
  state.k, state.t = state.k + 1, state.t + 1
  cross()
  local q = sushi("info")
  local inj, del = deltas(q)
  local sec = state.sec
  local sum = 0
  for i, item in ipairs(state.items) do
    local line_count = 0
    local src = state.sources[i]
    for line = 1, src.get_max_transport_line_index() do line_count = line_count + src.get_transport_line(line).get_item_count(item) end
    local flight = inj[i] - del[i] - line_count
    sum = sum + flight
    if sec.tmax[i] == nil or flight > sec.tmax[i] then sec.tmax[i] = flight end
  end
  sec.tot:add(sum)
  if state.k % 60 == 0 then
    local crs = {}
    for i = 1, #state.items do crs[i] = state.crossed[i] end
    state.seconds[#state.seconds + 1] = {s = state.stage, tot = sec.tot:flush(), tmax = sec.tmax, inj = inj, del = del, crs = crs}
    state.sec = new_second()
  end
  if state.t < stage.ticks then return end
  state.audits[#state.audits + 1] = {k = state.k, s = state.stage, phys = physical(q), inj = inj, del = del}
  state.stage, state.t = state.stage + 1, 0
  if state.stage <= #spec.stages then return end
  state.done = true
  dst.write_trace(input.world_id, {
    schema = "robust-sushi-case-v1",
    case = spec.name,
    init_tick = state.init_tick,
    start_tick = state.start_tick,
    epoch = state.epoch,
    interface = state.interface,
    ticks = state.k,
    seconds = state.seconds,
    audits = state.audits,
    construction = state.construction,
  }, input.source_sha256)
end

local function construction(name)
  return function(event)
    if not state.started or state.done then return end
    local e = event.entity
    state.construction[#state.construction + 1] = {k = state.k, event = name, entity = e and e.valid and e.name or nil}
  end
end

script.on_init(function()
  state.init_tick = game.tick
end)

state.construction = {}
script.on_event(defines.events.on_built_entity, construction("built"))
script.on_event(defines.events.on_robot_built_entity, construction("robot_built"))
script.on_event(defines.events.on_player_mined_entity, construction("mined"))
script.on_event(defines.events.on_robot_mined_entity, construction("robot_mined"))

script.on_event(defines.events.on_tick, function()
  state.n = state.n + 1
  if spec.kind == "inspect" then
    if state.n == 1 then inspect() end
    return
  end
  if state.n == 1 then
    local all = {}
    for i = 1, #spec.stages[1].periods do all[i] = i end
    state.interface = apply({missing = all, stopped = all, periods = {}, duties = {}})
    local q = sushi("info")
    state.epoch = q.epoch
    reset(q)
  end
  if not state.started and (game.tick - state.epoch) % spec.align == spec.phase then
    state.started = true
    start()
  end
  if state.started and not state.done then step() end
  if state.n == input.ticks and not state.done then
    dst.write_incomplete_trace(input.world_id, "tick budget exhausted before case finished", {case = spec.name, k = state.k}, input.source_sha256)
  end
end)
