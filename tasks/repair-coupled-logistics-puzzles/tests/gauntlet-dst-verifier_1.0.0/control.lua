local dst = require("dst_lib")
local input = dst.read_input()
local world = input.world
local trace = {schema = "logistics-gauntlet-trace-v1", kind = world.kind, board = world.board, first = world.first, cases = {}}
local SURFACE = "belt-routing"
local n, done, case, second = 0, false, nil, nil

local function item_name(f)
  local name = f and (f.name or f)
  if name ~= nil and type(name) ~= "string" then name = name.name end
  return name or ""
end

local function config(e)
  local row = {name = e.name, x = e.position.x, y = e.position.y, direction = e.direction}
  if e.type == "assembling-machine" then
    local recipe = e.get_recipe()
    row.recipe = recipe and recipe.name or ""
  elseif e.type == "splitter" then
    row.filter = item_name(e.splitter_filter)
    row.input = e.splitter_input_priority
    row.output = e.splitter_output_priority
  elseif e.type == "inserter" or e.type == "loader" then
    if e.type == "inserter" then
      row.mode = e.inserter_filter_mode
      row.stack = e.inserter_stack_size_override
    else
      row.loader_type = e.loader_type
    end
    row.filters = {}
    for i = 1, e.filter_slot_count do row.filters[i] = item_name(e.get_filter(i)) end
  end
  return row
end

local CONFIG_TYPES = {["assembling-machine"] = true, splitter = true, inserter = true, loader = true}

local function fixtures(surface)
  local counts, configs, wires = {}, {}, {}
  for _, e in pairs(surface.find_entities_filtered{force = "board"}) do
    counts[e.name] = (counts[e.name] or 0) + 1
    if CONFIG_TYPES[e.type] then configs[#configs + 1] = config(e) end
    local w = dst.wire_facts(e)
    if #w > 0 then wires[#wires + 1] = {name = e.name, x = e.position.x, y = e.position.y, wires = w} end
  end
  return {counts = counts, configs = configs, wires = wires}
end

local function add_stack(held, stack)
  if stack and stack.valid_for_read then held[stack.name] = (held[stack.name] or 0) + stack.count end
end

local function add_inventory(held, inventory)
  if not inventory then return end
  for _, item in pairs(inventory.get_contents()) do held[item.name] = (held[item.name] or 0) + item.count end
end

local function kit(surface)
  local team, held = {}, {}
  local BELTS = {["transport-belt"] = true, ["underground-belt"] = true, splitter = true}
  for _, e in pairs(surface.find_entities_filtered{force = "team-1"}) do
    if e.type ~= "character" then
      local b = e.bounding_box
      team[#team + 1] = {name = e.name, type = e.type, x = e.position.x, y = e.position.y,
        box = {b.left_top.x, b.left_top.y, b.right_bottom.x, b.right_bottom.y}}
      if e.type == "container" then add_inventory(held, e.get_inventory(defines.inventory.chest)) end
    end
  end
  for _, e in pairs(surface.find_entities()) do
    if BELTS[e.type] then
      for line = 1, e.get_max_transport_line_index() do
        for _, item in pairs(e.get_transport_line(line).get_contents()) do
          held[item.name] = (held[item.name] or 0) + item.count
        end
      end
    elseif e.type == "inserter" then
      add_stack(held, e.held_stack)
    end
  end
  for _, p in pairs(game.players) do
    add_stack(held, p.cursor_stack)
    add_inventory(held, p.get_inventory(defines.inventory.character_main))
    add_inventory(held, p.get_inventory(defines.inventory.character_trash))
  end
  for _, s in pairs(game.surfaces) do
    for _, corpse in pairs(s.find_entities_filtered{type = "character-corpse"}) do
      add_inventory(held, corpse.get_inventory(defines.inventory.character_corpse))
    end
    for _, item in pairs(s.find_entities_filtered{type = "item-entity"}) do add_stack(held, item.stack) end
  end
  return {team = team, held = held}
end

local function audit()
  local surface = assert(game.surfaces[SURFACE], "missing surface " .. SURFACE)
  trace.hooks = {
    replay = remote.interfaces.gauntlet ~= nil and remote.interfaces.gauntlet.replay ~= nil,
    shift_event = remote.interfaces.gauntlet ~= nil and remote.interfaces.gauntlet.shift_event ~= nil,
  }
  trace.actor = dst.actor_audit{expected_seats = 1, permission_group = "Default", denied_actions = world.denied_actions}
  trace.fixtures = fixtures(surface)
  trace.kit = kit(surface)
end

local function new_second(outputs)
  local s = {own = {}, foreign = {}, consumed = {}, offered = {}}
  for j = 1, outputs do s.own[j], s.foreign[j] = 0, 0 end
  return s
end

local function add_counts(target, source)
  for k, v in pairs(source or {}) do target[k] = (target[k] or 0) + v end
end

local function on_shift(event)
  if done or event.board ~= world.board or event.mode ~= "replay" then return end
  if event.elapsed == 0 then
    case = {index = event.case, start_tick = event.tick, case_ticks = event.case_ticks, inputs = event.inputs,
      outputs = event.outputs, cycles = event.cycles, items = {}, open = {}, seconds = {}, events = 0}
    for j, sink in ipairs(event.sinks) do case.items[j], case.open[j] = sink.item, sink.open end
    second = new_second(#event.sinks)
  end
  case.events = case.events + 1
  for j, sink in ipairs(event.sinks) do
    second.own[j] = second.own[j] + sink.own
    second.foreign[j] = second.foreign[j] + sink.foreign
  end
  add_counts(second.consumed, event.consumed)
  add_counts(second.offered, event.offered)
  if event.elapsed % 60 == 59 then
    case.seconds[#case.seconds + 1] = second
    second = new_second(#event.sinks)
  end
  if event.case_end then
    case.end_tick = event.tick
    trace.cases[#trace.cases + 1] = case
  end
  if event.run_end then
    trace.run_end_tick = event.tick
    dst.write_trace(input.world_id, trace, input.source_sha256)
    done = true
  end
end

local function begin()
  trace.begin_tick = game.tick
  if world.kind == "audit" then
    audit()
    dst.write_trace(input.world_id, trace, input.source_sha256)
    done = true
    return
  end
  local hooks = remote.interfaces.gauntlet
  assert(hooks and hooks.replay and hooks.shift_event, "world lacks the gauntlet replay hooks")
  script.on_event(remote.call("gauntlet", "shift_event"), on_shift)
  trace.replay_ticks = remote.call("gauntlet", "replay", {board = world.board, cases = world.cases, case_ticks = world.case_ticks})
end

script.on_init(function()
  trace.loaded_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  n = n + 1
  if n == 1 then begin() end
  if not done and n >= input.ticks then
    dst.write_incomplete_trace(input.world_id, "tick budget exhausted after " .. #trace.cases .. " cases", trace, input.source_sha256)
    done = true
  end
end)
