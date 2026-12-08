local PRODUCTS={"iron-plate","copper-plate","steel-plate","coal"}
local FORBIDDEN={"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record", "delete_blueprint_record", "delete_blueprint_library", "add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}
local FIXED_CONTROLS={"set_trains_limit","set_train_stop_priority","set_circuit_condition","set_circuit_mode_of_operation","set_behavior_mode","switch_connect_to_logistic_network","wire_dragging"}
local L=111

local function set_active(entity,value)
  entity.active=value
  storage.expected_active[entity.unit_number]=value
end

local function set_limit(stop,value)
  stop.trains_limit=value
  storage.expected_limits[stop.unit_number]=value
end

local function source_mode(source,flow,limit)
  source.flow=flow
  source.epoch=(source.epoch or 0)+1
  source.batch=0
  source.cooldown=0
  source.train=nil
  source.inserter.inserter_stack_size_override=flow=="trickle" and 1 or source.stack
  set_limit(source.stop,limit)
  set_active(source.inserter,flow~="off")
end

local function restrict_permissions()
  for _,group in pairs(game.permissions.groups) do
    for _,list in ipairs({FORBIDDEN,FIXED_CONTROLS}) do
      for _,name in ipairs(list) do group.set_allows_action(assert(defines.input_action[name]),false) end
    end
  end
end

script.on_event(defines.events.on_permission_group_added,restrict_permissions)

local function make(name,x,y,direction)
  local entity=assert(game.surfaces[1].create_entity{name=name,position={x,y},direction=direction or 0,force="player"})
  entity.minable=false
  entity.destructible=false
  entity.rotatable=false
  entity.operable=name=="train-stop" or name=="locomotive" or name=="cargo-wagon"
  return entity
end

local function rotated(x,y,k)
  for _=1,k do x,y=-y,x end
  return x,y
end

local function put(name,x,y,direction,k)
  x,y=rotated(x,y,k)
  return make(name,x,y,(direction+4*k)%16)
end

local function filtered(inserter,product)
  inserter.use_filters=true
  inserter.set_filter(1,{name=product})
  return inserter
end

script.on_init(function()
  restrict_permissions()
  local surface=game.surfaces[1]
  local settings=surface.map_gen_settings
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  surface.map_gen_settings=settings
  surface.request_to_generate_chunks({0,0},6)
  surface.force_generate_chunk_requests()
  for _,entity in pairs(surface.find_entities()) do entity.destroy() end
  local tiles={}
  for x=-160,160 do for y=-160,160 do tiles[#tiles+1]={name="lab-dark-1",position={x,y}} end end
  for y=-72,-56 do for x=-92,-83 do tiles[#tiles+1]={name="hazard-concrete-left",position={x,y}} end end
  surface.set_tiles(tiles)
  surface.destroy_decoratives{area={{-140,-140},{140,140}}}
  surface.always_day=true
  surface.peaceful_mode=true
  game.map_settings.enemy_expansion.enabled=false
  game.forces.player.research_all_technologies()
  storage.products=PRODUCTS
  storage.sources={}
  storage.requests={}
  storage.coal_belts={}
  storage.coal_chain={}
  storage.rolling={}
  storage.capacities={}
  storage.expected_active={}
  storage.expected_limits={}
  storage.character_identities={}
  for k=0,3 do
    put("legacy-curved-rail",L-1,-L+7,0,k)
    put("legacy-curved-rail",L-7,-L+1,6,k)
    put("legacy-straight-rail",L-4,-L+4,2,k)
    for a=-L+12,L-12,2 do put("straight-rail",a,-L,4,k) end
    for a=-90,90,10 do put("rail-signal",a+0.5,-L+1.5,12,k) end
  end
  local function corner(x,y,k)
    for _,part in ipairs({{"legacy-curved-rail",-1,7,0},{"legacy-curved-rail",-7,1,6},{"legacy-straight-rail",-4,4,2}}) do
      local dx,dy=rotated(part[2],part[3],k)
      make(part[1],x+dx,y+dy,(part[4]+4*k)%16)
    end
  end
  corner(63,111,3)
  corner(63,135,1)
  make("straight-rail",63,123,0)
  for x=-123,51,2 do make("straight-rail",x,135,4) end
  corner(-135,135,2)
  for y=59,123,2 do make("straight-rail",-135,y,0) end
  corner(-135,47,3)
  corner(-111,47,1)
  make("straight-rail",-123,47,4)
  corner(-111,79,3)
  corner(-87,79,1)
  make("straight-rail",-99,79,4)
  for y=-75,67,2 do make("straight-rail",-87,y,0) end
  corner(-87,-87,0)
  corner(-111,-87,2)
  make("straight-rail",-99,-87,4)
  for x=-100,40,20 do make("rail-signal",x+1.5,133.5,4) end
  for y=69,109,20 do make("rail-signal",-133.5,y+0.5,8) end
  for y=-70,50,20 do make("rail-signal",-85.5,y+7.5,8) end
  local function chain(x,y,direction)
    for _,e in pairs(surface.find_entities_filtered{position={x,y},radius=0.2,type="rail-signal"}) do e.destroy() end
    make("rail-chain-signal",x,y,direction)
  end
  chain(79.5,109.5,4)
  chain(-109.5,39.5,8)
  chain(-133.5,69.5,8)
  chain(-109.5,99.5,8)
  chain(-109.5,-89.5,8)
  chain(-85.5,-69.5,8)
  local names={}
  local function stop(x,y,k,priority)
    local station=put("train-stop",x,y,4,k)
    if names[station.backer_name] then station.backer_name=station.backer_name.." II" end
    names[station.backer_name]=true
    station.trains_limit=6
    station.train_stop_priority=priority
    return station
  end
  for k_index,k in ipairs({0,3}) do
    for i,x in ipairs({-66,-22,22,66}) do
      local station=stop(x,-L+2,k,k_index==1 and 100 or 50)
      local chest=put("infinity-chest",x-9,-L-3,0,k)
      chest.set_infinity_container_filter(1,{name=PRODUCTS[i],count=1000,mode="at-least"})
      local inserter=filtered(put("bulk-inserter",x-9,-L-2,0,k),PRODUCTS[i])
      storage.sources[#storage.sources+1]={stop=station,chest=chest,inserter=inserter,product=i,priority=station.train_stop_priority,flow="burst",epoch=0,batch=0,cooldown=0,stack=inserter.inserter_stack_size_override}
      storage.expected_active[inserter.unit_number]=true
      storage.expected_limits[station.unit_number]=6
    end
  end
  for i,y in ipairs({-66,-22,22}) do
    local station=stop(y,-L+2,1,50)
    local inserter=filtered(put("bulk-inserter",y-9,-L-1,8,1),PRODUCTS[i])
    local chest=put("steel-chest",y-9,-L-2,0,1)
    storage.requests[i]={stop=station,inserter=inserter,chest=chest}
  end
  local coal_stop=stop(-76,-L+2,2,50)
  local coal_unloader=filtered(put("bulk-inserter",-85,-L-1,8,2),"coal")
  local coal_output=put("steel-chest",-85,-L-2,0,2)
  storage.requests[4]={stop=coal_stop,inserter=coal_unloader,chest=coal_output}
  storage.coal_feeder=filtered(make("bulk-inserter",85,L+3,0),"coal")
  storage.coal_feeder_stack=storage.coal_feeder.inserter_stack_size_override
  for y=115,138 do storage.coal_belts[#storage.coal_belts+1]=make("transport-belt",85,y,8) end
  for x=-90,85 do storage.coal_belts[#storage.coal_belts+1]=make("transport-belt",x,139,12) end
  local bunker_filler=filtered(make("bulk-inserter",-90,138,8),"coal")
  storage.bunker=make("steel-chest",-90,137)
  storage.bunker.insert{name="coal",count=900}
  storage.fuel_loader=filtered(make("bulk-inserter",-90,136,8),"coal")
  storage.fuel_stop=stop(92,-133,2,50)
  storage.coal_chain={coal_unloader,storage.coal_feeder,bunker_filler,storage.fuel_loader}
  storage.depot=stop(64,-85,3,50)
  make("small-lamp",-83,-59)
  make("small-lamp",-83,-69)
  for x=-126,126,18 do for y=-126,126,18 do make("substation",x,y) end end
  local power=make("electric-energy-interface",0,0)
  power.electric_buffer_size=1000000000
  power.power_production=1000000000
  make("substation",-90,144)
  for _,x in ipairs({-80,80}) do for _,y in ipairs({-80,80}) do make("radar",x,y) end end
  for i,x in ipairs({-90,-54,-18,18,54,90}) do
    local locomotive=make("locomotive",x,L,12)
    locomotive.insert{name="coal",count=50}
    local wagon=make("cargo-wagon",x+7,L,12)
    local slots=i<=3 and 1 or 2
    wagon.get_inventory(defines.inventory.cargo_wagon).set_bar(slots+1)
    storage.rolling[#storage.rolling+1]=locomotive
    storage.rolling[#storage.rolling+1]=wagon
    storage.capacities[wagon.unit_number]=slots*100
  end
  storage.fixture={}
  for _,entity in pairs(surface.find_entities()) do
    if entity.type~="locomotive" and entity.type~="cargo-wagon" then
      local fixture={entity=entity,name=entity.name,position=entity.position,direction=entity.direction,force=entity.force.name}
      if entity.type=="inserter" then fixture.pickup=entity.pickup_position fixture.drop=entity.drop_position fixture.filter=entity.get_filter(1) fixture.stack=entity.inserter_stack_size_override fixture.filter_mode=entity.inserter_filter_mode end
      if entity.type=="train-stop" then fixture.limit=entity.trains_limit fixture.priority=entity.train_stop_priority end
      fixture.wires={}
      for id,connector in pairs(entity.get_wire_connectors(false) or {}) do
        for _,connection in pairs(connector.real_connections) do
          local target=connection.target
          fixture.wires[id..":"..target.owner.unit_number..":"..target.wire_connector_id]=true
        end
      end
      storage.fixture[#storage.fixture+1]=fixture
    end
  end
  game.forces.player.chart(surface,{{-160,-160},{160,160}})
end)

script.on_event(defines.events.on_player_created,function(event)
  local player=game.get_player(event.player_index)
  player.admin=false
  restrict_permissions()
  player.permission_group=game.permissions.get_group("Default")
  if event.player_index~=1 or storage.initial_actor then
    local character=player.character
    player.clear_items_inside()
    player.set_controller{type=defines.controllers.spectator}
    if character and character.valid then character.destroy() end
    return
  end
  if not player.character then player.create_character() end
  player.teleport({0,14})
  player.clear_items_inside()
  player.insert{name="coal",count=50}
  player.zoom=0.4
  storage.character_identities[player.index]={unit_number=player.character.unit_number,force=player.character.force.name,surface=player.character.surface.index}
  local denied={} local allowed={}
  for _,name in ipairs(FORBIDDEN) do denied[name]=not player.permission_group.allows_action(defines.input_action[name]) end
  for _,name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record","change_train_stop_station"}) do allowed[name]=player.permission_group.allows_action(defines.input_action[name]) end
  local stations={}
  for _,source in ipairs(storage.sources) do stations[#stations+1]={name=source.stop.backer_name,position=source.stop.position,product=PRODUCTS[source.product],role="source"} end
  for i,request in ipairs(storage.requests) do stations[#stations+1]={name=request.stop.backer_name,position=request.stop.position,product=PRODUCTS[i],role="request"} end
  stations[#stations+1]={name=storage.fuel_stop.backer_name,position=storage.fuel_stop.position,role="fuel"}
  stations[#stations+1]={name=storage.depot.backer_name,position=storage.depot.position,role="depot"}
  storage.initial_actor={controller=player.controller_type,character=player.character.unit_number,character_identity=storage.character_identities[player.index],inventory=player.get_main_inventory().get_contents(),denied=denied,allowed=allowed,stations=stations}
end)

local function world_tick()
  for _,source in ipairs(storage.sources) do
    local train=source.stop.get_stopped_train()
    if train and source.train~=train.id then
      source.train=train.id
      source.last_cargo=train.get_item_count(PRODUCTS[source.product])
      source.batch=0
      source.cooldown=0
    end
    if not train then source.train=nil end
    if train then
      local amount=train.get_item_count(PRODUCTS[source.product])
      source.batch=source.batch+math.max(0,amount-(source.last_cargo or amount))
      source.last_cargo=amount
      local batch=source.flow=="trickle" and 1 or 48
      if source.flow~="continuous" and source.batch>=batch then
        source.batch=0
        source.cooldown=game.tick+(source.flow=="trickle" and 480 or 720)
      end
    end
    set_active(source.inserter,source.flow~="off" and (source.flow=="continuous" or game.tick>=(source.cooldown or 0)))
  end
end

local function world_shift()
  for i=1,3 do storage.requests[i].chest.get_inventory(defines.inventory.chest).clear() end
end

local function request_open(index,opened)
  local request=storage.requests[index]
  set_limit(request.stop,opened and 6 or 0)
  set_active(request.inserter,opened)
end

local function live_rehearsal()
  local phase=storage.rehearsal
  if not phase then return end
  local age=game.tick-phase.start
  if phase.stage==1 and age>=4200 then
    source_mode(storage.sources[phase.loader],"burst",6)
    request_open(2,false)
    request_open(3,false)
    for _,index in ipairs({4,8}) do source_mode(storage.sources[index],"off",0) end
    set_limit(storage.fuel_stop,0)
    storage.coal_feeder.inserter_stack_size_override=1
    phase.stage=2
    phase.start=game.tick
    game.print("Copper and steel receivers are closed. Coal loading and fuel bookings are suspended, and the feeder is limited to one piece at a time.")
  elseif phase.stage==2 and age>=6600 then
    set_limit(storage.fuel_stop,6)
    storage.coal_feeder.inserter_stack_size_override=storage.coal_feeder_stack
    request_open(2,true)
    phase.stage=3
    phase.start=game.tick
    game.print("Fuel bookings and the copper receiver have reopened. Steel remains closed.")
  elseif phase.stage==3 and age>=4800 then
    request_open(3,true)
    for _,index in ipairs({4,8}) do source_mode(storage.sources[index],"burst",6) end
    phase.stage=4
    game.print("Steel and coal loading have reopened.")
  end
end

remote.add_interface("dst_world",{
  inspect=function()
    return {schema_version="v2",rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    storage.rehearsal=nil
    return true
  end,
})

script.on_event(defines.events.on_train_changed_state,function(event)
  if storage.rehearsal_stopped or storage.rehearsal then return end
  for index,source in ipairs(storage.sources) do
    if event.train.station==source.stop then
      source_mode(source,"trickle",0)
      storage.rehearsal={start=game.tick,stage=1,loader=index}
      game.print("A reserved loader has failed. Its alternate remains available.")
      return
    end
  end
end)

script.on_event(defines.events.on_tick,world_tick)
script.on_nth_tick(30,function()
  world_shift()
  if not storage.rehearsal_stopped then live_rehearsal() end
end)
