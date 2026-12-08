
local world = {}

local ids = defines.wire_connector_id
local function wire(a, b, id_a, id_b)
  a.get_wire_connector(id_a or ids.circuit_red, true).connect_to(b.get_wire_connector(id_b or id_a or ids.circuit_red, true), false, defines.wire_origin.script)
end

function world.set_ack(combinator, on)
  combinator.get_or_create_control_behavior().get_section(1).filters =
    on and {{value = {type = 'virtual', name = 'signal-R', quality = 'normal'}, min = 1}} or {}
end

function world.set_hold(combinator, on)
  combinator.get_or_create_control_behavior().get_section(1).filters =
    on and {{value = {type = 'virtual', name = 'signal-info', quality = 'normal'}, min = 1}} or {}
end

function world.ack_on(combinator)
  return #combinator.get_or_create_control_behavior().get_section(1).filters > 0
end

function world.set_gate(combinator, on)
  combinator.get_or_create_control_behavior().get_section(1).filters =
    on and {{value = {type = 'virtual', name = 'signal-G', quality = 'normal'}, min = 1}} or {}
end

local sensors = {bank = true, ammo = true, output = true, north = true, south = true, shed_switch = true, input = true}

function world.build(s)
  local f = {}
  local function put(key, name, x, y, direction, loader_type)
    local e = s.create_entity{name = name, position = {x, y}, direction = direction, force = 'player', type = loader_type}
    assert(e, 'cannot place ' .. key .. ' at ' .. x .. ',' .. y)
    e.minable = false
    e.destructible = false
    e.rotatable = false
    e.operable = sensors[key] == true or e.type == 'electric-pole'
    f[key] = e
    return e
  end
  local function isolate(e) e.get_wire_connector(ids.pole_copper, true).disconnect_all() end
  local function copper(a, b) a.get_wire_connector(ids.pole_copper, true).connect_to(b.get_wire_connector(ids.pole_copper, true)) end
  local function switch_side(e, side, pole)
    pole.get_wire_connector(ids.pole_copper, true).connect_to(e.get_wire_connector(ids['power_switch_' .. side .. '_copper'], true))
  end

  put('solar1', 'solar-panel', -26.5, -10.5)
  put('solar2', 'solar-panel', -23.5, -10.5)
  put('solar3', 'solar-panel', -20.5, -10.5)
  put('solar4', 'solar-panel', -26.5, -6.5)
  put('solar5', 'solar-panel', -23.5, -6.5)
  put('solar6', 'solar-panel', -20.5, -6.5)
  put('solarpole', 'medium-electric-pole', -23.5, -8.5)
  put('charge_switch', 'power-switch', -17, -9)
  put('bankpole', 'medium-electric-pole', -13.5, -8.5)
  put('bank', 'accumulator', -12, -5)
  put('load_switch', 'power-switch', -10, -9)
  put('loadpole', 'medium-electric-pole', -7.5, -8.5)
  put('radar', 'radar', -4.5, -10.5)
  put('radar2', 'radar', -7.5, -12.5)
  for _, key in ipairs{'solarpole', 'bankpole', 'loadpole'} do isolate(f[key]) end
  switch_side(f.charge_switch, 'left', f.solarpole)
  switch_side(f.charge_switch, 'right', f.bankpole)
  switch_side(f.load_switch, 'left', f.bankpole)
  switch_side(f.load_switch, 'right', f.loadpole)
  f.charge_switch.power_switch_state = false
  f.load_switch.power_switch_state = false
  f.bank.get_or_create_control_behavior().read_charge = true
  for index, spot in ipairs{{-24.5, 7.5}, {-21.5, 7.5}, {-18.5, 7.5}, {-24.5, 3.5}, {-18.5, 3.5}, {-21.5, 0.5}} do
    put('shed_solar' .. index, 'solar-panel', spot[1], spot[2])
  end
  put('shed_source', 'medium-electric-pole', -21.5, 9.5)
  put('shed_source2', 'medium-electric-pole', -21.5, 3.5)
  put('shed_switch', 'power-switch', -14, 11)
  put('shed_pole', 'medium-electric-pole', -21.5, 12.5)
  put('shed_radar', 'radar', -21.5, 16.5)
  for _, key in ipairs{'shed_source', 'shed_source2', 'shed_pole'} do isolate(f[key]) end
  copper(f.shed_source, f.shed_source2)
  switch_side(f.shed_switch, 'left', f.shed_source)
  switch_side(f.shed_switch, 'right', f.shed_pole)
  put('powerport', 'medium-electric-pole', -7.5, -1.5)
  isolate(f.powerport)
  wire(f.bank, f.powerport)
  put('ackport', 'medium-electric-pole', -3.5, -1.5)
  isolate(f.ackport)
  put('ack_source', 'constant-combinator', -5.5, -3.5)
  put('ack_buffer', 'arithmetic-combinator', -5.5, -1.5)
  f.ack_buffer.get_or_create_control_behavior().parameters = {
    first_signal = {type = 'virtual', name = 'signal-each'}, second_constant = 0, operation = '+',
    output_signal = {type = 'virtual', name = 'signal-each'}
  }
  wire(f.ack_source, f.ack_buffer, ids.circuit_red, ids.combinator_input_red)
  wire(f.ack_buffer, f.ackport, ids.combinator_output_red, ids.circuit_red)

  put('controlsolar1', 'solar-panel', 9.5, -2.5)
  put('controlsolar2', 'solar-panel', 13.5, -2.5)
  put('controlsolar3', 'solar-panel', 13.5, 1.5)
  put('controlsolar4', 'solar-panel', 17.5, -2.5)
  put('controlpole1', 'medium-electric-pole', 9.5, 1.5)
  put('controlpole2', 'medium-electric-pole', 2.5, 1.5)
  put('controlpole3', 'medium-electric-pole', -3.5, 2.5)
  put('controlpole4', 'medium-electric-pole', 15.5, -0.5)
  put('controlpole5', 'medium-electric-pole', 8.5, 6.5)
  put('controlpole6', 'medium-electric-pole', 14.5, 8.5)
  for index, spot in ipairs{{17.5, 1.5}, {21.5, -2.5}, {17.5, -6.5}, {21.5, -6.5}, {13.5, -6.5}, {9.5, -6.5}} do
    put('controlsolar' .. (index + 4), 'solar-panel', spot[1], spot[2])
  end
  put('controlpole7', 'medium-electric-pole', 19.5, -4.5)
  put('controlpole8', 'medium-electric-pole', 11.5, -4.5)
  for _, key in ipairs{'controlpole1', 'controlpole2', 'controlpole3', 'controlpole4', 'controlpole5', 'controlpole6', 'controlpole7', 'controlpole8'} do isolate(f[key]) end
  copper(f.controlpole4, f.controlpole7)
  copper(f.controlpole1, f.controlpole8)
  copper(f.controlpole1, f.controlpole2)
  copper(f.controlpole2, f.controlpole3)
  copper(f.controlpole1, f.controlpole4)
  copper(f.controlpole1, f.controlpole5)
  copper(f.controlpole5, f.controlpole6)

  local north, south, east, west = defines.direction.north, defines.direction.south, defines.direction.east, defines.direction.west
  put('ammo', 'steel-chest', -5.5, 4.5)
  put('ammo_depot', 'infinity-chest', -5.5, 2.5)
  put('ammo_in', 'fast-inserter', -5.5, 3.5, north)
  put('ammo_scrap', 'infinity-chest', -7.5, 4.5)
  put('ammo_out', 'fast-inserter', -6.5, 4.5, east)
  put('turret', 'gun-turret', -3, 5)
  put('feed', 'inserter', -4.5, 4.5, west)
  put('ammo_gate_in', 'constant-combinator', -4.5, 2.5)
  put('ammo_gate_out', 'constant-combinator', -7.5, 3.5)
  wire(f.ammo_gate_in, f.ammo_in)
  wire(f.ammo_gate_out, f.ammo_out)

  put('output', 'steel-chest', 7.5, 4.5)
  put('gear_depot', 'infinity-chest', 7.5, -0.5)
  put('gear_in1', 'express-loader', 7.5, 1, south, 'output')
  put('gear_in2', 'express-loader', 7.5, 3, south, 'input')
  put('gear_out1', 'express-loader', 6, 4.5, west, 'output')
  put('gear_out2', 'express-loader', 4, 4.5, west, 'input')
  put('gear_scrap', 'infinity-chest', 2.5, 4.5)
  put('gear_fine_scrap', 'infinity-chest', 9.5, 4.5)
  put('gear_fine_out', 'fast-inserter', 8.5, 4.5, west)
  put('gear_fine_depot', 'infinity-chest', 7.5, 6.5)
  put('gear_fine_in', 'fast-inserter', 7.5, 5.5, south)
  put('gear_gate_in', 'constant-combinator', 8.5, 1.5)
  put('gear_gate_out', 'constant-combinator', 5.5, 3.5)
  put('gear_fine_gate_in', 'constant-combinator', 6.5, 5.5)
  put('gear_fine_gate_out', 'constant-combinator', 8.5, 3.5)
  wire(f.gear_gate_in, f.gear_in1)
  wire(f.gear_gate_out, f.gear_out1)
  wire(f.gear_fine_gate_in, f.gear_fine_in)
  wire(f.gear_fine_gate_out, f.gear_fine_out)

  for _, key in ipairs{'gear_in1', 'gear_out1'} do
    local control = f[key].get_or_create_control_behavior()
    control.circuit_enable_disable = true
    control.circuit_condition = {first_signal = {type = 'virtual', name = 'signal-G'}, comparator = '>', constant = 0}
  end
  for _, key in ipairs{'ammo_in', 'ammo_out', 'gear_fine_in', 'gear_fine_out'} do
    local control = f[key].get_or_create_control_behavior()
    control.circuit_enable_disable = true
    control.circuit_condition = {first_signal = {type = 'virtual', name = 'signal-G'}, comparator = '>', constant = 0}
  end
  f.ammo_depot.set_infinity_container_filter(1, {name = 'firearm-magazine', count = 4800, mode = 'at-least', quality = 'normal'})
  f.gear_depot.set_infinity_container_filter(1, {name = 'iron-gear-wheel', count = 4800, mode = 'at-least', quality = 'normal'})
  f.gear_fine_depot.set_infinity_container_filter(1, {name = 'iron-gear-wheel', count = 4800, mode = 'at-least', quality = 'normal'})
  for _, key in ipairs{'ammo_scrap', 'gear_scrap', 'gear_fine_scrap'} do f[key].remove_unfiltered_items = true end
  f.ammo.insert{name = 'firearm-magazine', count = 25}
  f.output.insert{name = 'iron-gear-wheel', count = 100}

  put('assembly', 'assembling-machine-2', 13.5, 5.5)
  f.assembly.set_recipe('iron-gear-wheel')
  put('unload', 'inserter', 11.5, 5.5, east)
  put('factory_output', 'infinity-chest', 10.5, 5.5)
  f.factory_output.remove_unfiltered_items = true
  put('input', 'inserter', 15.5, 5.5, east)
  put('raw', 'infinity-chest', 16.5, 5.5)
  f.raw.set_infinity_container_filter(1, {name = 'iron-plate', count = 400, mode = 'at-least', quality = 'normal'})

  for y = -24, 24, 2 do put('rail' .. y, 'straight-rail', 0, y, defines.direction.north) end
  put('north', 'train-stop', 2, -18, defines.direction.north)
  f.north.backer_name = 'North works'
  put('south', 'train-stop', -2, 18, defines.direction.south)
  f.south.backer_name = 'South works'
  local stop = f.north.get_or_create_control_behavior()
  stop.read_stopped_train = true
  stop.stopped_train_signal = {type = 'virtual', name = 'signal-T'}
  put('relay', 'medium-electric-pole', 3.5, -11.5)
  put('middle', 'medium-electric-pole', 3.5, -5.5)
  put('trainport', 'medium-electric-pole', 3.5, -1.5)
  for _, key in ipairs{'relay', 'middle', 'trainport'} do isolate(f[key]) end
  wire(f.north, f.relay)
  wire(f.relay, f.middle)
  wire(f.middle, f.trainport)
  put('hold_source', 'constant-combinator', 4.5, -17.5)
  stop.send_to_train = true
  wire(f.hold_source, f.north, ids.circuit_green)
  put('loco', 'locomotive', 0, -7, defines.direction.north)
  put('back', 'locomotive', 0, 0, defines.direction.south)
  f.loco.insert{name = 'rocket-fuel', count = 150}
  f.back.insert{name = 'rocket-fuel', count = 150}
  f.loco.train.schedule = {current = 1, records = {
    {station = 'North works', wait_conditions = {{type = 'time', compare_type = 'and', ticks = 120},
      {type = 'circuit', compare_type = 'and', condition = {first_signal = {type = 'virtual', name = 'signal-info'}, comparator = '=', constant = 0}}}},
    {station = 'South works', wait_conditions = {{type = 'time', compare_type = 'and', ticks = 120}}}
  }}
  f.loco.train.manual_mode = false

  return f
end

return world
