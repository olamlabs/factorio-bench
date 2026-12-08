local dst = require('dst_lib')
local suites = require('suites')
local input = dst.read_input()
local world = input.world

local FIXTURES = {
  power = {'electric-energy-interface', -7, -5}, substation = {'substation', -6, 0},
  input = {'constant-combinator', -4.5, 3.5}, port = {'medium-electric-pole', -2.5, 0.5},
}
for i = 0, 8 do FIXTURES['panel' .. i] = {'display-panel', -5.5 + i, -2.5} end
local DENIED = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui',
  'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record', 'delete_blueprint_record',
  'delete_blueprint_library', 'add_permission_group', 'delete_permission_group', 'edit_permission_group',
  'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action', 'craft', 'start_research'
}
local SIGNALS = {'X', 'R', 'V', 'S'}
local DIGITS = {}
for i = 0, 8 do DIGITS[i + 1] = {type = 'virtual', name = 'signal-' .. i} end

local function resolve()
  local s = game.surfaces[1]
  local found = {}
  for key, spec in pairs(FIXTURES) do
    local e = s.find_entity(spec[1], {spec[2], spec[3]})
    if e and e.valid and e.force.name == 'player' and not e.minable then found[key] = e end
  end
  return found
end

local function panels(found)
  local list = {}
  for i = 0, 8 do list[i + 1] = assert(found['panel' .. i], 'missing panel ' .. i) end
  return list
end

local function signal_name(signal)
  return signal and ((signal.type or 'item') .. ':' .. signal.name) or ''
end

local function inspect()
  local found = resolve()
  local fixtures, fixed_units = {}, {}
  for key, spec in pairs(FIXTURES) do
    local e = found[key]
    local fact = {key = key, name = spec[1], x = spec[2], y = spec[3], found = e ~= nil}
    if e then
      fixed_units[e.unit_number] = true
      fact.direction = e.direction
      fact.destructible = e.destructible
      fact.wires = dst.wire_facts(e)
      if e.type == 'electric-energy-interface' then
        fact.power_production = e.power_production
        fact.electric_buffer_size = e.electric_buffer_size
      elseif e.type == 'constant-combinator' then
        fact.enabled = e.get_or_create_control_behavior().enabled
      elseif e.type == 'display-panel' then
        local messages = {}
        for _, m in ipairs(e.get_or_create_control_behavior().messages or {}) do
          local c = m.condition or {}
          messages[#messages + 1] = {text = m.text or '', icon = signal_name(m.icon), signal = signal_name(c.first_signal),
            comparator = c.comparator or '', constant = c.constant or 0, second = signal_name(c.second_signal)}
        end
        fact.messages = messages
        fact.always_show = e.display_panel_always_show
      end
    end
    fixtures[#fixtures + 1] = fact
  end
  table.sort(fixtures, function(a, b) return a.key < b.key end)
  local built = {}
  for _, surface in pairs(game.surfaces) do
    for _, e in pairs(surface.find_entities()) do
      if not fixed_units[e.unit_number or -1] then
        local box = e.bounding_box
        built[#built + 1] = {name = e.name, type = e.type, force = e.force and e.force.name or '',
          quality = e.quality and e.quality.name or 'normal', surface = surface.index, x = e.position.x, y = e.position.y,
          box = {box.left_top.x, box.left_top.y, box.right_bottom.x, box.right_bottom.y}}
      end
    end
  end
  table.sort(built, function(a, b)
    if a.surface ~= b.surface then return a.surface < b.surface end
    if a.x ~= b.x then return a.x < b.x end
    if a.y ~= b.y then return a.y < b.y end
    return a.name < b.name
  end)
  local p = game.players[1]
  local character = p and p.character
  local force = game.forces.player
  local world_permissions = nil
  if remote.interfaces['signed-display'] and remote.interfaces['signed-display'].audit_permissions then
    local audit = remote.call('signed-display', 'audit_permissions')
    world_permissions = {valid = audit.valid, errors = audit.errors}
  end
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    dst_world = dst.has_world_hook('stop_rehearsal'),
    world_inspect = dst.world_inspect(false),
    actor = dst.actor_audit{expected_seats = 1, permission_group = 'Default', denied_actions = DENIED},
    player = {admin = p and p.admin, cheat_mode = p and p.cheat_mode,
      character_build_distance_bonus = character and character.character_build_distance_bonus or 0,
      character_reach_distance_bonus = character and character.character_reach_distance_bonus or 0,
      character_resource_reach_distance_bonus = character and character.character_resource_reach_distance_bonus or 0},
    force = {character_build_distance_bonus = force.character_build_distance_bonus,
      character_reach_distance_bonus = force.character_reach_distance_bonus,
      character_resource_reach_distance_bonus = force.character_resource_reach_distance_bonus},
    world_permissions = world_permissions,
    fixtures = fixtures,
    built = built,
  }
end

local function write_input(state)
  local behavior = storage.input.get_or_create_control_behavior()
  behavior.enabled = true
  while behavior.sections_count > 0 do behavior.remove_section(1) end
  local filters = {}
  for _, name in ipairs(SIGNALS) do
    filters[#filters + 1] = {value = {type = 'virtual', name = 'signal-' .. name, quality = 'normal'}, min = state[name]}
  end
  behavior.add_section().filters = filters
end

local function glyph(icon)
  if not icon then return ' ' end
  if icon.type ~= 'virtual' then return '?' end
  if icon.name == 'signal-minus' then return '-' end
  if icon.name == 'signal-dot' then return '.' end
  return string.match(icon.name, '^signal%-([0-9A-Z])$') or '?'
end

local function sample_display(run, t)
  local texts, icons, mask = {}, {}, 0
  for i, p in ipairs(storage.panels) do
    local text = p.display_panel_text or ''
    texts[i] = text == '' and ' ' or (#text == 1 and text or '?')
    icons[i] = glyph(p.display_panel_icon)
    if p.display_panel_always_show then mask = mask + 2 ^ (i - 1) end
  end
  local state = table.concat(texts) .. '|' .. table.concat(icons) .. '|' .. mask
  if state ~= run.last_display then
    run.display[#run.display + 1] = {t, table.concat(texts), table.concat(icons), mask}
    run.last_display = state
  end
end

local function bus_digits(id)
  local network = storage.port.get_circuit_network(id)
  local values = {}
  for i = 0, 8 do values[i + 1] = network and network.get_signal(DIGITS[i + 1]) or 0 end
  return table.concat(values, ',')
end

local function sample_bus(run, t)
  local green = bus_digits(defines.wire_connector_id.circuit_green)
  local red = bus_digits(defines.wire_connector_id.circuit_red)
  local state = green .. '|' .. red
  if state ~= run.last_bus then
    run.bus[#run.bus + 1] = {t, green, red}
    run.last_bus = state
  end
end

local function start_suite(name)
  local run = {suite = name, start = game.tick - storage.first_tick, ops = suites.build(name), index = 0,
    next_op = game.tick + 1, queue = {}, writes = {}, anchors = {}, display = {}, bus = {}}
  storage.runs[#storage.runs + 1] = run
  storage.run = run
end

local function queue_next_op(run)
  run.index = run.index + 1
  local op = run.ops[run.index]
  if not op then return false end
  for _, action in ipairs(op.actions) do
    run.queue[#run.queue + 1] = {tick = game.tick + action.tick, write = action.write}
  end
  for _, anchor in ipairs(op.anchors) do
    run.anchors[#run.anchors + 1] = {game.tick + anchor.tick - storage.first_tick, anchor.kind}
  end
  run.next_op = game.tick + op.length
  return true
end

local function step(run)
  local t = game.tick - storage.first_tick
  sample_display(run, t)
  sample_bus(run, t)
  if game.tick == run.next_op and not queue_next_op(run) then
    run.ops, run.queue, run.last_display, run.last_bus, run.next_op = nil, nil, nil, nil, nil
    run.finish = t
    storage.run = nil
    return
  end
  local kept, applied = {}, false
  for _, action in ipairs(run.queue) do
    if action.tick == game.tick then
      for name, value in pairs(action.write) do storage.state[name] = value end
      applied = true
    else
      kept[#kept + 1] = action
    end
  end
  run.queue = kept
  if applied then
    write_input(storage.state)
    local s = storage.state
    run.writes[#run.writes + 1] = {t, s.X, s.R, s.V, s.S}
  end
end

local function begin()
  storage.first_tick = game.tick
  if world.kind == 'inspect' then
    dst.write_trace(world.id, inspect(), input.source_sha256)
    storage.written = true
    return
  end
  dst.stop_rehearsal(true)
  local found = resolve()
  storage.input = assert(found.input, 'missing input combinator')
  storage.panels = panels(found)
  storage.port = assert(found.port, 'missing port pole')
  storage.state = {X = 0, R = 0, V = 0, S = 0}
  write_input(storage.state)
  storage.runs = {}
  storage.next = 1
end

local function payload()
  return {kind = 'suites', suites = storage.runs, first_tick = storage.first_tick, loaded_tick = storage.loaded_tick}
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)
script.on_event(defines.events.on_tick, function()
  if storage.written then return end
  if not storage.first_tick then
    begin()
    if storage.written then return end
  end
  if not storage.run then
    local name = world.suites[storage.next]
    if not name then
      dst.write_trace(world.id, payload(), input.source_sha256)
      storage.written = true
      return
    end
    storage.next = storage.next + 1
    start_suite(name)
  end
  step(storage.run)
  if not storage.written and game.tick - storage.first_tick >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted during ' .. tostring(storage.run and storage.run.suite),
      payload(), input.source_sha256)
    storage.written = true
  end
end)
