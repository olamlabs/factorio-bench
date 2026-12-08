local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local DENIED = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui',
  'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record', 'delete_blueprint_record',
  'delete_blueprint_library', 'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint',
  'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards', 'add_permission_group', 'delete_permission_group',
  'edit_permission_group', 'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action'
}

local function surface() return game.surfaces[1] end

local function fixtures(name)
  local out = {}
  for _, e in pairs(surface().find_entities_filtered{name = name, force = 'player'}) do
    if not e.minable then out[#out + 1] = e end
  end
  table.sort(out, function(a, b)
    if a.position.y ~= b.position.y then return a.position.y < b.position.y end
    return a.position.x < b.position.x
  end)
  return out
end

local function one(name)
  local list = fixtures(name)
  local e = assert(list[#list], 'missing fixture ' .. name)
  return e
end

local function exit_belt()
  local best
  for _, e in ipairs(fixtures('transport-belt')) do
    if not best or e.position.x > best.position.x then best = e end
  end
  local e = assert(best, 'missing output belt')
  return e
end

local function construction()
  local entities = {}
  for _, e in pairs(surface().find_entities()) do
    local box = e.bounding_box
    entities[#entities + 1] = {
      name = e.name, type = e.type, x = e.position.x, y = e.position.y, direction = e.direction,
      force = e.force.name, minable = e.minable, operable = e.operable,
      box = {box.left_top.x, box.left_top.y, box.right_bottom.x, box.right_bottom.y},
    }
  end
  local sealed_wires = {}
  for _, name in ipairs{'electric-furnace', 'steel-chest', 'bulk-inserter'} do
    for _, e in ipairs(fixtures(name)) do
      for _, w in ipairs(dst.wire_facts(e)) do
        sealed_wires[#sealed_wires + 1] = {name, e.position.x, e.position.y, w}
      end
    end
  end
  return {tick = game.tick, entities = entities, sealed_wires = sealed_wires}
end

local function inspect()
  local built = construction()
  local beacon_modules, furnace_modules = {}, {}
  for _, e in ipairs(fixtures('beacon')) do
    beacon_modules[#beacon_modules + 1] = e.get_module_inventory().get_contents()
  end
  for _, e in ipairs(fixtures('electric-furnace')) do
    furnace_modules[#furnace_modules + 1] = e.get_module_inventory().get_item_count()
  end
  local sink = one('infinity-chest')
  local belt = exit_belt().get_or_create_control_behavior()
  local players = {}
  for _, p in pairs(game.players) do
    players[#players + 1] = {index = p.index, force = p.force.name, admin = p.admin, cheat_mode = p.cheat_mode}
  end
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    mods = script.active_mods,
    furnace_speed = prototypes.entity['electric-furnace'].get_crafting_speed(),
    rosters = remote.call('smelter-shift', 'rosters'),
    actor = dst.actor_audit{expected_seats = 1, permission_group = 'Default', denied_actions = DENIED},
    permission_audit = remote.call('smelter-shift', 'audit_permissions'),
    players = players,
    entities = built.entities,
    sealed_wires = built.sealed_wires,
    board_wires = dst.wire_facts(one('constant-combinator')),
    exit_wires = dst.wire_facts(exit_belt()),
    config = {
      loader_type = one('loader').loader_type,
      sink_filters = #sink.infinity_container_filters,
      exit_read_contents = belt.read_contents,
      exit_read_mode = belt.read_contents_mode,
      hold_mode = defines.control_behavior.transport_belt.content_read_mode.hold,
      beacon_modules = beacon_modules,
      furnace_modules = furnace_modules,
    },
  }
end

local run

local function payload()
  return {
    kind = 'roster', roster = world.roster, first_tick = run.first_tick, loaded_tick = storage.loaded_tick,
    start_elapsed = run.start_elapsed, ticks = run.t, outputs = run.positions, edges = run.edges, seconds = run.seconds, picks = run.picks,
  }
end

local function on_shift(e)
  if run.done then return end
  local t = run.t
  if t == 0 then run.start_elapsed = e.elapsed end
  local shipped = run.sink.get_item_count('iron-plate')
  run.sink.clear()
  local l1 = run.exit.get_transport_line(1).get_item_count('iron-plate')
  local l2 = run.exit.get_transport_line(2).get_item_count('iron-plate')
  local lane = math.min(l1, l2)
  local state = {t, e.north, e.south, e.loader, e.beacons, e.hand}
  local last = run.edges[#run.edges]
  if not last or last[2] ~= e.north or last[3] ~= e.south or last[4] ~= e.loader or last[5] ~= e.beacons or last[6] ~= e.hand then
    run.edges[#run.edges + 1] = state
  end
  local cap = 1 + game.forces.player.bulk_inserter_capacity_bonus
  if t % 60 == 0 then
    local sum, min = 0, nil
    for _, f in ipairs(run.furnaces) do
      sum = sum + f.crafting_speed
      if not min or f.crafting_speed < min then min = f.crafting_speed end
    end
    run.sec = {shipped = 0, full = 0, lane_sum = 0, ticks = 0, speed_sum = sum, speed_min = min, cap = cap}
    run.seconds[#run.seconds + 1] = run.sec
  end
  local sec = run.sec
  sec.shipped = sec.shipped + shipped
  sec.lane_sum = sec.lane_sum + lane
  sec.ticks = sec.ticks + 1
  if lane >= 4 then sec.full = sec.full + 1 end
  for i, ins in ipairs(run.outputs) do
    local held = ins.held_stack.valid_for_read and ins.held_stack.count or 0
    if held > 0 and not run.holding[i] then
      local target = ins.pickup_target
      run.picks[#run.picks + 1] = {t, i, held, cap, (target and target.valid and target.type == 'furnace') and 1 or 0}
    end
    run.holding[i] = held > 0
  end
  run.t = t + 1
  if e.shift_end then
    run.done = true
    local out = payload()
    out.end_inspect = construction()
    dst.write_trace(world.id, out, input.source_sha256)
  end
end

local function begin()
  if world.kind == 'inspect' then
    dst.write_trace(world.id, inspect(), input.source_sha256)
    return true
  end
  local outputs = {}
  for _, e in pairs(surface().find_entities_filtered{name = 'bulk-inserter', force = 'player'}) do
    if e.minable then outputs[#outputs + 1] = e end
  end
  table.sort(outputs, function(a, b)
    if a.position.x ~= b.position.x then return a.position.x < b.position.x end
    return a.position.y < b.position.y
  end)
  local positions = {}
  for i, e in ipairs(outputs) do positions[i] = {e.position.x, e.position.y} end
  local chest = one('infinity-chest')
  chest.remove_unfiltered_items = false
  local sink = chest.get_inventory(defines.inventory.chest)
  sink.clear()
  run = {
    first_tick = game.tick, t = 0, sink = sink, exit = exit_belt(), furnaces = fixtures('electric-furnace'),
    outputs = outputs, positions = positions, holding = {}, edges = {}, seconds = {}, picks = {},
  }
  remote.call('smelter-shift', 'start_shift', world.roster)
  script.on_event(remote.call('smelter-shift', 'shift_event'), on_shift)
  return false
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)

local started, written = false, false
script.on_event(defines.events.on_tick, function()
  if written then return end
  if not started then
    started = true
    written = begin()
    if written then return end
  end
  if run.done then
    written = true
  elseif game.tick - run.first_tick >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted during ' .. world.roster, payload(), input.source_sha256)
    written = true
  end
end)
