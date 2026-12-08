local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}
local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, ["splitter"] = true, ["loader"] = true,
  ["loader-1x1"] = true, ["linked-belt"] = true, ["lane-splitter"] = true}

local function counters()
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  local out = {}
  for i, name in ipairs(spec.items) do out[i] = stats.get_input_count(name) end
  return out
end

local function on_shift()
  local daytime = game.surfaces[1].daytime
  return daytime >= spec.shift_start and daytime < spec.shift_end
end

local function scarce_facts()
  local placed, held = {}, {}
  for _, name in ipairs(spec.scarce_entities) do placed[name] = 0 end
  for _, name in ipairs(spec.scarce_items) do held[name] = 0 end
  local function hold(name, count)
    if held[name] then held[name] = held[name] + count end
  end
  local function hold_stack(stack)
    if stack and stack.valid_for_read then hold(stack.name, stack.count) end
  end
  local characters = 0
  for _, surface in pairs(game.surfaces) do
    for _, name in ipairs(spec.scarce_entities) do
      placed[name] = placed[name] + surface.count_entities_filtered{name = name}
    end
    for _, e in pairs(surface.find_entities_filtered{}) do
      for i = 1, e.get_max_inventory_index() do
        local inventory = e.get_inventory(i)
        if inventory then
          for _, name in ipairs(spec.scarce_items) do hold(name, inventory.get_item_count(name)) end
        end
      end
      if BELTS[e.type] then
        for i = 1, e.get_max_transport_line_index() do
          local line = e.get_transport_line(i)
          for _, name in ipairs(spec.scarce_items) do hold(name, line.get_item_count(name)) end
        end
      end
      if e.type == "item-entity" then hold_stack(e.stack) end
      if e.type == "inserter" then hold_stack(e.held_stack) end
      if e.type == "character" then
        characters = characters + 1
        hold_stack(e.cursor_stack)
      end
    end
  end
  local player = game.players[1]
  if player and characters == 0 then
    for _, name in ipairs(spec.scarce_items) do hold(name, player.get_item_count(name)) end
    hold_stack(player.cursor_stack)
  end
  local unlocked = {}
  for _, name in ipairs(spec.scarce_items) do
    if game.forces.player.recipes[name].enabled then unlocked[#unlocked + 1] = name end
  end
  return {placed = placed, held = held, unlocked_recipes = unlocked}
end

local function clock_facts(running_prev)
  local f = spec.clock
  local clock = game.surfaces[1].find_entity(f.name, {f.x, f.y})
  if not clock then return {valid = false} end
  local behavior = clock.get_control_behavior()
  return {
    valid = true,
    enabled = behavior and behavior.enabled,
    wires = dst.wire_facts(clock),
    running = on_shift(),
    running_prev = running_prev,
  }
end

local function engineer()
  local out = {}
  for _, character in pairs(game.surfaces[1].find_entities_filtered{type = "character"}) do
    character.allow_dispatching_robots = false
    out[#out + 1] = {x = character.position.x, y = character.position.y}
  end
  return out
end

local function begin()
  local surface = game.surfaces[1]
  state.inspect = dst.world_inspect(true)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.engineer = engineer()
  state.scarce = scarce_facts()
  state.clock = clock_facts(state.init_running)
  state.ticks_per_day = surface.ticks_per_day
  state.daytime0 = surface.daytime
  state.running = on_shift()
  state.running0 = state.running
  state.seconds, state.edges = {}, {}
end

local function step(n)
  local r = n - 1
  local running_prev = state.running
  if r % 60 == 0 then state.seconds[#state.seconds + 1] = counters() end
  local running = on_shift()
  if running ~= state.running then
    state.edges[#state.edges + 1] = {r = r, on = running, c = counters()}
    state.running = running
  end
  return running_prev
end

local function finish(n, running_prev)
  dst.write_trace(input.world_id, {
    schema = "power-crisis-trace-v2",
    init_tick = state.init_tick,
    ticks = n,
    items = spec.items,
    inspect = state.inspect,
    inspect_end = dst.world_inspect(true),
    actor = state.actor,
    engineer = state.engineer,
    scarce = state.scarce,
    scarce_end = scarce_facts(),
    clock = state.clock,
    clock_end = clock_facts(running_prev),
    ticks_per_day = state.ticks_per_day,
    daytime0 = state.daytime0,
    running0 = state.running0,
    seconds = state.seconds,
    edges = state.edges,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
  state.init_running = on_shift()
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  local running_prev = step(n)
  if n == input.ticks then finish(n, running_prev) end
end)
