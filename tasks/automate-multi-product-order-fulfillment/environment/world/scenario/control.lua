local products={"iron-gear-wheel","electronic-circuit","wooden-chest","inserter","transport-belt","assembling-machine-1"}
local materials={"iron-plate","copper-cable","wood","iron-gear-wheel","electronic-circuit"}
local kit={["decider-combinator"]=12,["arithmetic-combinator"]=4,["constant-combinator"]=2,["medium-electric-pole"]=24,["display-panel"]=4}
local denied={"import_blueprint_string","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action","stack_transfer","stack_split","inventory_transfer","inventory_split","fast_entity_transfer","fast_entity_split","drop_item","craft","cheat"}
local shift_event=script.generate_event_name()

local function put(key,name,x,y,direction,operable)
  local q=storage.plant
  local e=game.surfaces[1].create_entity{name=name,position={x,y},direction=direction,force="player"}
  assert(e,key)
  e.minable=false e.destructible=false e.rotatable=false e.operable=operable or false
  q.assets[key]=e
  q.fixed[#q.fixed+1]={key=key,entity=e,name=name,position=e.position,direction=e.direction,operable=e.operable}
  return e
end

local function copper(a,b,aid,bid)
  aid=aid or defines.wire_connector_id.pole_copper
  bid=bid or defines.wire_connector_id.pole_copper
  assert(a.get_wire_connector(aid,true).connect_to(b.get_wire_connector(bid,true)))
end

local function chest(key,name,x,y,operable)
  local e=put(key,name,x,y,nil,true)
  if e.type=="container" then e.get_or_create_control_behavior().read_contents=true end
  return e
end

local function inserter(key,name,x,y,direction,filters,blacklist)
  local e=put(key,name,x,y,direction)
  e.inserter_stack_size_override=name=="long-handed-inserter" and 3 or 1
  if filters then
    e.use_filters=true
    e.inserter_filter_mode=blacklist and "blacklist" or "whitelist"
    for i,item in ipairs(filters) do e.set_filter(i,item) end
  end
  storage.plant.inserters[#storage.plant.inserters+1]=e
  return e
end

local function demo()
  return {duration=36000,orders={
    {id=1,at=300,bom={["inserter"]=8,["wooden-chest"]=7}},
    {id=2,at=600,bom={["transport-belt"]=16,["electronic-circuit"]=9}},
    {id=3,at=700,bom={["assembling-machine-1"]=5,["iron-gear-wheel"]=8}},
    {id=4,at=800,bom={["wooden-chest"]=12,["inserter"]=9}},
    {id=5,at=5400,bom={["transport-belt"]=12,["assembling-machine-1"]=4}}},
    events={{at=6000,kind="wood",on=true},{at=7000,kind="power",on=true},{at=8500,kind="wood",on=false},{at=9000,kind="power",on=false},
      {at=15000,kind="jam",on=true},{at=16000,kind="train",on=true},{at=17500,kind="jam",on=false},{at=20500,kind="train",on=false}}}
end

local function publish(q)
  for i,c in ipairs(q.manifests) do
    c.clear_items_inside()
    local o=q.run.slots[i]
    if o then
      c.insert{name="iron-stick",count=o.id}
      for name,count in pairs(o.bom) do c.insert{name=name,count=count} end
    end
  end
  q.assets.receipt.clear_items_inside()
  if q.run.receipt>0 then q.assets.receipt.insert{name="iron-stick",count=q.run.receipt} end
end

local function inventory_contents(e)
  local t={}
  for _,v in pairs(e.get_inventory(defines.inventory.chest).get_contents()) do t[v.name]=v.count end
  return t
end

local function restore_jam(q)
  if not q.jam_saved then return end
  for i,c in ipairs(q.outputs) do
    c.clear_items_inside()
    for name,count in pairs(q.jam_saved[i]) do c.insert{name=name,count=count} end
  end
  q.jam_saved=nil
end

local function fault(q,event)
  local a=q.assets
  q.run.faults[event.kind]=event.on
  if event.kind=="power" then
    a.switch.power_switch_state=not event.on
    if event.on then a.bank.energy=0 else a.bank.energy=5000000 end
  elseif event.kind=="wood" then
    a.woodload.active=not event.on a.woodunload.active=not event.on
    if event.on then
      for _,c in ipairs({a.reserve,a.request,a.wagon}) do c.remove_item{name="wood",count=100000} end
      for _,e in ipairs(q.machines) do e.remove_item{name="wood",count=100000} end
      for _,e in ipairs(q.inserters) do if e.held_stack.valid_for_read and e.held_stack.name=="wood" then e.held_stack.clear() end end
      for _,bot in pairs(game.surfaces[1].find_entities_filtered{type="logistic-robot"}) do bot.remove_item{name="wood",count=100000} end
    else a.reserve.insert{name="wood",count=100} end
  elseif event.kind=="jam" then
    if event.on then
      q.jam_saved={}
      for i,c in ipairs(q.outputs) do
        q.jam_saved[i]=inventory_contents(c)
        c.clear_items_inside() c.insert{name="coal",count=2400}
      end
    else restore_jam(q) end
  elseif event.kind=="train" then
    q.run.pending_train=event.on
    if not event.on then a.loco.train.manual_mode=false end
  end
end

local function reset(q,run)
  local a=q.assets
  restore_jam(q)
  for _,e in ipairs(q.machines) do e.set_recipe(nil) e.crafting_progress=0 e.products_finished=0 end
  for _,e in pairs(q.assets) do
    if e.type=="container" or e.type=="logistic-container" or e.type=="cargo-wagon" or e.type=="assembling-machine" then
      for _,id in pairs(defines.inventory) do local inv=e.get_inventory(id) if inv then inv.clear() end end
    end
  end
  for _,e in ipairs(q.inserters) do
    if e.held_stack.valid_for_read then e.held_stack.clear() end
    e.active=true
  end
  for _,bot in pairs(game.surfaces[1].find_entities_filtered{type="logistic-robot"}) do bot.destroy() end
  a.port.get_inventory(defines.inventory.roboport_robot).clear()
  a.port.insert{name="logistic-robot",count=80}
  a.iron.insert{name="iron-plate",count=4800}
  a.cable.insert{name="copper-cable",count=9600}
  a.woodsource.insert{name="wood",count=4800}
  a.reserve.insert{name="wood",count=100}
  a.switch.power_switch_state=true a.bank.energy=5000000
  for _,loco in ipairs({a.loco,a.back}) do
    loco.get_inventory(defines.inventory.fuel).clear()
    loco.insert{name="coal",count=150}
  end
  a.loco.train.manual_mode=false
  q.stats.clear()
  run.elapsed=0 run.receipt=0 run.arrived=0 run.slots={} run.delivered={} run.faults={}
  run.done=false
  q.run=run publish(q)
end

script.on_init(function()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.water=0 settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  for name in pairs(settings.autoplace_controls) do settings.autoplace_controls[name]={frequency=0,size=0,richness=0} end
  s.map_gen_settings=settings s.request_to_generate_chunks({0,0},3) s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do e.destroy() end
  local tiles={}
  for x=-64,63 do for y=-64,63 do tiles[#tiles+1]={name="refined-concrete",position={x,y}} end end
  s.set_tiles(tiles) s.always_day=true s.peaceful_mode=true game.map_settings.enemy_expansion.enabled=false
  game.forces.player.research_all_technologies()
  local q={assets={},fixed={},inserters={},machines={},outputs={},returns={},manifests={},products=products,materials=materials,kit=kit,denied=denied}
  storage.plant=q q.stats=game.forces.player.get_item_production_statistics(s)
  for i=1,4 do q.manifests[i]=chest("manifest"..i,"steel-chest",-2.5,-7.5+4*i) end
  chest("receipt","steel-chest",-2.5,12.5)
  local request=chest("request","requester-chest",-12.5,-4.5)
  local point=request.get_logistic_point(defines.logistic_member_index.logistic_container)
  while point.sections_count>0 do point.remove_section(1) end
  local section=point.add_section()
  for i,v in ipairs({{"iron-plate",200},{"copper-cable",300},{"wood",100},{"iron-gear-wheel",24},{"electronic-circuit",24}}) do
    section.set_slot(i,{value={type="item",name=v[1],quality="normal"},min=v[2],max=v[2]})
  end
  for i,v in ipairs({{-12.5,-8.5,-12.5,-6.5,defines.direction.south,-13.5,-10.5,-13.5,-11.5,-11.5,-10.5,-11.5,-11.5,defines.direction.south},
    {-16.5,-4.5,-14.5,-4.5,defines.direction.east,-18.5,-5.5,-19.5,-5.5,-18.5,-3.5,-19.5,-3.5,defines.direction.east},
    {-8.5,-4.5,-10.5,-4.5,defines.direction.west,-6.5,-5.5,-5.5,-5.5,-6.5,-3.5,-5.5,-3.5,defines.direction.west}}) do
    q.machines[i]=put("machine"..i,"assembling-machine-3",v[1],v[2],nil,true)
    inserter("feed"..i,"long-handed-inserter",v[3],v[4],v[5])
    inserter("out"..i,"fast-inserter",v[6],v[7],v[14],{"iron-plate","copper-cable","wood"},true)
    q.outputs[i]=chest("stock"..i,"passive-provider-chest",v[8],v[9])
    inserter("return"..i,"fast-inserter",v[10],v[11],v[14],materials)
    q.returns[i]=chest("returnstock"..i,"active-provider-chest",v[12],v[13])
  end
  chest("iron","passive-provider-chest",-20.5,6.5)
  chest("cable","passive-provider-chest",-20.5,8.5)
  put("port","roboport",-24,12)
  put("factorypole","substation",-14,-5)
  put("bank","accumulator",-17,1,nil,true).get_or_create_control_behavior().read_charge=true
  local source=put("source","electric-energy-interface",-26,-12)
  source.power_production=100000000 source.electric_buffer_size=100000000 source.energy=100000000
  put("sourcepole","medium-electric-pole",-23,-12)
  put("switch","power-switch",-20,-12)
  put("switchpole","medium-electric-pole",-17,-12)
  local controlsource=put("controlsource","electric-energy-interface",-24,20)
  controlsource.power_production=100000000 controlsource.electric_buffer_size=100000000 controlsource.energy=100000000
  put("logisticpole","substation",-24,18)
  put("controlpole1","substation",4,4)
  put("controlpole2","substation",4,18)
  put("controlroute1","medium-electric-pole",-16,18)
  put("controlroute2","medium-electric-pole",-8,18)
  put("controlroute3","medium-electric-pole",0,18)
  for y=-40,40,2 do put("rail"..y,"straight-rail",-30,y,defines.direction.north) end
  put("north","train-stop",-28,-32,defines.direction.north,true).backer_name="North wood"
  put("south","train-stop",-32,32,defines.direction.south,true).backer_name="South wood"
  local stopcb=q.assets.north.get_or_create_control_behavior()
  stopcb.read_stopped_train=true stopcb.stopped_train_signal={type="virtual",name="signal-T"}
  chest("woodsource","steel-chest",-31.5,-23.5)
  chest("reserve","passive-provider-chest",-31.5,25.5).get_inventory(defines.inventory.chest).set_bar(2)
  inserter("woodload","fast-inserter",-30.5,-23.5,defines.direction.west,{"wood"})
  inserter("woodunload","fast-inserter",-30.5,25.5,defines.direction.east,{"wood"})
  put("loadpole","medium-electric-pole",-33.5,-23.5)
  put("unloadpole","medium-electric-pole",-33.5,25.5)
  local loadpower=put("loadpower","electric-energy-interface",-36,-23)
  loadpower.power_production=10000000 loadpower.electric_buffer_size=10000000
  local unloadpower=put("unloadpower","electric-energy-interface",-36,25)
  unloadpower.power_production=10000000 unloadpower.electric_buffer_size=10000000
  put("loco","locomotive",-30,-10,defines.direction.north).insert{name="coal",count=150}
  put("wagon","cargo-wagon",-30,-3,defines.direction.north).get_inventory(defines.inventory.cargo_wagon).set_bar(3)
  put("back","locomotive",-30,4,defines.direction.south).insert{name="coal",count=150}
  q.assets.loco.train.schedule={current=1,records={{station="North wood",wait_conditions={{type="time",ticks=180,compare_type="and"}}},{station="South wood",wait_conditions={{type="time",ticks=180,compare_type="and"}}}}}
  q.assets.loco.train.manual_mode=false
  for _,v in ipairs(q.fixed) do local e=v.entity if e.type=="electric-pole" then e.get_wire_connector(defines.wire_connector_id.pole_copper,true).disconnect_all() end end
  local a=q.assets
  copper(a.sourcepole,a.switch,nil,defines.wire_connector_id.power_switch_left_copper)
  copper(a.switch,a.switchpole,defines.wire_connector_id.power_switch_right_copper)
  copper(a.switchpole,a.factorypole)
  copper(a.logisticpole,a.controlroute1) copper(a.controlroute1,a.controlroute2) copper(a.controlroute2,a.controlroute3) copper(a.controlroute3,a.controlpole2) copper(a.controlpole2,a.controlpole1)
  for _,v in ipairs(q.fixed) do
    local e=v.entity
    if e.type=="container" or e.type=="logistic-container" then v.bar=e.get_inventory(defines.inventory.chest).get_bar() end
    if e.type=="inserter" then
      v.filters={} for i=1,e.filter_slot_count do v.filters[i]=e.get_filter(i) or false end
      v.use_filters=e.use_filters v.filter_mode=e.inserter_filter_mode v.stack=e.inserter_stack_size_override
    end
  end
  q.copper={}
  for _,v in ipairs(q.fixed) do
    local e=v.entity
    for id,connector in pairs(e.get_wire_connectors() or {}) do
      if id~=defines.wire_connector_id.circuit_red and id~=defines.wire_connector_id.circuit_green then
        for _,connection in pairs(connector.connections) do q.copper[#q.copper+1]={a=e,aid=id,b=connection.target.owner,bid=connection.target.wire_connector_id} end
      end
    end
  end
  local export_denied={"export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item"}
  for _,group in pairs(game.permissions.groups) do
    for _,name in ipairs(denied) do group.set_allows_action(defines.input_action[name],false) end
    for _,name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name],name),false) end
    for _,name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record","spawn_item"}) do group.set_allows_action(defines.input_action[name],true) end
  end
  q.pending_demo=true
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  if event.player_index~=1 or storage.plant.engineer_unit then
    p.admin=false p.cheat_mode=false p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  if not p.character then p.create_character() end
  storage.plant.engineer_unit=p.character.unit_number
  p.teleport({4.5,9.5}) p.clear_items_inside() p.admin=false p.cheat_mode=false p.zoom=0.85
  for name,count in pairs(kit) do p.insert{name=name,count=count} end
  for i,name in ipairs({"decider-combinator","arithmetic-combinator","constant-combinator","medium-electric-pole","display-panel"}) do p.set_quick_bar_slot(i,name) end
  p.gui.top.add{type="button",name="plant_restart",caption="Restart demo"}
end)

script.on_event(defines.events.on_gui_click,function(event)
  if event.element and event.element.valid and event.element.name=="plant_restart" then reset(storage.plant,demo()) end
end)

local function physical_stock(q,name)
  local n=q.assets.request.get_item_count(name)
  for _,list in ipairs({q.outputs,q.returns}) do for _,c in ipairs(list) do n=n+c.get_item_count(name) end end
  return n
end

local function remove_stock(q,name,count)
  local n=q.assets.request.remove_item{name=name,count=count}
  for _,list in ipairs({q.outputs,q.returns}) do for _,c in ipairs(list) do if n<count then n=n+c.remove_item{name=name,count=count-n} end end end
  assert(n==count,"receiver underflow")
end

remote.add_interface("plant",{
  configure=function(run) reset(storage.plant,run) end,
  shift_event=function() return shift_event end,
  demo=function() storage.plant.pending_demo=nil reset(storage.plant,demo()) end
})

script.on_event(defines.events.on_tick,function()
  local q=storage.plant
  if q.pending_demo and game.players[1] then q.pending_demo=nil reset(q,demo()) end
  local r=q.run if not r or r.done then return end
  r.elapsed=r.elapsed+1
  for _,event in ipairs(r.events or {}) do if event.at==r.elapsed then fault(q,event) end end
  local a=q.assets
  if r.pending_train and a.loco.train.station~=a.north and math.abs(a.loco.train.speed)>0 then a.loco.train.manual_mode=true a.loco.train.speed=0 r.pending_train=false end
  local changed=false
  for _,o in ipairs(r.orders) do
    if o.id>r.arrived and o.at<=r.elapsed then
      local vacant for i=4,1,-1 do if not r.slots[i] then vacant=i break end end
      if not vacant then break end
      r.slots[vacant]=o r.arrived=o.id changed=true
    end
  end
  local oldest=r.orders[r.receipt+1]
  script.raise_event(shift_event,{kind="before_receipt"})
  if oldest and oldest.id<=r.arrived then
    local ready=true
    for name,count in pairs(oldest.bom) do
      local net=q.stats.get_input_count(name)-q.stats.get_output_count(name)
      if physical_stock(q,name)<count or net<(r.delivered[name] or 0)+count then ready=false end
    end
    if ready then
      for name,count in pairs(oldest.bom) do remove_stock(q,name,count) r.delivered[name]=(r.delivered[name] or 0)+count end
      r.receipt=oldest.id
      for slot,o in pairs(r.slots) do if o.id==oldest.id then r.slots[slot]=nil end end
      changed=true
    end
  end
  if changed then publish(q) end
  if r.elapsed>=r.duration then r.done=true end
  script.raise_event(shift_event,{kind="tick"})
end)
