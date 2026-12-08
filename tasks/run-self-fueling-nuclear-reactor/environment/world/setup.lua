local surface = game.surfaces[1]
local player = assert(game.get_player(1))
assert(not storage.breeder, "breeder grid has already been set up")
local force = player.force
if player.controller_type == defines.controllers.cutscene then player.exit_cutscene() end
surface.request_to_generate_chunks({0,0},3)
surface.force_generate_chunk_requests()
for _, entity in pairs(surface.find_entities_filtered{area={{-64,-64},{64,64}}}) do
  if entity.type ~= "character" then entity.destroy() end
end
local tiles = {}
for x=-52,51 do
  for y=-38,49 do
    local tile = "stone-path"
    if x>=-15 and x<16 and y>=-15 and y<22 then
      tile = (y>=-4 and y<2) and "hazard-concrete-left" or "refined-concrete"
    end
    tiles[#tiles+1] = {name=tile,position={x,y}}
  end
end
surface.set_tiles(tiles)
surface.always_day = true
surface.peaceful_mode = true
game.map_settings.pollution.enabled = false
game.forces.enemy.kill_all_units()
force.research_all_technologies()
player.clear_items_inside()
player.force.character_build_distance_bonus = 45
player.force.character_reach_distance_bonus = 45
player.teleport({0.5,3.5})
player.zoom = 0.55
player.admin = false
local permissions = game.permissions.create_group("breeder-engineer")
local denied = {
  "craft", "start_research", "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
  "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
  "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
  "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
  "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
  "toggle_map_editor", "map_editor_action", "build_terrain",
}
local export_denied = {
  "export_blueprint", "alternative_copy", "select_blueprint_entities",
  "alt_select_blueprint_entities", "open_item",
}
for _, group in pairs(game.permissions.groups) do
  for _, name in ipairs(denied) do group.set_allows_action(defines.input_action[name], false) end
  for _, name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name], name), false) end
end
player.permission_group = permissions

local grid = {
  fixtures={}, ports={}, sealed={}, surface=surface.index,
  original_character=assert(player.character).unit_number,
  permissions={group=permissions.name,denied=denied},
  opening={reserve=40, iron=80, steam=8500, reactor_temperature=525},
}
storage.breeder = grid
local function fixture(name,x,y,label,direction)
  local entity = assert(surface.create_entity{name=name,position={x,y},force=force,direction=direction})
  entity.minable = false
  entity.destructible = false
  entity.rotatable = false
  entity.operable = name ~= "infinity-pipe" and entity.operable
  grid.fixtures[#grid.fixtures+1] = entity
  if label then
    grid.ports[label] = entity
    force.add_chart_tag(surface,{position={x,y},text=label})
  end
  return entity
end
local function station(name,x,y,label,recipe)
  local entity = fixture(name,x,y,label)
  assert(entity.set_recipe(recipe))
  return entity
end
local north,south,east,west = defines.direction.north,defines.direction.south,defines.direction.east,defines.direction.west
station("centrifuge",-9.5,-8.5,"Breeder","kovarex-enrichment-process")
station("centrifuge",-3.5,-11.5,"Ore mill","uranium-processing")
station("centrifuge",-0.5,-8.5,"Reprocessor","nuclear-fuel-reprocessing")
station("assembling-machine-2",-6.5,5.5,"Cell press","uranium-fuel-cell")
station("centrifuge",-6.5,11.5,"Nuclear fuel finishing","nuclear-fuel")
fixture("steel-chest",-3.5,-14.5,"Raw uranium ore").insert{name="uranium-ore",count=20}
local seed = fixture("steel-chest",-9.5,-5.5,"Catalyst hopper")
grid.ports["Breeder"].get_inventory(defines.inventory.assembling_machine_input).insert{name="uranium-235",count=grid.opening.reserve}
fixture("steel-chest",-3.5,-8.5,"U-238 exchange")
fixture("steel-chest",-6.5,2.5,"Iron supply").insert{name="iron-plate",count=grid.opening.iron}
fixture("steel-chest",-6.5,8.5,"Cell buffer")
fixture("steel-chest",-8.5,8.5,"Fuel-cell dispatch")
fixture("steel-chest",-6.5,14.5,"Nuclear-fuel dispatch")
local gate = fixture("inserter",-9.5,-4.5,"Surplus outlet",north)
gate.minable = true
gate.rotatable = true
local a = seed.get_wire_connector(defines.wire_connector_id.circuit_red,true)
local b = gate.get_wire_connector(defines.wire_connector_id.circuit_red,true)
assert(a.connect_to(b))
local control = gate.get_or_create_control_behavior()
control.circuit_enable_disable = true
control.circuit_condition = {first_signal={type="item",name="uranium-235"},comparator=">",constant=14}
gate.inserter_stack_size_override = 1

local reactor = fixture("nuclear-reactor",5.5,8.5,"Island reactor")
reactor.temperature = grid.opening.reactor_temperature
fixture("heat-pipe",5.5,11.5).temperature = grid.opening.reactor_temperature
fixture("heat-exchanger",5.5,13,"Heat exchanger",south).temperature = grid.opening.reactor_temperature
local water = fixture("infinity-pipe",7.5,12.5,"Water intake")
water.set_infinity_pipe_filter{name="water",percentage=1,mode="at-least",temperature=15}
for x=5,10 do fixture("pipe",x+.5,14.5) end
local steam = fixture("storage-tank",4.5,16.5,"Commissioning steam",east)
steam.insert_fluid{name="steam",amount=grid.opening.steam,temperature=500}
fixture("steam-turbine",10.5,17.5,"Island turbine",north)
fixture("substation",13,14)
fixture("substation",-1,10)
fixture("substation",-4,-11)
local customer = fixture("grid-customer",14.5,9.5,"External customer")
local witness = fixture("grid-witness",-12.5,-10.5,"North grid meter")
customer.power_usage = 100000
witness.power_usage = 10
customer.energy = customer.electric_buffer_size
witness.energy = witness.electric_buffer_size
remote.call("breeder-grid", "start_rehearsal", customer, grid.ports["Raw uranium ore"], reactor)

grid.kit = {
  ["fast-inserter"]=32, ["bulk-inserter"]=4, ["express-transport-belt"]=176, ["substation"]=4, ["centrifuge"]=4,
  ["steel-chest"]=12, ["inserter"]=10, ["express-splitter"]=8, ["beacon"]=4,
  ["decider-combinator"]=7, ["constant-combinator"]=4, ["medium-electric-pole"]=12,
  ["pipe"]=12, ["nuclear-reactor"]=1, ["heat-pipe"]=12, ["express-underground-belt"]=12, ["long-handed-inserter"]=8,
}
local slots = {"fast-inserter","express-transport-belt","substation","centrifuge","beacon","steel-chest","long-handed-inserter","express-splitter","medium-electric-pole","bulk-inserter"}
for name,count in pairs(grid.kit) do assert(player.insert{name=name,count=count} == count) end
for slot,name in ipairs(slots) do player.set_quick_bar_slot(slot,name) end
for name, recipe in pairs(force.recipes) do
  recipe.enabled = name=="kovarex-enrichment-process" or name=="uranium-processing"
    or name=="nuclear-fuel-reprocessing" or name=="uranium-fuel-cell" or name=="nuclear-fuel"
end
local labels = {}
for label, entity in pairs(grid.ports) do labels[entity.unit_number] = label end
for _, entity in ipairs(grid.fixtures) do
  if entity ~= gate then
    local recipe = entity.type=="assembling-machine" and entity.get_recipe()
    grid.sealed[#grid.sealed+1] = {
      unit=entity.unit_number, name=labels[entity.unit_number], prototype=entity.name,
      x=entity.position.x, y=entity.position.y, direction=entity.direction,
      recipe=recipe and recipe.name or nil,
    }
  end
end
force.chart(surface,{{-30,-28},{30,31}})
return "breeder grid setup complete"
