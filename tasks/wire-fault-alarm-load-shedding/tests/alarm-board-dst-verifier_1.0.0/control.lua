local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local FIXTURES = {
  bank = {'accumulator', -12, -5},
  ammo = {'steel-chest', -5.5, 4.5}, output = {'steel-chest', 7.5, 4.5}, ack_buffer = {'arithmetic-combinator', -5.5, -1.5},
  assembly = {'assembling-machine-2', 13.5, 5.5}, shed_switch = {'power-switch', -14, 11}, input = {'inserter', 15.5, 5.5},
  controlpole1 = {'medium-electric-pole', 9.5, 1.5},
  ammo_gate_in = {'constant-combinator', -4.5, 2.5}, ammo_gate_out = {'constant-combinator', -7.5, 3.5},
  gear_gate_in = {'constant-combinator', 8.5, 1.5}, gear_gate_out = {'constant-combinator', 5.5, 3.5},
  gear_fine_gate_in = {'constant-combinator', 6.5, 5.5}, gear_fine_gate_out = {'constant-combinator', 8.5, 3.5},
  ack_source = {'constant-combinator', -5.5, -3.5}, hold_source = {'constant-combinator', 4.5, -17.5},
  ammo_in = {'fast-inserter', -5.5, 3.5}, ammo_out = {'fast-inserter', -6.5, 4.5}, feed = {'inserter', -4.5, 4.5},
  gear_fine_in = {'fast-inserter', 7.5, 5.5}, gear_fine_out = {'fast-inserter', 8.5, 4.5}, unload = {'inserter', 11.5, 5.5},
  gear_in1 = {'express-loader', 7.5, 1}, gear_in2 = {'express-loader', 7.5, 3}, gear_out1 = {'express-loader', 6, 4.5},
  gear_out2 = {'express-loader', 4, 4.5}, charge_switch = {'power-switch', -17, -9}, load_switch = {'power-switch', -10, -9},
}
local SEALED = {'ammo_gate_in', 'ammo_gate_out', 'gear_gate_in', 'gear_gate_out', 'gear_fine_gate_in', 'gear_fine_gate_out',
  'ack_source', 'hold_source', 'ammo_in', 'ammo_out', 'feed', 'gear_fine_in', 'gear_fine_out', 'unload',
  'gear_in1', 'gear_in2', 'gear_out1', 'gear_out2', 'charge_switch', 'load_switch', 'north', 'south'}
local SEALED_SET = {}
for _, key in ipairs(SEALED) do SEALED_SET[key] = true end
local DENIED = {
  'import_blueprint_string', 'import_blueprint', 'import_blueprints_filtered', 'open_blueprint_library_gui',
  'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record', 'delete_blueprint_record',
  'delete_blueprint_library', 'reassign_blueprint', 'copy_opened_blueprint', 'copy_large_opened_blueprint',
  'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards', 'add_permission_group', 'delete_permission_group',
  'edit_permission_group', 'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action'
}
local SKIP_TYPES = {['character'] = true, ['character-corpse'] = true, ['entity-ghost'] = true, ['tile-ghost'] = true,
  ['item-entity'] = true, ['deconstructible-tile-proxy'] = true}
local INFO = {type = 'virtual', name = 'signal-info'}
local RSIG = {type = 'virtual', name = 'signal-R'}

local function yard(e) return e and e.valid and e.force.name == 'player' and not e.minable end

local function resolve()
  local s = game.surfaces[1]
  local f, missing = {}, {}
  for key, spec in pairs(FIXTURES) do
    local e = s.find_entity(spec[1], {spec[2], spec[3]})
    if yard(e) then f[key] = e end
  end
  for _, e in pairs(s.find_entities_filtered{name = 'train-stop'}) do
    if yard(e) then f[e.position.y < 0 and 'north' or 'south'] = e end
  end
  for _, e in pairs(s.find_entities_filtered{name = 'locomotive'}) do
    if yard(e) then f.loco = e end
  end
  for _, key in ipairs(SEALED) do if not f[key] then missing[#missing + 1] = key end end
  for key in pairs(FIXTURES) do if not f[key] and not SEALED_SET[key] then missing[#missing + 1] = key end end
  if not f.loco then missing[#missing + 1] = 'loco' end
  table.sort(missing)
  return f, missing
end

local function inspect()
  local f, missing = resolve()
  local s = game.surfaces[1]
  local built, panels = {}, {}
  for _, e in pairs(s.find_entities_filtered{force = 'player'}) do
    if e.minable and not SKIP_TYPES[e.type] then built[e.name] = (built[e.name] or 0) + 1 end
    if e.name == 'display-panel' and e.minable then
      local texts = {}
      for _, m in ipairs(e.get_or_create_control_behavior().messages or {}) do texts[#texts + 1] = m.text or '' end
      panels[#panels + 1] = {unit = e.unit_number, x = e.position.x, y = e.position.y, texts = texts}
    end
  end
  local foreign = {}
  for _, key in ipairs(SEALED) do
    for _, id in ipairs{defines.wire_connector_id.circuit_red, defines.wire_connector_id.circuit_green} do
      local connector = f[key] and f[key].get_wire_connector(id, false)
      for _, c in ipairs(connector and connector.connections or {}) do
        if c.target.owner.minable then foreign[#foreign + 1] = key end
      end
    end
  end
  local schedule
  if f.loco then
    local raw = f.loco.train.schedule
    schedule = {carriages = #f.loco.train.carriages, records = {}}
    for _, record in ipairs(raw and raw.records or {}) do
      local waits = {}
      for _, w in ipairs(record.wait_conditions or {}) do
        waits[#waits + 1] = {type = w.type, ticks = w.ticks, signal = w.condition and w.condition.first_signal and w.condition.first_signal.name,
          comparator = w.condition and w.condition.comparator, constant = w.condition and w.condition.constant}
      end
      schedule.records[#schedule.records + 1] = {station = record.station, waits = waits}
    end
  end
  local red = f.north and f.north.get_circuit_network(defines.wire_connector_id.circuit_red)
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    dst_world = dst.has_world_hook('start_shift') and dst.has_world_hook('reset_shift'),
    world_inspect = dst.world_inspect(false),
    profiles = remote.call('alarm_shift', 'profiles'),
    actor = dst.actor_audit{expected_seats = 1, denied_actions = DENIED},
    missing_fixtures = missing, built = built, panels = panels, foreign_wires = foreign, schedule = schedule,
    stop_names = {north = f.north and f.north.backer_name, south = f.south and f.south.backer_name},
    bank_network = f.bank and f.bank.electric_network_id, control_network = f.controlpole1 and f.controlpole1.electric_network_id,
    info_on_sensor = red and red.get_signal(INFO) or 0,
  }
end

local function edge(list, e, value)
  local last = list[#list]
  if not last or last[2] ~= value then list[#list + 1] = {e, value} end
end

local function panel_state(p)
  local icon = p.display_panel_icon
  return (p.display_panel_text or '') .. '|' .. (icon and ((icon.type or 'item') .. ':' .. icon.name) or '')
end

local function sample(event)
  local run = storage.run
  if not run or event.profile ~= run.profile or run.finished then return end
  local f, e = storage.f, event.elapsed
  local red = f.north.get_circuit_network(defines.wire_connector_id.circuit_red)
  local i = run.inputs
  edge(i.A, e, math.floor(f.bank.energy / 50000 + 0.5))
  edge(i.T, e, f.north.get_stopped_train() ~= nil)
  edge(i.M, e, f.ammo.get_item_count('firearm-magazine'))
  edge(i.G, e, f.output.get_item_count('iron-gear-wheel'))
  edge(i.R, e, (f.ack_buffer.get_control_behavior().get_signal_last_tick(RSIG) or 0) > 0)
  edge(i.made, e, f.assembly.products_finished)
  edge(i.info, e, red and red.get_signal(INFO) or 0)
  for unit, p in pairs(storage.panels) do edge(run.panels[unit], e, panel_state(p)) end
  edge(run.shed_closed, e, f.shed_switch.power_switch_state)
  edge(run.input_disabled, e, f.input.status == defines.entity_status.disabled_by_control_behavior)
  run.last_e = e
  if event.finished then
    run.finished = true
    run.finished_tick = game.tick
  end
end

local function start_profile(name)
  local panels = {}
  for unit in pairs(storage.panels) do panels[tostring(unit)] = {} end
  local run = {profile = name, start_tick = game.tick, panels = panels, shed_closed = {}, input_disabled = {},
    inputs = {A = {}, T = {}, M = {}, G = {}, R = {}, made = {}, info = {}}}
  if dst.has_world_hook('start_shift') then
    dst.stop_rehearsal(true)
    dst.reset_shift({}, true)
    dst.start_shift({profile = name, fast_reset = true}, true)
    run.reset_path = 'dst_world'
  else
    assert(not world.require_world_hook, 'world lacks the dst_world reset hooks')
    remote.call('alarm_shift', 'start', name)
    run.reset_path = 'alarm_shift_fallback'
  end
  storage.runs[#storage.runs + 1] = run
  storage.run = run
end

local function begin()
  storage.first_tick = game.tick
  if world.kind == 'inspect' then
    dst.write_trace(world.id, inspect(), input.source_sha256)
    storage.written = true
    return
  end
  local f, missing = resolve()
  assert(#missing == 0, 'missing fixtures: ' .. table.concat(missing, ','))
  storage.f = f
  storage.panels = {}
  for _, p in pairs(game.surfaces[1].find_entities_filtered{name = 'display-panel', force = 'player'}) do
    if p.minable then storage.panels[tostring(p.unit_number)] = p end
  end
  storage.runs = {}
  storage.next = 1
  script.on_event(remote.call('alarm_shift', 'shift_event'), sample)
end

local function payload()
  return {kind = 'profiles', profiles = storage.runs, first_tick = storage.first_tick, loaded_tick = storage.loaded_tick}
end

local function tick()
  if storage.written then return end
  if not storage.first_tick then begin() if storage.written then return end end
  if (not storage.run or storage.run.finished) then
    local name = world.profiles[storage.next]
    if name then
      storage.next = storage.next + 1
      start_profile(name)
    else
      dst.write_trace(world.id, payload(), input.source_sha256)
      storage.written = true
      return
    end
  end
  if game.tick - storage.first_tick >= input.ticks - 1 then
    dst.write_incomplete_trace(world.id, 'tick budget exhausted during ' .. storage.run.profile, payload(), input.source_sha256)
    storage.written = true
  end
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_configuration_changed(function() storage.loaded_tick = storage.loaded_tick or game.tick end)
script.on_event(defines.events.on_tick, tick)
