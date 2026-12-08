local D=defines.direction
local service_event=script.generate_event_name()
local KIT={["fast-transport-belt"]=8,["decider-combinator"]=2,["arithmetic-combinator"]=2,["medium-electric-pole"]=6}
local MATERIALS={"iron-plate","electronic-circuit","copper-cable","plastic-bar","steel-plate","iron-gear-wheel"}
local PRODUCTS={"transport-belt","inserter","burner-inserter","advanced-circuit","steel-chest"}
local DENIED={"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action","craft","cheat","stack_transfer","stack_split","inventory_transfer","inventory_split","fast_entity_transfer","fast_entity_split","drop_item"}

local function put(name,x,y,direction,operable)
  local f=storage.fab
  local e=assert(f.surface.create_entity{name=name,position={x,y},direction=direction or D.north,force="player"},name.." "..x..","..y)
  e.minable=false;e.destructible=false;e.rotatable=false;e.operable=operable or false
  f.fixed[#f.fixed+1]={entity=e,name=name,x=e.position.x,y=e.position.y,direction=e.direction,operable=e.operable}
  return e
end

local function label(text,x,y)
  rendering.draw_text{surface=storage.fab.surface,text=text,target={x,y},color={1,1,1},alignment="center",scale=.85}
end

local function signals(e,values)
  local b=e.get_or_create_control_behavior()
  while b.sections_count>0 do b.remove_section(1) end
  local s=b.add_section()
  local i=0
  for _,v in ipairs(values) do
    i=i+1;s.set_slot(i,{value={type=v[1],name=v[2],quality="normal"},min=v[3]})
  end
end

local function arm(x,y,d,filters,operable)
  local e=put("fast-inserter",x,y,d,operable)
  e.inserter_stack_size_override=1
  if filters then
    e.use_filters=true
    for i,v in ipairs(filters) do e.set_filter(i,v) end
  end
  return e
end

local function prepare(p)
  p.admin=false;p.cheat_mode=false
  p.permission_group=game.permissions.get_group("fab-builder")
  if p.index~=1 then
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    return
  end
  if storage.fab.kit_issued then return end
  if not p.character then p.create_character() end
  p.teleport({0,5});p.clear_items_inside()
  for k,n in pairs(KIT) do p.insert{name=k,count=n} end
  p.force.character_build_distance_bonus=30;p.force.character_reach_distance_bonus=30
  storage.fab.character=p.character;storage.fab.kit_issued=true
  for i,k in ipairs({"fast-transport-belt","decider-combinator","arithmetic-combinator","medium-electric-pole"}) do p.set_quick_bar_slot(i,k) end
  p.zoom=.65;p.force.chart(p.surface,{{-32,-32},{32,32}})
end

local function recipe_quota(product,count)
  local r=prototypes.recipe[product]
  local crafts=count/r.products[1].amount
  local ingredients={}
  for _,v in ipairs(r.ingredients) do ingredients[v.name]=v.amount*crafts end
  return ingredients
end

local function start_order(f,order)
  f.current=order
  local quota=recipe_quota(order.product,order.count)
  local gear=quota["iron-gear-wheel"] or 0
  signals(f.head,{{"item",order.product,order.count},{"virtual","signal-I",order.id}})
  local out={}
  for _,name in ipairs(MATERIALS) do if quota[name] then out[#out+1]={"item",name,quota[name]} end end
  signals(f.final_quota,out)
  signals(f.gear_quota,gear>0 and {{"item","iron-plate",2*gear}} or {})
  local raw={}
  for k,v in pairs(quota) do if k~="iron-gear-wheel" then raw[k]=v end end
  raw["iron-plate"]=(raw["iron-plate"] or 0)+2*gear
  for k,v in pairs(raw) do f.stock[k]=(f.stock[k] or 0)+v end
end

local function announce(f)
  local queued=f.orders[f.next+1]
  signals(f.future,queued and {{"virtual","signal-I",queued.id},{"item",queued.product,queued.count}} or {})
end

local function clear_order(f)
  signals(f.head,{})
  signals(f.final_quota,{})
  signals(f.gear_quota,{})
  signals(f.reset,{{"virtual","signal-Z",1}});signals(f.gear_reset,{{"virtual","signal-Z",1}})
end

local function configure(config)
  local f=storage.fab
  f.orders=config.orders;f.next=1;f.current=nil;f.receipt_id=0;f.stock={};f.age=0;f.events=config.events or {}
  f.boundaries={}
  for _,tick in ipairs(config.boundaries or {}) do f.boundaries[tick]=true end
  f.index=0;f.reset_until=60;f.distractors=config.distractors or {}
  f.surface.freeze_daytime=true;f.surface.daytime=0
  for i,e in ipairs(f.loads) do e.active=i==1 end
  for _,e in ipairs(f.assemblers) do e.set_recipe(nil);e.crafting_progress=0;e.products_finished=0
    for _,id in pairs({defines.inventory.assembling_machine_input,defines.inventory.assembling_machine_output,defines.inventory.assembling_machine_trash}) do local inv=e.get_inventory(id);if inv then inv.clear() end end
  end
  f.assemblers[1].set_recipe("iron-gear-wheel")
  for _,e in pairs(f.surface.find_entities_filtered{type="transport-belt"}) do for i=1,2 do e.get_transport_line(i).clear() end end
  for _,e in pairs(f.surface.find_entities_filtered{type="inserter"}) do e.held_stack.clear() end
  f.dispatch.clear_items_inside();f.fuel.clear_items_inside();f.fuel.insert{name="coal",count=24}
  f.fuel_arm.burner.inventory.clear();f.fuel_arm.burner.inventory.insert{name="coal",count=1};f.fuel_arm.burner.remaining_burning_fuel=0
  f.boiler.burner.inventory.clear();f.boiler.burner.remaining_burning_fuel=0
  for _,entity in pairs(f.surface.find_entities_filtered{type={"pipe","boiler","generator","storage-tank"}}) do
    for i=1,#entity.fluidbox do entity.fluidbox[i]=nil end
  end
  f.tank.fluidbox[1]={name="water",amount=25000}
  for _,e in ipairs(f.accs) do e.energy=5000000 end
  signals(f.receipt,{});clear_order(f);announce(f)
end

local function demo()
  configure{orders={{id=1,product="transport-belt",count=6,at=60},{id=2,product="inserter",count=4,at=1000},{id=3,product="burner-inserter",count=3,at=1045},{id=4,product="advanced-circuit",count=3,at=1090},{id=5,product="steel-chest",count=2,at=5400}},
    events={{at=1000,daytime=0,radars=2},{at=1200,daytime=.5,radars=2},{at=2080,daytime=.5,radars=3},{at=2400,daytime=.5,radars=2},{at=5200,daytime=0,radars=1}},
    distractors={{at=300,item="steel-plate",count=4},{at=1100,item="iron-plate",count=6},{at=1500,item="plastic-bar",count=4}}}
end

script.on_init(function()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.width=128;settings.height=128
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  s.map_gen_settings=settings
  s.request_to_generate_chunks({0,0},2);s.force_generate_chunk_requests()
  s.always_day=false
  for _,e in pairs(s.find_entities()) do if e.type~="character" then e.destroy() end end
  local tiles={}
  for x=-60,60 do for y=-45,45 do tiles[#tiles+1]={name="refined-concrete",position={x,y}} end end
  s.set_tiles(tiles);s.peaceful_mode=true;game.map_settings.enemy_expansion.enabled=false
  game.forces.player.research_all_technologies();game.forces.player.inserter_stack_size_bonus=0
  local group=game.permissions.create_group("fab-builder")
  for _,g in pairs(game.permissions.groups) do for _,name in ipairs(DENIED) do g.set_allows_action(assert(defines.input_action[name]),false) end end
  local f={surface=s,fixed={},kit=KIT,accs={},assemblers={},materials=MATERIALS,products=PRODUCTS}
  storage.fab=f
  for x=-10,9 do
    if x< -5 or x>2 then
      local e=put("fast-transport-belt",x+.5,-4.5,D.east)
      if x==-9 then f.feed=e end
    end
    if x>-10 then put("fast-transport-belt",x+.5,3.5,D.west) end
  end
  put("fast-transport-belt",10.5,-4.5,D.south)
  put("fast-transport-belt",-9.5,3.5,D.north)
  for y=-4,2 do
    put("fast-transport-belt",10.5,y+.5,D.south)
    put("fast-transport-belt",-9.5,y+.5,D.north)
  end
  put("fast-transport-belt",10.5,3.5,D.west)
  f.assemblers[1]=put("assembling-machine-3",-5.5,-1.5,D.north,false)
  f.assemblers[2]=put("assembling-machine-3",4.5,-1.5,D.north,true)
  f.gear_in=arm(-5.5,-3.5,D.north,{},true)
  f.gear_out=arm(-5.5,.5,D.north,{"iron-gear-wheel"},false)
  put("fast-transport-belt",-5.5,1.5,D.south)
  put("fast-transport-belt",-5.5,2.5,D.south)
  f.final_in=arm(4.5,-3.5,D.north,nil,true)
  f.final_out=arm(4.5,.5,D.north,PRODUCTS)
  f.dispatch=put("steel-chest",4.5,1.5,D.north,false)
  f.head=put("constant-combinator",1.5,-7.5);label("HEAD: ID + PRODUCT",1.5,-8.5)
  f.future=put("constant-combinator",7.5,-7.5);label("NEXT",7.5,-8.5)
  f.receipt=put("constant-combinator",9.5,-7.5);label("RECEIPT",9.5,-8.5)
  f.gear_quota=put("constant-combinator",-6.5,-7.5);label("GEAR INPUT QUOTA",-6.5,-8.5)
  f.final_quota=put("constant-combinator",4.5,-7.5);label("FINAL INPUT QUOTA",4.5,-8.5)
  f.reset=put("constant-combinator",-.5,-7.5);label("RESET Z",-.5,-8.5)
  f.gear_reset=put("constant-combinator",-4.5,-7.5);label("RESET Z",-4.5,-8.5)
  label("GEARS",-5.5,.5);label("SET RECIPE",4.5,.5);label("DISPATCH",6.5,2.5)
  label("MIXED FEED",-11,-5)
  for _,p in ipairs({{-12,-9},{0,-11},{12,-9},{-12,6},{0,8},{12,6},{24,6},{24,-6},{24,-18}}) do put("substation",p[1],p[2]) end
  for y=-14,-8,3 do for x=17,23,3 do put("solar-panel",x+.5,y+.5) end end
  for x=14,23,3 do
    local a=put("accumulator",x,-3);f.accs[#f.accs+1]=a
    a.get_or_create_control_behavior().output_signal={type="virtual",name="signal-A"}
  end
  f.loads={put("radar",18.5,2.5),put("radar",22.5,2.5),put("radar",26.5,2.5)}
  f.boiler=put("boiler",26.5,-5)
  f.tank=put("storage-tank",31.5,-3.5)
  put("pipe",28.5,-4.5);put("pipe",29.5,-4.5)
  put("pipe",26.5,-6.5);put("pipe",26.5,-7.5)
  f.engine=put("steam-engine",26.5,-10.5)
  f.fuel=put("steel-chest",26.5,-2.5)
  f.fuel_arm=put("burner-inserter",26.5,-3.5,D.south,true)
  local red=defines.wire_connector_id.circuit_red
  assert(f.accs[4].get_wire_connector(red,true).connect_to(f.fuel_arm.get_wire_connector(red,true)))
  f.fuel_arm.get_or_create_control_behavior().circuit_enable_disable=true
  f.fuel_arm.get_control_behavior().circuit_condition={first_signal={type="virtual",name="signal-A"},comparator=">",constant=100}
  f.fuel_arm.burner.inventory.insert{name="coal",count=1}
  label("FINITE COAL",26.5,-1.5);label("GRID LOAD",18.5,4)
  for _,record in ipairs(f.fixed) do
    local copper=record.entity.get_wire_connector(defines.wire_connector_id.pole_copper,false)
    if copper then
      record.copper={}
      for _,connection in pairs(copper.connections) do record.copper[#record.copper+1]=connection.target.owner.unit_number end
    end
  end
  demo()
  game.tick_paused=true
end)

script.on_event(defines.events.on_player_created,function(event) prepare(game.get_player(event.player_index)) end)

script.on_event(defines.events.on_tick,function()
  local f=storage.fab
  if not f.orders then return end
  f.age=f.age+1
  for _,v in ipairs(f.events) do
    if v.at==f.age then
      f.surface.daytime=v.daytime
      for i,e in ipairs(f.loads) do e.active=i<=v.radars end
      script.raise_event(service_event,{kind="grid"})
    end
  end
  for _,v in ipairs(f.distractors) do if v.at==f.age then f.stock[v.item]=(f.stock[v.item] or 0)+v.count end end
  if not f.current and f.orders[f.next] and f.age>=f.reset_until and f.age>=f.orders[f.next].at then
    signals(f.reset,{});signals(f.gear_reset,{})
    script.raise_event(service_event,{kind="order"})
    start_order(f,f.orders[f.next]);announce(f)
  end
  if f.age%8==0 then
    for _=1,#MATERIALS do
      f.index=f.index%#MATERIALS+1
      local k=MATERIALS[f.index]
      if (f.stock[k] or 0)>0 then
        local lane=f.age%16==0 and 1 or 2
        if f.feed.get_transport_line(lane).insert_at_back{name=k,count=1} then
          f.stock[k]=f.stock[k]-1
          script.raise_event(service_event,{kind="delivery"})
        end
        break
      end
    end
  end
  local o=f.current
  if o and f.dispatch.get_item_count(o.product)>=o.count then
    f.dispatch.remove_item{name=o.product,count=o.count}
    f.receipt_id=o.id
    signals(f.receipt,{{"virtual","signal-I",o.id}})
    f.next=f.next+1;f.current=nil;f.reset_until=f.age+45
    clear_order(f);announce(f)
    script.raise_event(service_event,{kind="receipt",order=o})
  end
  if f.boundaries[f.age] then script.raise_event(service_event,{kind="boundary"}) end
end)

remote.add_interface("fab",{prepare=function(i) prepare(game.get_player(i)) end,configure=configure,demo=demo,service_event=function() return service_event end})
