local dst = require("dst_lib")
local input = dst.read_input()
local world = input.world
local state

local BELTS = {
  ["transport-belt"] = true, ["fast-transport-belt"] = true, ["express-transport-belt"] = true,
  ["underground-belt"] = true, ["fast-underground-belt"] = true, ["express-underground-belt"] = true,
}

local function stacks(inventory)
  local out = {}
  if not inventory then return out end
  for _, item in pairs(inventory.get_contents()) do
    out[#out + 1] = {name = item.name, count = item.count}
  end
  return out
end

local function cursor(player)
  local stack = player.cursor_stack
  if stack and stack.valid_for_read then return {{name = stack.name, count = stack.count}} end
  return {}
end

local function players()
  local out = {}
  for _, p in pairs(game.players) do
    local character = p.character
    local main = not character and p.get_main_inventory() or nil
    local cargo = stacks(main)
    for _, stack in ipairs(stacks(not character and p.get_inventory(defines.inventory.character_trash) or nil)) do cargo[#cargo + 1] = stack end
    out[#out + 1] = {
      index = p.index,
      connected = p.connected,
      admin = p.admin,
      cheat_mode = p.cheat_mode,
      controller_type = p.controller_type,
      position = {x = p.position.x, y = p.position.y},
      permission_group = p.permission_group and p.permission_group.name or nil,
      character = character and character.valid and character.unit_number or nil,
      cursor = cursor(p),
      cargo = cargo,
      cargo_owner = main and main.entity_owner and main.entity_owner.unit_number or nil,
    }
  end
  return out
end

local function entity_fact(e)
  local fact = {
    unit = e.unit_number, name = e.name, type = e.type, force = e.force.name,
    x = e.position.x, y = e.position.y, direction = e.direction,
    to_be_deconstructed = e.to_be_deconstructed(),
  }
  if e.type == "entity-ghost" or e.type == "tile-ghost" then fact.ghost_name = e.ghost_name end
  if BELTS[e.name] then
    if e.type == "underground-belt" then
      fact.belt_to_ground_type = e.belt_to_ground_type
      fact.partner = e.neighbours and e.neighbours.unit_number or nil
    end
    local outputs = {}
    for _, next_entity in pairs(e.belt_neighbours.outputs) do outputs[#outputs + 1] = next_entity.unit_number end
    fact.outputs = outputs
    fact.cargo = {}
    for line = 1, e.get_max_transport_line_index() do
      for _, item in pairs(e.get_transport_line(line).get_contents()) do fact.cargo[#fact.cargo + 1] = {name = item.name, count = item.count} end
    end
    fact.wires = dst.wire_facts(e)
    local control = e.get_control_behavior()
    fact.circuit_enable_disable = control and control.circuit_enable_disable or false
    fact.logistic_condition = control and control.connect_to_logistic_network or false
  end
  if e.type == "item-entity" then fact.stack = {{name = e.stack.name, count = e.stack.count}} end
  if e.type == "construction-robot" then fact.cargo = stacks(e.get_inventory(defines.inventory.robot_cargo)) end
  if e.type == "character-corpse" then fact.cargo = stacks(e.get_inventory(defines.inventory.character_corpse)) end
  if e.type == "character" then
    fact.cargo = stacks(e.get_inventory(defines.inventory.character_main))
    for _, stack in ipairs(stacks(e.get_inventory(defines.inventory.character_trash))) do fact.cargo[#fact.cargo + 1] = stack end
    fact.player = e.player and e.player.index or nil
  end
  if e.type == "wall" then
    fact.health = e.health
    fact.max_health = e.max_health
  end
  return fact
end

local function geometry()
  local out = {}
  for _, e in pairs(game.surfaces[1].find_entities_filtered{name = world.belt_names}) do
    out[#out + 1] = table.concat({e.name, e.position.x, e.position.y, e.direction, e.type == "underground-belt" and e.belt_to_ground_type or "belt"}, ":")
  end
  table.sort(out)
  return out
end

local function handoff_facts()
  local surfaces, entities, ghosts = {}, {}, {}
  for _, surface in pairs(game.surfaces) do
    surfaces[#surfaces + 1] = surface.name
    for _, ghost in pairs(surface.find_entities_filtered{type = {"entity-ghost", "tile-ghost"}}) do
      ghosts[#ghosts + 1] = {surface = surface.name, type = ghost.type, ghost_name = ghost.ghost_name, x = ghost.position.x, y = ghost.position.y}
    end
  end
  local surface = game.surfaces[1]
  for _, e in pairs(surface.find_entities()) do entities[#entities + 1] = entity_fact(e) end
  table.sort(entities, function(a, b)
    if a.x ~= b.x then return a.x < b.x end
    if a.y ~= b.y then return a.y < b.y end
    return a.name < b.name
  end)
  local area = world.terrain_area
  local tiles = {}
  for _, tile in pairs(surface.find_tiles_filtered{area = area, name = world.background_tile, invert = true}) do
    tiles[#tiles + 1] = {x = tile.position.x, y = tile.position.y, name = tile.name}
  end
  table.sort(tiles, function(a, b) if a.x ~= b.x then return a.x < b.x end return a.y < b.y end)
  local permissions = {}
  for _, group in pairs(game.permissions.groups) do
    local allowed = {}
    for _, name in ipairs(world.audited_actions) do
      local action = assert(defines.input_action[name], "unknown input action " .. name)
      if group.allows_action(action) then allowed[#allowed + 1] = name end
    end
    permissions[#permissions + 1] = {group = group.name, allowed = allowed}
  end
  return {
    east = defines.direction.east,
    actor_audit = dst.actor_audit{expected_seats = 1, permission_group = world.permission_group},
    players = players(),
    surfaces = surfaces,
    ghosts = ghosts,
    entities = entities,
    tiles = tiles,
    permissions = permissions,
  }
end

local function pad_entity(x)
  local found = game.surfaces[1].find_entities_filtered{position = {x + 0.5, 0.5}, name = world.belt_names}
  return found[1]
end

local function start()
  local handoff = handoff_facts()
  dst.clear_tile_proxies()
  for _, e in pairs(game.surfaces[1].find_entities_filtered{name = world.belt_names}) do
    for line = 1, e.get_max_transport_line_index() do e.get_transport_line(line).clear() end
  end
  local inputs, outputs, streams = {}, {}, {}
  for i, stream in ipairs(world.streams) do
    inputs[i] = pad_entity(stream.input_x)
    outputs[i] = pad_entity(stream.output_x)
    streams[i] = {item = stream.item, inserted = {}, delivered = {}, foreign = {}, foreign_items = {}}
  end
  return {
    start_tick = game.tick,
    inputs = inputs,
    outputs = outputs,
    bucket = {{0, 0, 0}, {0, 0, 0}, {0, 0, 0}},
    trace = {
      phase = world.phase,
      phase_ticks = world.phase_ticks,
      feed_period = world.feed_period,
      lane = 1 + world.phase % 2,
      start_tick = game.tick,
      handoff = handoff,
      geometry_start = geometry(),
      streams = streams,
    },
  }
end

local function live(entity)
  return entity and entity.valid and entity or nil
end

local function step(age)
  local phase = world.phase
  local lane = state.trace.lane
  for i, stream in ipairs(state.trace.streams) do
    local bucket = state.bucket[i]
    local source = live(state.inputs[i])
    if source and age % world.feed_period == (i * 3 + phase) % world.feed_period then
      if source.get_transport_line(lane).insert_at_back{name = stream.item, count = 1} then bucket[1] = bucket[1] + 1 end
    end
    local sink = live(state.outputs[i])
    if sink then
      for line_index = 1, 2 do
        local line = sink.get_transport_line(line_index)
        for _, content in pairs(line.get_contents()) do
          local removed = line.remove_item{name = content.name, quality = content.quality, count = content.count}
          if content.name == stream.item then
            bucket[2] = bucket[2] + removed
          else
            bucket[3] = bucket[3] + removed
            stream.foreign_items[content.name] = (stream.foreign_items[content.name] or 0) + removed
          end
        end
      end
    end
  end
end

local function flush()
  for i, stream in ipairs(state.trace.streams) do
    local bucket = state.bucket[i]
    stream.inserted[#stream.inserted + 1] = bucket[1]
    stream.delivered[#stream.delivered + 1] = bucket[2]
    stream.foreign[#stream.foreign + 1] = bucket[3]
    state.bucket[i] = {0, 0, 0}
  end
end

script.on_init(function()
  state = start()
end)

script.on_event(defines.events.on_tick, function(event)
  if state.done then return end
  local age = event.tick - state.start_tick
  if age < 1 then return end
  step(age)
  if age % 60 == 0 then flush() end
  if age < world.phase_ticks then return end
  state.done = true
  state.trace.geometry_end = geometry()
  state.trace.end_age = age
  dst.write_trace(input.world_id, state.trace, input.source_sha256)
end)
