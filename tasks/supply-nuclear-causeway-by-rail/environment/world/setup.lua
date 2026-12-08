local surface, player = game.surfaces[1], game.players[1]
assert(player and player.index == 1 and not storage.causeway)
local force = player.force
local d = defines.direction
assert(script.active_mods.base == "2.0.77")
game.tick_paused = true
if player.controller_type == defines.controllers.cutscene then player.exit_cutscene() end
assert(player.controller_type == defines.controllers.character)
for x=-96,96,32 do surface.request_to_generate_chunks({x,0},2) end
surface.force_generate_chunk_requests()
for _, e in pairs(surface.find_entities()) do
  if e.type ~= "character" then e.destroy() end
end

local tiles = {}
for x=-94,86 do
  for y=-31,42 do
    local river = x>=-16 and x<0 and (y<15 or y>=24)
    local intake = x>=-2 and x<2 and y>=7 and y<=10
    tiles[#tiles+1] = {name=(river or intake) and "water" or "refined-concrete", position={x,y}}
  end
end
surface.set_tiles(tiles)
surface.always_day = true
game.map_settings.pollution.enabled = false
game.map_settings.enemy_expansion.enabled = false
force.research_all_technologies()
force.character_build_distance_bonus = 22
force.character_reach_distance_bonus = 22
player.clear_items_inside()
player.teleport({9.5,20.5})
player.zoom = 0.55
player.admin = false
player.cheat_mode = false
local denied = {
  "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
  "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
  "delete_blueprint_record", "delete_blueprint_library", "add_permission_group", "edit_permission_group",
  "delete_permission_group", "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
  "craft", "start_research", "build_terrain",
}
local export_denied = {
  "export_blueprint", "alternative_copy", "select_blueprint_entities",
  "alt_select_blueprint_entities", "open_item",
}
local group = game.permissions.create_group("causeway-engineer")
for _, g in pairs(game.permissions.groups) do
  for _, action in ipairs(denied) do g.set_allows_action(assert(defines.input_action[action],action),false) end
  for _, action in ipairs(export_denied) do g.set_allows_action(assert(defines.input_action[action],action),false) end
end
group.add_player(player)

local state = {surface=surface.index,depots={},sources={},launchers={},turbines={},tanks={},heat={},lasers={},walls={},accumulators={},fixed={},seed_cells=30}
state.denied = denied
storage.causeway = state
local function fixture(name,x,y,direction,damage)
  local e = assert(surface.create_entity{name=name,position={x,y},force=force,direction=direction},
    ("could not place %s at %s, %s"):format(name,x,y))
  e.minable = false
  e.rotatable = false
  e.destructible = damage == true
  if not damage then state.fixed[#state.fixed+1] = e end
  return e
end
local function tag(e,text)
  force.add_chart_tag(surface,{position=e.position,text=text})
  return e
end
local function wire(a,b,color)
  assert(a.get_wire_connector(color,true).connect_to(b.get_wire_connector(color,true)))
end
local red, green = defines.wire_connector_id.circuit_red, defines.wire_connector_id.circuit_green
local function inserter(x,y,direction)
  local e = fixture("fast-inserter",x,y,direction)
  e.inserter_stack_size_override = 1
  return e
end

local rails = {}
for x=-77,19,2 do
  if x~=-5 then rails[x] = fixture("straight-rail",x,19,d.east) end
end
for _, x in ipairs{-59,-29,-11,3} do
  local ending = rails[x].get_rail_end(defines.rail_direction.front)
  for _, loc in ipairs{ending.in_signal_location,ending.out_signal_location} do
    fixture("rail-signal",loc.position.x,loc.position.y,loc.direction)
  end
end
local function stop(x,y,direction,name,label)
  local e = tag(fixture("train-stop",x,y,direction),label)
  e.backer_name = name
  e.trains_limit = 1
  assert(e.connected_rail, label .. " is not attached")
  return e
end
for i, x in ipairs{-73,-45} do
  local letter = i==1 and "A" or "B"
  state.depots[i] = stop(x,17,d.west,"Cell Dispatch","Cell Dispatch: bay "..letter)
  local chest = tag(fixture("steel-chest",x+8.5,16.5),"Sealed fuel reserve "..letter)
  assert(chest.insert{name="uranium-fuel-cell",count=state.seed_cells} == state.seed_cells)
  chest.operable = false
  state.sources[i] = chest
  fixture("solar-panel",x+7.5,13.5)
  fixture("small-electric-pole",x+8.5,15.5)
  state.launchers[i] = inserter(x+8.5,17.5,d.north)
end
state.arrival = stop(19,21,d.east,"Steam Causeway","Steam Causeway")
local left = fixture("locomotive",-71.5,19,d.west)
state.wagon = fixture("cargo-wagon",-64.5,19,d.west)
local right = fixture("locomotive",-57.5,19,d.east)
state.train = left.train
assert(#state.train.carriages == 3 and right.train == state.train)
for _, i in ipairs{left,right} do i.get_fuel_inventory().insert{name="coal",count=30} end
local cargo = state.wagon.get_inventory(defines.inventory.cargo_wagon)
cargo.set_bar(2)
cargo.set_filter(1,"uranium-fuel-cell")
local function condition(kind, n, comparator)
  return {type=kind,compare_type="and",condition={first_signal={type="item",name="uranium-fuel-cell"},comparator=comparator,constant=n}}
end
state.train.schedule = {current=1,records={
  {station="Cell Dispatch",wait_conditions={condition("item_count",1,"≥")}},
  {station="Steam Causeway",wait_conditions={{type="empty",compare_type="and"},condition("circuit",3,"<")}},
}}
state.train.manual_mode = false
state.buffer = tag(fixture("steel-chest",8.5,16.5),"Receiving locker")
state.receiver = inserter(8.5,17.5,d.south)
local stop_behavior = state.arrival.get_or_create_control_behavior()
stop_behavior.send_to_train = true
local freight_bus = fixture("medium-electric-pole",16.5,17.5)
wire(state.buffer,freight_bus,red)
wire(freight_bus,state.arrival,red)

state.reactor = tag(fixture("nuclear-reactor",12.5,14.5),"Reactor")
state.heat[1] = state.reactor
state.reactor.get_or_create_control_behavior().read_fuel = true
state.feed = inserter(9.5,16.5,d.west)
state.spent = tag(fixture("steel-chest",16.5,14.5),"Spent cells")
state.spent.operable = false
inserter(15.5,14.5,d.west)
local function heat(x,y)
  local e = fixture("heat-pipe",x+12,y+6)
  state.heat[#state.heat+1] = e
end
heat(0.5,5.5)
heat(0.5,4.5)
for x=-4.5,4.5 do heat(x,3.5) end
for _, x in ipairs{-4.5,-1.5,1.5,4.5} do
  local exchanger = fixture("heat-exchanger",x+12,8)
  state.heat[#state.heat+1] = exchanger
  fixture("pipe",x+12,6.5)
end
state.intake = tag(fixture("offshore-pump",1.5,8.5,d.west),"Water intake")
for _, x in ipairs{2.5,5.5} do fixture("pipe",x,8.5) end
for x=7.5,32.5 do fixture("pipe",x,5.5) end
for _, x in ipairs{-4.5,-1.5,1.5,4.5,7.5,10.5,13.5,16.5} do
  fixture("pipe",x+12,4.5)
  state.turbines[#state.turbines+1] = fixture("steam-turbine",x+12,1.5)
end
for _, x in ipairs{10.5,13.5,16.5,19.5} do
  fixture("pipe",x+11,6.5)
  fixture("pipe",x+11,7.5)
  local tank = fixture("storage-tank",x+12,9.5)
  state.tanks[#state.tanks+1] = tank
  assert(tank.insert_fluid{name="steam",amount=12500,temperature=500} == 12500)
  local previous = state.tanks[#state.tanks-1]
  if previous then wire(previous,tank,red) end
end
for _, e in ipairs(state.heat) do e.temperature = 610 end
state.terminal = tag(fixture("medium-electric-pole",8.5,11.5),"Steam signal terminal")
local steam_bus = fixture("medium-electric-pole",15.5,11.5)
wire(state.tanks[1],steam_bus,red)
wire(steam_bus,state.terminal,red)

local gate = tag(fixture("decider-combinator",7.5,14,d.north),"Fuel request relay")
local control = gate.get_or_create_control_behavior()
control.parameters = {conditions={
  {first_signal={type="fluid",name="steam"},comparator="<",constant=42000,first_signal_networks={red=true,green=false}},
  {first_signal={type="item",name="uranium-fuel-cell"},comparator="=",constant=0,first_signal_networks={red=false,green=true},compare_type="and"},
},outputs={{signal={type="virtual",name="signal-S"},copy_count_from_input=false,constant=1}}}
assert(state.reactor.get_wire_connector(green,true).connect_to(gate.get_wire_connector(defines.wire_connector_id.combinator_input_green,true)))
assert(gate.get_wire_connector(defines.wire_connector_id.combinator_output_green,true).connect_to(state.feed.get_wire_connector(green,true)))
local feed_behavior = state.feed.get_or_create_control_behavior()
feed_behavior.circuit_enable_disable = true
feed_behavior.circuit_condition = {first_signal={type="virtual",name="signal-S"},comparator=">",constant=0}

for _, xy in ipairs{{5,10},{11,1},{25,0},{39,0},{42,-13},{42,13}} do fixture("substation",xy[1],xy[2]) end
state.load = tag(fixture("causeway-workshops",35.5,2.5),"Workshops")
state.load.operable = false
for _, y in ipairs{-8,-5,-2,1,4,7} do
  state.accumulators[#state.accumulators+1] = fixture("accumulator",37,y)
end
for y=-16,16 do
  state.walls[#state.walls+1] = fixture("stone-wall",46.5,y+0.5,nil,true)
end
for _, y in ipairs{-11,-8,-5,-2,1,4,7,10} do
  state.lasers[#state.lasers+1] = fixture("laser-turret",43.5,y+0.5,nil,true)
end
for i, name in ipairs{"rail","pump"} do
  assert(player.insert{name=name,count=1}==1)
  player.set_quick_bar_slot(i,name)
end
force.chart(surface,{{-85,-26},{79,30}})
remote.call("steam-causeway","install",state)
return "Steam Causeway ready"
