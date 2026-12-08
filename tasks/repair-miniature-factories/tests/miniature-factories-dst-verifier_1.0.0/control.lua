local dst = require("dst_lib")
local input = dst.read_input()
local world = input.world
local state

local function fixture(surface, spec)
  local entity = surface.find_entity(spec.name, spec.position)
  assert(entity and not entity.minable, "missing fixture " .. spec.name .. " on " .. surface.name)
  return entity
end

local function resolve_boards()
  local boards = {}
  for i, spec in ipairs(world.fixtures.boards) do
    local surface = assert(game.surfaces[spec.surface], "missing surface " .. spec.surface)
    local sources = {}
    for _, source in ipairs(spec.sources) do
      sources[#sources + 1] = {entity = fixture(surface, source), items = source.items}
    end
    local lanes = {}
    for j, lane in ipairs(spec.lanes) do
      local machines = {}
      for _, machine in ipairs(lane.machines) do machines[#machines + 1] = fixture(surface, machine) end
      lanes[j] = {item = lane.item, sink = fixture(surface, lane.sink), machines = machines}
    end
    boards[i] = {surface = surface, sources = sources, lanes = lanes}
  end
  return boards
end

local function handoff_state()
  local permissions = {}
  for _, group in pairs(game.permissions.groups) do
    local allowed = {}
    for _, name in ipairs(world.audited_actions) do
      local action = assert(defines.input_action[name], "unknown input action " .. name)
      if group.allows_action(action) then allowed[#allowed + 1] = name end
    end
    permissions[#permissions + 1] = {group = group.name, allowed = allowed}
  end
  local ghosts = {}
  for _, surface in pairs(game.surfaces) do
    for _, ghost in pairs(surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do
      ghosts[#ghosts + 1] = {surface = surface.name, type = ghost.type, ghost_name = ghost.ghost_name, position = ghost.position, force = ghost.force.name}
    end
  end
  local audit = dst.actor_audit{expected_seats = 1, permission_group = "puzzle-play"}
  return {actor_audit = audit, permissions = permissions, ghosts = ghosts}
end

local function clear(board)
  for _, item in pairs(board.surface.find_entities_filtered{type = "item-entity"}) do item.destroy() end
  for _, entity in pairs(board.surface.find_entities()) do
    if entity.type ~= "entity-ghost" and entity.type ~= "tile-ghost" then
      for index = 1, entity.get_max_inventory_index() do
        local inventory = entity.get_inventory(index)
        if inventory then inventory.clear() end
      end
    end
    if entity.type == "inserter" then entity.held_stack.clear() end
    if entity.type == "assembling-machine" or entity.type == "furnace" then
      entity.crafting_progress = 0
      entity.bonus_progress = 0
    end
    if entity.type == "transport-belt" or entity.type == "underground-belt" or entity.type == "splitter" then
      for line = 1, entity.get_max_transport_line_index() do entity.get_transport_line(line).clear() end
    end
  end
end

local function refill(board, refills)
  local count = 32 + 8 * world.round
  for _, source in ipairs(board.sources) do
    local items = {}
    for _, name in ipairs(source.items) do items[#items + 1] = name end
    if (world.seed + world.round) % 2 ~= 0 then table.sort(items, function(a, b) return a > b end) end
    for _, name in ipairs(items) do
      assert(source.entity.insert{name = name, count = count} == count, "source refill rejected " .. name)
    end
    refills[#refills + 1] = {surface = board.surface.name, items = items, count = count}
  end
end

local function start(tick)
  local inspect_start
  if world.require_hooks then
    inspect_start = dst.world_inspect(true)
    dst.stop_rehearsal(true)
  else
    inspect_start = dst.world_inspect(false)
    dst.stop_rehearsal(false)
  end
  local boards = resolve_boards()
  local handoff = handoff_state()
  dst.clear_tile_proxies()
  local refills = {}
  local recorded = {}
  for i, board in ipairs(boards) do
    clear(board)
    refill(board, refills)
    local lanes = {}
    for j, lane in ipairs(board.lanes) do
      local machines = {}
      for m, machine in ipairs(lane.machines) do
        machines[m] = {name = machine.name, position = machine.position, baseline = machine.products_finished, crafted = {}}
      end
      lanes[j] = {item = lane.item, delivered = {}, machines = machines}
    end
    recorded[i] = {surface = board.surface.name, lanes = lanes}
  end
  return {
    start_tick = tick,
    boards = boards,
    trace = {
      round = world.round,
      seed = world.seed,
      round_ticks = world.round_ticks,
      start_tick = tick,
      handoff = handoff,
      inspect_start = inspect_start,
      refills = refills,
      sample_offsets = {},
      boards = recorded,
    },
  }
end

local function sample(offset)
  local trace = state.trace
  trace.sample_offsets[#trace.sample_offsets + 1] = offset
  for i, board in ipairs(state.boards) do
    for j, lane in ipairs(board.lanes) do
      local recorded = trace.boards[i].lanes[j]
      recorded.delivered[#recorded.delivered + 1] = lane.sink.get_item_count(lane.item)
      for m, machine in ipairs(lane.machines) do
        local crafted = recorded.machines[m].crafted
        crafted[#crafted + 1] = machine.products_finished - recorded.machines[m].baseline
      end
    end
  end
end

script.on_init(function()
  state = start(game.tick)
end)

script.on_event(defines.events.on_tick, function(event)
  if state.done then return end
  local offset = event.tick - state.start_tick
  if offset % 60 ~= 0 then return end
  sample(offset)
  if offset < world.round_ticks then return end
  state.done = true
  state.trace.inspect_end = dst.world_inspect(false)
  dst.write_trace(input.world_id, state.trace, input.source_sha256)
end)
