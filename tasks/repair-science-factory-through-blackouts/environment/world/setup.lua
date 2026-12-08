local surface = game.surfaces[1]
surface.request_to_generate_chunks({0, 0}, 3)
surface.force_generate_chunk_requests()
for _, entity in pairs(surface.find_entities_filtered{area={{-40,-30},{64,30}}}) do
  if entity.type ~= "character" then entity.destroy() end
end
local tiles = {}
for x=-40,63 do
  for y=-30,29 do tiles[#tiles+1] = {name="refined-concrete",position={x,y}} end
end
surface.set_tiles(tiles)
surface.always_day = false
surface.freeze_daytime = true
surface.daytime = 0
surface.peaceful_mode = true
game.forces.player.research_all_technologies()
local player = game.players[1]
player.teleport({-7,2},surface)
player.clear_items_inside()
player.zoom = 0.65
storage.plant = {}
storage.supplies = {}
local north, east, south, west = defines.direction.north, defines.direction.east, defines.direction.south, defines.direction.west
local function place(name,x,y,direction,recipe,underground_type)
  local entity = assert(surface.create_entity{name=name,position={x,y},direction=direction or north,force="player",type=underground_type}, name)
  entity.minable = false
  entity.destructible = false
  entity.rotatable = false
  if recipe then entity.set_recipe(recipe) end
  storage.plant[#storage.plant+1] = {entity=entity,unit_number=entity.unit_number,name=name,position=entity.position,direction=entity.direction,recipe=recipe}
  return entity
end
local function chest(x,y,item,count)
  local entity = place("steel-chest",x,y)
  if item then
    entity.insert{name=item,count=count}
    storage.supplies[entity.unit_number] = item
  end
  return entity
end
local function belt(x,y,direction)
  return place("transport-belt",x,y,direction)
end
storage.feed = chest(-17,-8,"iron-plate",4000)
storage.primary_iron = place("inserter",-16,-8,west)
storage.gears = place("assembling-machine-1",-14,-8,nil,"iron-gear-wheel")
place("inserter",-12,-8,west)
belt(-11,-8,east)
belt(-10,-8,east)
storage.gear_splitter = place("splitter",-9,-7.5,east)
belt(-8,-8,east)
place("inserter",-7,-8,west)
storage.belts = place("assembling-machine-1",-5,-8,nil,"transport-belt")
chest(-5,-11,"iron-plate",2000)
place("inserter",-5,-10,north)
place("inserter",-3,-8,west)
for x=-2,7 do belt(x,-8,east) end
belt(8,-8,south)
for y=-7,-2 do belt(8,y,south) end
storage.transfer = place("inserter",8,-1,north)
storage.transfer.set_filter(1,"electronic-circuit")
storage.transfer.use_filters = true
storage.transfer.inserter_filter_mode = "whitelist"
belt(-8,-7,south)
for y=-6,-3 do belt(-8,y,south) end
storage.gear_underground_input = place("underground-belt",-8,-2,south,nil,"input")
storage.gear_underground = place("underground-belt",-8,3,south,nil,"output")
storage.gear_underground_input.rotatable = true
storage.gear_underground.rotatable = true
for x=-8,1 do belt(x,4,east) end
place("inserter",1,3,south)

storage.copper_feed = chest(-21,0,"copper-plate",3000)
storage.primary_copper = place("inserter",-21,-1,south)
belt(-21,-2,north)
belt(-21,-3,north)
storage.diverter = place("splitter",-20.5,-4,north)
storage.diverter.splitter_filter = "copper-plate"
storage.diverter.splitter_output_priority = "left"
belt(-21,-5,north)
place("fast-inserter",-21,-6,south)
storage.reserve = chest(-21,-7)
for x=-20,-19 do belt(x,-5,east) end
belt(-18,-5,south)
for y=-4,0 do belt(-18,y,south) end
belt(-18,1,east)
belt(-17,1,east)
place("inserter",-16,1,west)
storage.cable = place("assembling-machine-1",-14,1,nil,"copper-cable")
storage.cable_transfer = place("inserter",-12,1,west)
storage.cable_transfer.use_filters = true
storage.cable_transfer.inserter_filter_mode = "blacklist"
storage.cable_transfer.set_filter(1,"copper-cable")
storage.circuits = place("assembling-machine-1",-10,1,nil,"electronic-circuit")
chest(-10,-2,"iron-plate",2000)
place("inserter",-10,-1,north)
place("inserter",-8,1,west)
for x=-7,-2 do belt(x,1,east) end
place("inserter",-1,1,west)
storage.inserters = place("assembling-machine-1",1,1,nil,"burner-inserter")
chest(1,-2,"iron-plate",2000)
place("inserter",1,-1,north)
place("inserter",3,1,west)
belt(4,1,east)
belt(5,1,east)
place("inserter",6,1,west)
storage.product = place("assembling-machine-2",8,1,nil,"logistic-science-pack")
place("fast-inserter",10,1,west)
storage.output = chest(11,1)

chest(-13,12,"iron-plate",2000)
place("inserter",-12,12,west)
place("assembling-machine-1",-10,12,nil,"iron-gear-wheel")
place("inserter",-8,12,west)
storage.red = place("assembling-machine-1",-6,12,nil,"automation-science-pack")
chest(-6,9,"copper-plate",2000)
place("inserter",-6,10,north)
storage.red_transfer = place("fast-inserter",-4,12,west)
storage.red_output = chest(-3,12)
place("substation",-12,-4)
place("substation",4,-4)
place("substation",-8,8)
place("substation",20,-4)
for y=-12,-3,3 do place("solar-panel",16,y) end
local solar_grid = place("substation",36,-4)
for x=31,40,3 do
  for y=-12,3,3 do place("solar-panel",x,y) end
end
for _, connection in pairs(solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper).connections) do
  solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_from(connection.target)
end
storage.power_switch = place("power-switch",28,-4)
local plant_grid = surface.find_entity("substation",{20,-4})
plant_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(storage.power_switch.get_wire_connector(defines.wire_connector_id.power_switch_left_copper,true))
solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(storage.power_switch.get_wire_connector(defines.wire_connector_id.power_switch_right_copper,true))
local power_signal = place("constant-combinator",28,-7)
power_signal.get_wire_connector(defines.wire_connector_id.circuit_red,true).connect_to(storage.power_switch.get_wire_connector(defines.wire_connector_id.circuit_red,true))
storage.power_switch.get_or_create_control_behavior().circuit_condition = {first_signal={type="virtual",name="signal-S"},comparator="<",constant=0}
storage.power_switch.get_control_behavior().circuit_enable_disable = true
solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_from(storage.power_switch.get_wire_connector(defines.wire_connector_id.power_switch_right_copper))
solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(plant_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true))
power_signal.destroy()
table.remove(storage.plant)
storage.accumulator = place("accumulator",23,-9)
storage.accumulator.energy = 5000000
storage.accumulator.get_or_create_control_behavior().output_signal = {type="virtual",name="signal-A"}
place("accumulator",23,-12).energy = 5000000
storage.latch = place("decider-combinator",25,-7,east)
local input = storage.latch.get_wire_connector(defines.wire_connector_id.combinator_input_red,true)
local output = storage.latch.get_wire_connector(defines.wire_connector_id.combinator_output_red,true)
storage.accumulator.get_wire_connector(defines.wire_connector_id.circuit_green,true).connect_to(storage.latch.get_wire_connector(defines.wire_connector_id.combinator_input_green,true))
output.connect_to(input)
output.connect_to(storage.power_switch.get_wire_connector(defines.wire_connector_id.circuit_red,true))
storage.latch.get_or_create_control_behavior().parameters = {
  conditions={
    {first_signal={type="virtual",name="signal-A"},comparator=">",constant=80},
    {first_signal={type="virtual",name="signal-S"},comparator=">",constant=0,compare_type="or"},
    {first_signal={type="virtual",name="signal-A"},comparator="<",constant=75,compare_type="and"}
  },
  outputs={{signal={type="virtual",name="signal-S"},copy_count_from_input=false,constant=1}}
}
storage.boiler = place("boiler",48.5,-4)
storage.water = place("storage-tank",54.5,-3.5)
storage.water.fluidbox[1] = {name="water",amount=25000}
place("pipe",52.5,-3.5)
place("pipe",52.5,-4.5)
storage.water_pump = place("pump",50.5,-3.5,west)
storage.water_pump.rotatable = true
place("pipe",48.5,-5.5)
place("pipe",48.5,-6.5)
storage.engine = place("steam-engine",48.5,-9.5)
storage.bunker_stock = 27
storage.receiving_stock = 112
storage.coal = chest(48.5,-1.5,"coal",storage.bunker_stock)
storage.coal_feed = chest(48.5,0.5,"coal",storage.receiving_stock)
storage.coal_refill = place("inserter",48.5,-0.5,south)
storage.coal.get_wire_connector(defines.wire_connector_id.circuit_green,true).connect_to(storage.coal_refill.get_wire_connector(defines.wire_connector_id.circuit_green,true))
storage.coal_refill.get_or_create_control_behavior().circuit_enable_disable = true
storage.coal_refill.get_control_behavior().circuit_condition = {first_signal={type="item",name="coal"},comparator=">",constant=40}
storage.fuel_transfer = place("burner-inserter",48.5,-2.5,south)
storage.fuel_transfer.burner.inventory.insert{name="coal",count=5}
storage.fuel_transfer.use_filters = true
storage.fuel_transfer.inserter_filter_mode = "blacklist"
storage.fuel_transfer.set_filter(1,"coal")
local steam_grid = place("substation",44,-14)
for _, connection in pairs(steam_grid.get_wire_connector(defines.wire_connector_id.pole_copper).connections) do
  steam_grid.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_from(connection.target)
end
local steam_relay = place("big-electric-pole",28,-8)
steam_relay.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_all()
assert(steam_relay.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(storage.power_switch.get_wire_connector(defines.wire_connector_id.power_switch_right_copper,true)))
assert(steam_relay.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(steam_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true)))
local pump_grid = place("substation",53,4)
pump_grid.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_all()
local pump_relay = place("big-electric-pole",36,8)
pump_relay.get_wire_connector(defines.wire_connector_id.pole_copper).disconnect_all()
assert(pump_relay.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(solar_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true)))
assert(pump_relay.get_wire_connector(defines.wire_connector_id.pole_copper,true).connect_to(pump_grid.get_wire_connector(defines.wire_connector_id.pole_copper,true)))
local pulse = {type="virtual",name="signal-T"}
local drive = place("constant-combinator",56.5,6.5)
drive.get_or_create_control_behavior().get_section(1).set_slot(1,{
  value={type="virtual",name=pulse.name,quality="normal",comparator="="},min=1
})
local oscillator = place("decider-combinator",58,6.5,east)
local pulse_input = oscillator.get_wire_connector(defines.wire_connector_id.combinator_input_red,true)
assert(drive.get_wire_connector(defines.wire_connector_id.circuit_red,true).connect_to(pulse_input))
assert(oscillator.get_wire_connector(defines.wire_connector_id.combinator_output_red,true).connect_to(pulse_input))
oscillator.get_or_create_control_behavior().parameters = {
  conditions={{first_signal=pulse,comparator="<",constant=400}},
  outputs={{signal=pulse,copy_count_from_input=true}}
}
storage.smelter_gate = place("decider-combinator",56,5.5,east)
assert(oscillator.get_wire_connector(defines.wire_connector_id.combinator_output_green,true).connect_to(storage.smelter_gate.get_wire_connector(defines.wire_connector_id.combinator_input_green,true)))
local smelting = {type="virtual",name="signal-G"}
storage.smelter_gate.get_or_create_control_behavior().parameters = {
  conditions={{first_signal=pulse,comparator="≥",constant=0}},
  outputs={{signal=smelting,copy_count_from_input=false,constant=1}}
}
local smelting_wire = storage.smelter_gate.get_wire_connector(defines.wire_connector_id.combinator_output_red,true)
local coal_export = place("inserter",49.5,-1.5,west)
storage.coal_export = coal_export
coal_export.inserter_stack_size_override = 1
local coal_control = coal_export.get_or_create_control_behavior()
coal_control.circuit_enable_disable = true
coal_control.circuit_condition = {first_signal={type="item",name="coal"},comparator="<",constant=5}
local smelter_fuel_belt = belt(50.5,-1.5,east)
for x=51,60 do belt(x+.5,-1.5,east) end
local belt_sensor = smelter_fuel_belt.get_or_create_control_behavior()
belt_sensor.read_contents = true
belt_sensor.read_contents_mode = defines.control_behavior.transport_belt.content_read_mode.entire_belt_hold
assert(smelter_fuel_belt.get_wire_connector(defines.wire_connector_id.circuit_green,true).connect_to(coal_export.get_wire_connector(defines.wire_connector_id.circuit_green,true)))
storage.smelter_dispatch = {}
for _, x in ipairs({61,58,55,51}) do
  place("steel-furnace",x,1)
  local fuel = place("inserter",x-.5,-.5,north)
  fuel.set_filter(1,"coal")
  fuel.use_filters = true
  local ore = place("inserter",x-.5,2.5,south)
  ore.inserter_stack_size_override = 1
  ore.set_filter(1,"iron-ore")
  ore.use_filters = true
  chest(x-.5,3.5,"iron-ore",1600)
  place("inserter",x+.5,2.5,north)
  local dispatch = chest(x+.5,3.5)
  storage.smelter_dispatch[#storage.smelter_dispatch+1] = dispatch
  local connector = ore.get_wire_connector(defines.wire_connector_id.circuit_red,true)
  assert(smelting_wire.connect_to(connector))
  smelting_wire = connector
  local control = ore.get_or_create_control_behavior()
  control.circuit_enable_disable = true
  control.circuit_condition = {first_signal=smelting,comparator=">",constant=0}
end
storage.red_transfer.use_filters = true
storage.red_transfer.set_filter(1,"logistic-science-pack")
storage.red_transfer.inserter_filter_mode = "whitelist"
chest(-13,22,"iron-plate",3000)
place("inserter",-12,22,west)
storage.yellow_gears = place("assembling-machine-1",-10,22,nil,"iron-gear-wheel")
place("inserter",-8,22,west)
storage.yellow = place("assembling-machine-2",-6,22,nil,"iron-stick")
chest(-6,19,"copper-plate",3000)
place("inserter",-6,20,north)
place("inserter",-4,22,west)
storage.yellow_belt = belt(-3,22,east)
storage.yellow_belt.rotatable = true
belt(-2,22,east)
place("fast-inserter",-1,22,west)
storage.yellow_output = chest(0,22)
place("substation",-8,22)
storage.shift = {started_at=game.tick,phase="normal",supplying=true}
rendering.draw_text{text="Backup reserve A / steam request S",surface=surface,target={27,-11},color={1,1,1},scale=.8}
rendering.draw_text{text="Auxiliary red dispatch",surface=surface,target={-6,25},color={1,1,1},scale=.8}
for _, row in ipairs({
  {"Iron receiving",-17,-10},{"Gears",-14,-11},{"Belts",-5,-13},
  {"Copper receiving",-23,2},{"Reserve",-23,-9},
  {"Cable",-14,4},{"Circuits",-10,6},{"Inserters",1,6},
  {"Green dispatch",10,5},{"Red dispatch",-6,15},
  {"Shared bunker",46.5,-1.5},{"Coal receiving",48.5,2},{"Smelter control T / G",56,7.5}
}) do
  rendering.draw_text{text=row[1],surface=surface,target={row[2],row[3]},color={1,1,1},alignment="center",scale=0.8}
end
for _, original in ipairs(storage.plant) do
  local entity = original.entity
  original.active = entity.active
  if entity.type == "underground-belt" then original.underground_type = entity.belt_to_ground_type end
  if entity.type == "accumulator" then original.output_signal = entity.get_or_create_control_behavior().output_signal end
  if entity.type == "decider-combinator" then original.parameters = entity.get_control_behavior().parameters end
  if entity.type == "pump" then original.pump_condition = entity.get_or_create_control_behavior().circuit_condition end
  if entity.type == "power-switch" then
    original.power_condition = entity.get_control_behavior().circuit_condition
    original.power_circuit_enabled = entity.get_control_behavior().circuit_enable_disable
    original.power_logistic_condition = entity.get_control_behavior().logistic_condition
  end
  if entity.type == "constant-combinator" then
    local control = entity.get_control_behavior()
    original.enabled = control.enabled
    original.sections = {}
    for i=1,control.sections_count do
      local section = control.get_section(i)
      original.sections[i] = {active=section.active,group=section.group,multiplier=section.multiplier,filters=section.filters}
    end
  end
  original.wires = {}
  for id, connector in pairs(entity.get_wire_connectors(false)) do
    for _, connection in pairs(connector.connections) do
      original.wires[#original.wires+1] = id..":"..connection.target.owner.unit_number..":"..connection.target.wire_connector_id
    end
  end
  table.sort(original.wires)
  original.wires = table.concat(original.wires,";")
  if entity.type == "container" then original.bar = entity.get_inventory(defines.inventory.chest).get_bar() end
  if entity.type == "inserter" then
    local control = entity.get_control_behavior()
    original.inserter_circuit_enabled = control and control.circuit_enable_disable
    original.stack_override = entity.inserter_stack_size_override
    original.filter_mode = entity.inserter_filter_mode
    original.use_filters = entity.use_filters
    original.filters = {}
    for i=1,entity.filter_slot_count do original.filters[i] = entity.get_filter(i) or false end
  elseif entity.type == "splitter" then
    original.input_priority = entity.splitter_input_priority
    original.output_priority = entity.splitter_output_priority
    original.filter = entity.splitter_filter
  end
end
assert(storage.gear_underground.rotate())
storage.water_pump.direction = east
storage.yellow_belt.direction = west
storage.started_at = game.tick
player.print("Maintenance: green dispatch is stalled. Inspect the plant and restore its scheduled output without collateral work.")

do
  assert(script.active_mods.base == '2.0.77')
  local denied = {
    'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item', 'import_blueprint', 'import_blueprints_filtered',
    'open_blueprint_library_gui', 'open_blueprint_record', 'grab_blueprint_record',
    'drop_blueprint_record','delete_blueprint_record','delete_blueprint_library', 'reassign_blueprint', 'copy_opened_blueprint',
    'copy_large_opened_blueprint', 'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards',
    'add_permission_group', 'delete_permission_group', 'edit_permission_group',
    'import_permissions_string', 'admin_action', 'toggle_map_editor', 'map_editor_action'
  }
  local allowed = {
    'copy', 'activate_paste', 'setup_blueprint',
    'setup_single_blueprint_record', 'open_mod_item', 'open_parent_of_opened_item',
    'copy_opened_item', 'copy_large_opened_item'
  }
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do existing.set_allows_action(assert(defines.input_action[name], name), false) end
    for _, name in pairs(allowed) do existing.set_allows_action(assert(defines.input_action[name], name), true) end
  end
  for _, current in pairs(game.players) do
    assert(current.controller_type == defines.controllers.character, 'task player must be a normal character')
    assert(current.character and current.character.valid, 'task player must have a valid character')
    if current.index == 1 then storage.character_unit = current.character.unit_number end
    current.admin = false
    current.opened = nil
    group.add_player(current)
  end
end
