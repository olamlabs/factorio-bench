local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local wire = defines.wire_connector_id
local state = {samples = {}}

local function find(part)
  return game.surfaces[1].find_entity(part[1], {part[2], part[3]})
end

local function contract()
  local siege = remote.interfaces.siege or {}
  local out = {permutation = siege.permutation == true, dock_schedule = siege.dock_schedule == true}
  for role, part in pairs(spec.dock) do
    local e = find(part)
    out[role] = e ~= nil and not e.minable and not e.destructible
  end
  return out
end

local function magazines(e)
  local n = 0
  for _, name in ipairs(spec.magazines) do
    if e.type == "inserter" then
      local hand = e.held_stack
      if hand.valid_for_read and hand.name == name then n = n + hand.count end
    elseif e.type == "item-entity" then
      if e.stack.valid_for_read and e.stack.name == name then n = n + e.stack.count end
    elseif e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" or e.type == "loader" or e.type == "loader-1x1" then
      for line = 1, e.get_max_transport_line_index() do n = n + e.get_transport_line(line).get_item_count(name) end
    else
      n = n + e.get_item_count(name)
    end
  end
  return n
end

local function inside(position, area)
  return position.x >= area[1][1] and position.x <= area[2][1] and position.y >= area[1][2] and position.y <= area[2][2]
end

local function lifeline()
  local surface, zones = game.surfaces[1], {}
  for _, zone in ipairs(spec.lifeline_zones) do
    local total, legacy = 0, 0
    for _, e in ipairs(surface.find_entities_filtered{area = zone.area, type = spec.lifeline_types}) do
      if e.force.name ~= "enemy" then
        local n = magazines(e)
        total = total + n
        if zone.legacy_types[e.type] and inside(e.position, zone.legacy_area) then legacy = legacy + n end
      end
    end
    zones[zone.id] = {total = total, legacy = legacy}
  end
  local wagons = 0
  for _, wagon in ipairs(surface.find_entities_filtered{area = spec.wagon_area, type = "cargo-wagon", force = "player"}) do
    wagons = wagons + magazines(wagon)
  end
  zones.wagons = {total = wagons, legacy = wagons}
  return zones
end

local function intruders()
  local found = {}
  for _, area in ipairs(spec.intruder_areas) do
    for _, e in ipairs(game.surfaces[1].find_entities_filtered{area = area, force = "enemy", type = spec.intruder_types}) do
      found[#found + 1] = {e.name, math.floor(e.position.x), math.floor(e.position.y)}
    end
  end
  return found
end

local function board(e)
  local out = {}
  for _, section in ipairs(e.get_or_create_control_behavior().sections) do
    for _, f in ipairs(section.filters) do
      if f.value then out[#out + 1] = {f.value.name, f.min} end
    end
  end
  return out
end

local function sample(tags, edges)
  local surface = game.surfaces[1]
  local stats = game.forces.player.get_item_production_statistics(surface)
  local made, used = {}, {}
  for i, name in ipairs(spec.items) do
    made[i] = stats.get_input_count(name)
    used[i] = stats.get_output_count(name)
  end
  local row = {t = game.tick, tags = tags, edges = edges, daytime = surface.daytime, made = made, used = used}
  local dock = state.dock
  if dock then
    local total = dock.count.get_circuit_network(wire.combinator_output_red)
    local pulse = dock.unloader.get_circuit_network(wire.circuit_green)
    local hand = dock.unloader.held_stack
    row.picked_up, row.works = {}, {}
    for i, name in ipairs(spec.goods) do
      local signal = {type = "item", name = name, quality = "normal"}
      local picked = (total and total.get_signal(signal) or 0) + (pulse and pulse.get_signal(signal) or 0)
      row.picked_up[i] = picked
      row.works[i] = picked - ((hand.valid_for_read and hand.name == name) and hand.count or 0)
    end
    row.board = board(dock.board)
    row.order = board(dock.order)
    row.clock_open = dock.clock.get_or_create_control_behavior().enabled
  end
  row.lifeline = lifeline()
  row.intruders = intruders()
  state.samples[#state.samples + 1] = row
end

local function config(e)
  local cb = e.get_control_behavior()
  if e.type == "decider-combinator" or e.type == "arithmetic-combinator" then
    return {parameters = cb and cb.parameters}
  end
  if e.type == "inserter" then
    local filters = {}
    for i = 1, e.filter_slot_count do
      local f = e.get_filter(i)
      filters[i] = f and f.name or ""
    end
    local out = {use_filters = e.use_filters, filters = filters, stack_override = e.inserter_stack_size_override}
    if cb then
      out.cb = {
        enable_disable = cb.circuit_enable_disable, condition = cb.circuit_condition, set_filters = cb.circuit_set_filters,
        set_stack_size = cb.circuit_set_stack_size, stack_signal = cb.circuit_stack_control_signal,
        read_hand = cb.circuit_read_hand_contents, hand_mode = cb.circuit_hand_read_mode,
      }
    end
    return out
  end
  if e.type == "constant-combinator" then
    if e == state.dock.order or e == state.dock.board then return {} end
    local sections = {}
    for i, section in ipairs(cb.sections) do sections[i] = section.filters end
    return {sections = sections}
  end
  if e.type == "infinity-container" then
    return {remove_unfiltered = e.remove_unfiltered_items, filters = e.infinity_container_filters}
  end
  if e.type == "container" then
    return {bar = e.get_inventory(defines.inventory.chest).get_bar()}
  end
  if e.type == "lamp" and cb then
    return {condition = cb.circuit_condition}
  end
  return {}
end

local function fixtures()
  local rows = {}
  for _, e in ipairs(game.surfaces[1].find_entities()) do
    if not e.minable and not e.destructible and e.type ~= "character" and e.type ~= "character-corpse" and e.type ~= "resource" then
      local player_wires = {}
      for _, connector in pairs(e.get_wire_connectors(false)) do
        for _, c in pairs(connector.real_connections) do
          if c.origin == defines.wire_origin.player then
            local o = c.target.owner
            player_wires[#player_wires + 1] = {connector.wire_connector_id, o.name, o.position.x, o.position.y, c.target.wire_connector_id}
          end
        end
      end
      rows[#rows + 1] = {
        name = e.name, type = e.type, x = e.position.x, y = e.position.y, direction = e.direction, force = e.force.name,
        rotatable = e.rotatable, operable = e.operable, config = config(e), player_wires = player_wires, wires = dst.wire_facts(e),
      }
    end
  end
  return rows
end

local function walls()
  local surface, out = game.surfaces[1], {}
  for i, area in ipairs(spec.wall_areas) do
    out[i] = surface.count_entities_filtered{name = "stone-wall", area = area, force = "player"}
  end
  return out
end

local function finish()
  dst.write_trace(input.world_id, {
    schema = "fortress-brick-trace-v1",
    permutation = spec.permutation,
    init_tick = state.init_tick,
    world = state.world,
    contract = state.contract,
    actor = state.actor,
    fixtures_start = state.fixtures_start,
    walls_finish = walls(),
    samples = state.samples,
  }, input.source_sha256)
end

script.on_init(function()
  local surface = game.surfaces[1]
  state.init_tick = game.tick
  state.contract = contract()
  local ok = true
  for _, v in pairs(state.contract) do ok = ok and v end
  state.world = {ticks_per_day = surface.ticks_per_day, daytime = surface.daytime, morning = surface.morning, freeze_daytime = surface.freeze_daytime}
  if ok then
    state.dock = {}
    for role, part in pairs(spec.dock) do state.dock[role] = find(part) end
    local pickups, orders, daytime_tick, sweep_interval = remote.call("siege", "dock_schedule")
    state.world.pickups, state.world.orders, state.world.daytime_tick, state.world.sweep_interval = pickups, orders, daytime_tick, sweep_interval
    remote.call("siege", "permutation", spec.permutation)
  end
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.prev_daytime = surface.daytime
  state.marks = {}
  for _, offset in ipairs(spec.mark_offsets) do state.marks[state.init_tick + offset] = true end
end)

script.on_event(defines.events.on_tick, function()
  local tick = game.tick
  local daytime = game.surfaces[1].daytime
  local edges = {}
  for _, f in ipairs(spec.day_edges) do
    if (daytime - f) % 1 < (state.prev_daytime - f) % 1 then edges[#edges + 1] = f end
  end
  state.prev_daytime = daytime
  local tags = {}
  if tick % spec.sweep_interval == 1 then tags[#tags + 1] = "sweep" end
  if state.marks[tick] then tags[#tags + 1] = "mark" end
  if #edges > 0 then tags[#tags + 1] = "edge" end
  if #tags > 0 then sample(tags, edges) end
  if state.dock and tick == state.init_tick + spec.seal_offset then state.fixtures_start = fixtures() end
  if tick == state.init_tick + spec.finish_offset then finish() end
end)
