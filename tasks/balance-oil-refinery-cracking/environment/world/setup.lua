local surface=game.surfaces[1]
local player=game.get_player(storage.oil_actor.index)
if player.controller_type==defines.controllers.cutscene then player.exit_cutscene() end
if not player.character then player.create_character() end
player.teleport({0,7.5},surface)
local permissions=game.permissions.create_group("factory-control")
permissions.add_player(player)
local denied={"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}
local allowed={"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"}
for _,group in pairs(game.permissions.groups) do
  for _,name in ipairs(denied) do group.set_allows_action(assert(defines.input_action[name]),false) end
  for _,name in ipairs(allowed) do group.set_allows_action(assert(defines.input_action[name]),true) end
end
player.clear_cursor()
player.clear_items_inside()
game.forces.player.research_all_technologies()
local lab={character=player.character,character_unit=player.character.unit_number,entities={},tanks={},waste_sinks={},sources={},pumps={},demand={0,0,0}}
storage.oil_lab=lab
local occupied={}
local function place(name,x,y,direction)
  assert(surface.can_place_entity{name=name,position={x,y},direction=direction or 0,force="player"},name.." cannot be placed at "..x..","..y)
  local e=assert(surface.create_entity{name=name,position={x,y},direction=direction or 0,force="player"})
  e.minable=false
  e.destructible=false
  e.rotatable=false
  lab.entities[#lab.entities+1]=e
  return e
end
local function pipe(x,y,fluid)
  local key=x..","..y
  if occupied[key] then assert(occupied[key].fluid==fluid); return occupied[key].entity end
  local e=place("pipe",x,y)
  occupied[key]={entity=e,fluid=fluid}
  return e
end
local function line(x1,y1,x2,y2,fluid)
  assert(x1==x2 or y1==y2)
  local dx=x2>x1 and 1 or x2<x1 and -1 or 0
  local dy=y2>y1 and 1 or y2<y1 and -1 or 0
  while true do
    pipe(x1,y1,fluid)
    if x1==x2 and y1==y2 then break end
    x1=x1+dx; y1=y1+dy
  end
end
local function source(name,x,y)
  local e=place("infinity-pipe",x,y)
  e.set_infinity_pipe_filter{name=name,percentage=1,mode="at-least"}
  lab.sources[#lab.sources+1]={entity=e,name=name}
  return e
end
local function pump(name,x,y,direction,signal)
  local e=place("pump",x,y,direction)
  local b=e.get_or_create_control_behavior()
  b.circuit_enable_disable=true
  b.circuit_condition={first_signal={type="virtual",name=signal},comparator=">",constant=0}
  lab.pumps[name]=e
  return e
end
lab.refinery=place("oil-refinery",-14.5,-4.5)
lab.refinery.set_recipe("advanced-oil-processing")
lab.heavy_cracker=place("chemical-plant",-27.5,-15.5)
lab.heavy_cracker.set_recipe("heavy-oil-cracking")
lab.light_cracker=place("chemical-plant",-27.5,-31.5)
lab.light_cracker.set_recipe("light-oil-cracking")
for i,p in ipairs({{-17.5,-13.5},{-15.5,-20.5},{-13.5,-27.5}}) do lab.tanks[i]=place("storage-tank",p[1],p[2]) end
source("water",-15.5,-1.5)
lab.crude_tanks={place("storage-tank",-12.5,4.5),place("storage-tank",-16.5,4.5)}
lab.crude_budget=34000
for _,tank in ipairs(lab.crude_tanks) do
  tank.operable=false
  tank.insert_fluid{name="crude-oil",amount=lab.crude_budget/2}
end
line(-13.5,1.5,-13.5,2.5,"crude-oil")
line(-14.5,3.5,-14.5,5.5,"crude-oil")
source("water",-28.5,-17.5)
source("water",-28.5,-33.5)
pump("crude",-13.5,0,0,"signal-E")
pipe(-13.5,-1.5,"crude-oil")
line(-16.5,-7.5,-16.5,-11.5,"heavy-oil")
line(-14.5,-7.5,-14.5,-18.5,"light-oil")
line(-12.5,-7.5,-12.5,-25.5,"petroleum-gas")
line(-19.5,-14.5,-19.5,-19.5,"heavy-oil")
line(-19.5,-19.5,-21.5,-19.5,"heavy-oil")
pump("heavy",-23,-19.5,12,"signal-E")
line(-24.5,-19.5,-26.5,-19.5,"heavy-oil")
line(-26.5,-19.5,-26.5,-17.5,"heavy-oil")
line(-28.5,-13.5,-30.5,-13.5,"light-oil")
line(-30.5,-13.5,-30.5,-21.5,"light-oil")
line(-30.5,-21.5,-17.5,-21.5,"light-oil")
line(-17.5,-21.5,-17.5,-35.5,"light-oil")
line(-17.5,-35.5,-21.5,-35.5,"light-oil")
pump("light",-23,-35.5,12,"signal-E")
line(-24.5,-35.5,-26.5,-35.5,"light-oil")
line(-26.5,-35.5,-26.5,-33.5,"light-oil")
line(-26.5,-29.5,-30.5,-29.5,"petroleum-gas")
line(-30.5,-29.5,-30.5,-37.5,"petroleum-gas")
line(-30.5,-37.5,-14.5,-37.5,"petroleum-gas")
line(-14.5,-37.5,-14.5,-29.5,"petroleum-gas")
line(-18.5,-15.5,-17.5,-15.5,"heavy-oil")
pump("waste-heavy",-17.5,-17,8,"signal-W")
lab.waste_sinks[1]=pipe(-17.5,-18.5,"heavy-oil")
line(-16.5,-22.5,-15.5,-22.5,"light-oil")
pump("waste-light",-15.5,-24,8,"signal-W")
lab.waste_sinks[2]=pipe(-15.5,-25.5,"light-oil")
pipe(-11.5,-26.5,"petroleum-gas")
pump("waste-petroleum",-10,-26.5,4,"signal-W")
lab.waste_sinks[3]=pipe(-8.5,-26.5,"petroleum-gas")
local function connect(a,ai,b,bi)
  local ac=a.get_wire_connector(ai,true); local bc=b.get_wire_connector(bi,true)
  assert(ac.can_wire_reach(bc),"wire out of reach")
  if not ac.is_connected_to(bc) then assert(ac.connect_to(bc)) end
end
local red=defines.wire_connector_id.circuit_red
local green=defines.wire_connector_id.circuit_green
local copper=defines.wire_connector_id.pole_copper
local substations={}
for i,p in ipairs({{-25,-10},{-10,-8},{-25,-28},{-9,-34},{-8,-18},{0,13},{3,-3},{-36,-14},{-33,0},{-33,11}}) do substations[i]=place("substation",p[1],p[2]) end
for _,edge in ipairs({{1,2},{1,3},{3,4},{4,5},{5,2},{2,7},{7,6},{1,8},{8,9},{9,10}}) do connect(substations[edge[1]],copper,substations[edge[2]],copper) end
line(-30.5,-20.5,-35.5,-20.5,"light-oil")
lab.fuel_pump=place("pump",-37,-20.5,12)
lab.fuel_pump.operable=false
local fuel_control=lab.fuel_pump.get_or_create_control_behavior()
lab.fuel_feed_condition={first_signal={type="fluid",name="light-oil"},comparator=">",constant=4200}
fuel_control.circuit_enable_disable=true
fuel_control.circuit_condition=lab.fuel_feed_condition
line(-38.5,-20.5,-39.5,-20.5,"light-oil")
line(-39.5,-20.5,-39.5,-8.5,"light-oil")
lab.fuel_plant=place("chemical-plant",-40.5,-6.5)
lab.fuel_plant.set_recipe("solid-fuel-from-light-oil")
lab.fuel_plant.operable=false
lab.fuel_inserter=place("inserter",-40.5,-4.5,0)
lab.fuel_inserter.operable=false
local reserve=place("steel-chest",-40.5,-3.5)
reserve.operable=false
lab.fuel_inventory=reserve.get_inventory(defines.inventory.chest)
lab.fuel_inventory.set_bar(2)
lab.starter_fuel=38
lab.fuel_inventory.insert{name="solid-fuel",count=lab.starter_fuel}
lab.boiler=place("boiler",-40.5,-1,8)
lab.boiler.operable=false
lab.boiler_inserter=place("burner-inserter",-40.5,-2.5,0)
lab.boiler_inserter.operable=false
lab.boiler_inserter.burner.inventory.insert{name="solid-fuel",count=1}
source("water",-42.5,-1.5)
line(-40.5,0.5,-40.5,1.5,"steam")
lab.engines={place("steam-engine",-40.5,4.5),place("steam-engine",-40.5,10.5)}
pipe(-40.5,7.5,"steam")
lab.surge_loads={place("radar",-29.5,10.5),place("radar",-29.5,4.5),place("radar",-29.5,-2.5)}
for _,load in ipairs(lab.surge_loads) do load.active=false; load.operable=false end
local sensors={}
for i,p in ipairs({{-9,-13},{-9,-20},{-7,-27},{-1,-8},{-1,0}}) do sensors[i]=place("big-electric-pole",p[1],p[2]) end
for i=1,3 do connect(lab.tanks[i],red,sensors[i],red) end
for _,edge in ipairs({{1,2},{2,3},{1,4},{4,5}}) do connect(sensors[edge[1]],red,sensors[edge[2]],red) end
local fuel_relay=place("big-electric-pole",-23,-23)
local pump_relay=place("big-electric-pole",-32,-24)
local reserve_relay=place("big-electric-pole",-34,-6)
connect(lab.tanks[2],green,fuel_relay,green)
connect(fuel_relay,green,pump_relay,green)
connect(pump_relay,green,lab.fuel_pump,green)
lab.fuel_wiring={{lab.tanks[2],1},{fuel_relay,2},{pump_relay,2},{lab.fuel_pump,1}}
connect(fuel_relay,red,reserve_relay,red)
connect(lab.tanks[2],red,fuel_relay,red)
connect(reserve_relay,red,reserve,red)
connect(sensors[5],copper,substations[7],copper)
lab.inputs={}
for i,x in ipairs({-7.5,-1.5,4.5}) do
  lab.inputs[i]=place("small-electric-pole",x,2.5)
  connect(sensors[5],red,lab.inputs[i],red)
end
lab.outputs={}
for i,x in ipairs({-5.5,0.5,6.5,9.5}) do lab.outputs[i]=place("small-electric-pole",x,8.5) end
connect(lab.inputs[1],red,lab.outputs[1],red)
connect(lab.inputs[3],red,lab.outputs[3],red)
local function control_chain(index,points,target)
  local previous=lab.outputs[index]
  for _,p in ipairs(points) do
    local nextpole=place("big-electric-pole",p[1],p[2])
    connect(previous,green,nextpole,green)
    previous=nextpole
  end
  connect(previous,green,target,green)
  return previous
end
control_chain(1,{{-10,5},{-22,-14}},lab.pumps.heavy)
control_chain(2,{{0,10},{-2,-16},{-21,-30}},lab.pumps.light)
control_chain(3,{{10,6},{-10,-4}},lab.pumps.crude)
local waste=control_chain(4,{{14,10},{5,-12},{-4,-25}},lab.pumps["waste-petroleum"])
local wlight=place("big-electric-pole",-7,-23)
local wheavy=place("big-electric-pole",-10,-17)
connect(waste,green,wlight,green); connect(wlight,green,wheavy,green)
connect(wlight,green,lab.pumps["waste-light"],green)
connect(wheavy,green,lab.pumps["waste-heavy"],green)
for i,x in ipairs({-4.5,1.5,7.5}) do
  local lamp=place("small-lamp",x,8.5)
  local behavior=lamp.get_or_create_control_behavior()
  behavior.circuit_enable_disable=true
  behavior.circuit_condition={first_signal={type="virtual",name="signal-E"},comparator=">",constant=0}
  connect(lamp,green,lab.outputs[i],green)
end
for _,v in ipairs({{"H cracking",-8,0},{"L cracking",-2,0},{"Refinery",4,0},{"H E",-6,10},{"L E",0,10},{"Crude E",6,10},{"Waste W",9,11},{"Solid fuel reserve",-40.5,-11},{"Refinery steam grid",-40.5,14.5},{"Finite crude reserve",-17,8},{"Surge radar load",-29.5,13.5}}) do
  rendering.draw_text{text=v[1],surface=surface,target={v[2],v[3]},color={1,1,1},scale=1,alignment="center"}
end
lab.rehearsal={start_tick=game.tick,label=rendering.draw_text{text="Rehearsal demand/s",surface=surface,target={0,-3},color={1,1,1},alignment="center"}}
lab.inventory={["decider-combinator"]=8,["arithmetic-combinator"]=4,["constant-combinator"]=4,["small-electric-pole"]=8}
for name,count in pairs(lab.inventory) do player.insert{name=name,count=count} end
player.set_quick_bar_slot(1,"decider-combinator")
player.set_quick_bar_slot(2,"arithmetic-combinator")
player.set_quick_bar_slot(3,"small-electric-pole")
player.set_quick_bar_slot(4,"constant-combinator")
player.zoom=0.7
player.game_view_settings.show_entity_info=true
game.forces.player.chart(surface,{{-64,-64},{64,64}})
lab.scaffold={}
lab.wires={}
for _,e in ipairs(lab.entities) do
  lab.scaffold[#lab.scaffold+1]={entity=e,name=e.name,position=e.position,direction=e.direction}
  for id,connector in pairs(e.get_wire_connectors(false)) do
    for _,connection in pairs(connector.connections) do lab.wires[#lab.wires+1]={source=e,source_id=id,target=connection.target.owner,target_id=connection.target.wire_connector_id} end
  end
end
