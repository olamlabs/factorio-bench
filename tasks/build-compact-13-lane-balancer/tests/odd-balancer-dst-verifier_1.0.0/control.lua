local dst = require("dst_lib")
local input = dst.read_input()
local world = input.world
local LANES = 26
local ITEM = {name = world.item, count = 1}
local state

local function on_lanes(mask)
  local on = {}
  for m = 1, LANES do on[m] = bit32.band(mask, bit32.lshift(1, m - 1)) ~= 0 end
  return on
end

local function zeros()
  local row = {}
  for m = 1, LANES do row[m] = 0 end
  return row
end

local function copy(row)
  local out = {}
  for m = 1, LANES do out[m] = row[m] end
  return out
end

local function resolve_fixtures(surface)
  local units, missing, ports = {}, {}, {inputs = {}, outputs = {}}
  for i, spec in ipairs(world.fixtures) do
    local e = surface.find_entity(spec.name, {spec.x, spec.y})
    if e and e.position.x == spec.x and e.position.y == spec.y and e.direction == spec.direction
      and e.force.name == "player" and not e.minable then
      units[e.unit_number] = true
      if spec.port then ports[spec.port][spec.belt] = e end
    else
      missing[#missing + 1] = i
    end
  end
  return units, missing, ports
end

local function kit_ledger(surface, fixture_units)
  local ledger = {}
  for _, name in ipairs(world.kit) do
    ledger[name] = {placed = 0, characters = 0, cursors = 0, corpses = 0, ground = 0, robot_cargo = 0, belts = 0}
  end
  local function add(name, where, count)
    if ledger[name] then ledger[name][where] = ledger[name][where] + count end
  end
  local function add_inventory(inventory, where)
    if not inventory then return end
    for name, row in pairs(ledger) do row[where] = row[where] + inventory.get_item_count(name) end
  end
  local counted = {}
  local function add_character(character)
    if not (character and character.valid) or counted[character.unit_number] then return end
    counted[character.unit_number] = true
    add_inventory(character.get_inventory(defines.inventory.character_main), "characters")
    add_inventory(character.get_inventory(defines.inventory.character_trash), "characters")
  end
  for _, p in pairs(game.players) do
    if p.character then
      add_character(p.character)
    else
      add_inventory(p.get_main_inventory(), "characters")
      add_inventory(p.get_inventory(defines.inventory.character_trash), "characters")
    end
    local stack = p.cursor_stack
    if stack and stack.valid_for_read then add(stack.name, "cursors", stack.count) end
  end
  for _, e in pairs(surface.find_entities()) do
    if e.force.name == "player" and ledger[e.name] and not fixture_units[e.unit_number] then add(e.name, "placed", 1) end
    if e.type == "character" then
      add_character(e)
    elseif e.type == "character-corpse" then
      add_inventory(e.get_inventory(defines.inventory.character_corpse), "corpses")
    elseif e.type == "item-entity" and e.stack.valid_for_read then
      add(e.stack.name, "ground", e.stack.count)
    elseif e.type == "construction-robot" or e.type == "logistic-robot" then
      add_inventory(e.get_inventory(defines.inventory.robot_cargo), "robot_cargo")
    elseif e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" then
      for line = 1, e.get_max_transport_line_index() do
        for name, row in pairs(ledger) do row.belts = row.belts + e.get_transport_line(line).get_item_count(name) end
      end
    end
  end
  return ledger
end

local function audit(surface, fixture_units, missing)
  local counts, built, configured, wired, ghosts = {}, {}, {}, {}, 0
  for _, e in pairs(surface.find_entities()) do
    local force = e.force.name
    counts[force] = counts[force] or {}
    counts[force][e.name] = (counts[force][e.name] or 0) + 1
    if e.type == "entity-ghost" or e.type == "tile-ghost" then ghosts = ghosts + 1 end
    if force == "player" and not fixture_units[e.unit_number] then
      local box = e.bounding_box
      local b = built[e.name]
      if not b then
        built[e.name] = {count = 1, left = box.left_top.x, top = box.left_top.y, right = box.right_bottom.x, bottom = box.right_bottom.y}
      else
        b.count = b.count + 1
        b.left = math.min(b.left, box.left_top.x)
        b.top = math.min(b.top, box.left_top.y)
        b.right = math.max(b.right, box.right_bottom.x)
        b.bottom = math.max(b.bottom, box.right_bottom.y)
      end
    end
    if e.type == "splitter" then
      local filter = e.splitter_filter
      if e.splitter_input_priority ~= "none" or e.splitter_output_priority ~= "none" or filter then
        configured[#configured + 1] = {e.position.x, e.position.y, e.splitter_input_priority, e.splitter_output_priority, filter and filter.name or false}
      end
    end
    if e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" or e.type == "wall" then
      local wires = dst.wire_facts(e)
      if #wires > 0 then wired[#wired + 1] = {e.name, e.position.x, e.position.y, #wires} end
    end
  end
  local permissions = {}
  for _, group in pairs(game.permissions.groups) do
    local allowed = {}
    for _, name in ipairs(world.audited_actions) do
      local action = assert(defines.input_action[name], "unknown input action " .. name)
      if group.allows_action(action) then allowed[#allowed + 1] = name end
    end
    permissions[#permissions + 1] = {group = group.name, allowed = allowed}
  end
  local cheats = {}
  for _, p in pairs(game.players) do cheats[#cheats + 1] = {index = p.index, admin = p.admin, cheat_mode = p.cheat_mode} end
  return {
    actor_audit = dst.actor_audit{expected_seats = 1},
    players = cheats,
    permissions = permissions,
    missing_fixtures = missing,
    counts = counts,
    built = built,
    configured_splitters = configured,
    wired = wired,
    ghosts = ghosts,
    kit = kit_ledger(surface, fixture_units),
  }
end

local function clear_lines(surface)
  for _, e in pairs(surface.find_entities_filtered{type = {"transport-belt", "underground-belt", "splitter"}}) do
    for line = 1, e.get_max_transport_line_index() do e.get_transport_line(line).clear() end
  end
end

local function begin_case(index)
  local spec = world.cases[index]
  clear_lines(state.surface)
  state.case = {
    offset = 0,
    inputs = on_lanes(spec.inputs_mask),
    outputs = on_lanes(spec.outputs_mask),
    sent = zeros(),
    received = zeros(),
    record = {index = spec.index, inputs_mask = spec.inputs_mask, outputs_mask = spec.outputs_mask, group = spec.group, sent = {zeros()}, received = {zeros()}},
  }
end

script.on_init(function()
  local surface = game.surfaces[1]
  local units, missing, ports = resolve_fixtures(surface)
  local handoff = audit(surface, units, missing)
  state = {
    surface = surface,
    fixture_units = units,
    missing = missing,
    start_tick = game.tick,
    inputs = ports.inputs,
    outputs = ports.outputs,
    next = 1,
    trace = {handoff = handoff, cadence = world.cadence, case_ticks = world.case_ticks, cases = {}},
  }
  begin_case(1)
end)

script.on_event(defines.events.on_tick, function(event)
  if state.done then return end
  local c = state.case
  c.offset = c.offset + 1
  for i, belt in pairs(state.inputs) do
    for lane = 1, 2 do
      local m = (i - 1) * 2 + lane
      if c.inputs[m] and belt.get_transport_line(lane).insert_at_back(ITEM) then c.sent[m] = c.sent[m] + 1 end
    end
  end
  for i, belt in pairs(state.outputs) do
    for lane = 1, 2 do
      local m = (i - 1) * 2 + lane
      if c.outputs[m] then
        local line = belt.get_transport_line(lane)
        c.received[m] = c.received[m] + line.get_item_count(world.item)
        line.clear()
      end
    end
  end
  if c.offset % world.cadence == 0 then
    c.record.sent[#c.record.sent + 1] = copy(c.sent)
    c.record.received[#c.record.received + 1] = copy(c.received)
  end
  if c.offset == world.case_ticks then
    state.trace.cases[#state.trace.cases + 1] = c.record
    state.next = state.next + 1
    if state.next > #world.cases then
      state.done = true
      state.trace.handoff_end = audit(state.surface, state.fixture_units, state.missing)
      dst.write_trace(input.world_id, state.trace, input.source_sha256)
      return
    end
    begin_case(state.next)
  end
  if event.tick - state.start_tick >= input.ticks then
    state.done = true
    dst.write_incomplete_trace(input.world_id, "tick budget exhausted", state.trace, input.source_sha256)
  end
end)
