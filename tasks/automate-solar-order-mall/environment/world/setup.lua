local SOLAR=17
local BANK=1
local s=game.surfaces[1]
local p=game.players[1]
if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
if not p.character then p.create_character() end
s.request_to_generate_chunks({0,0},2)
s.force_generate_chunk_requests()
for _,e in pairs(s.find_entities()) do if e~=p.character then e.destroy() end end
local tiles={}
for x=-40,40 do for y=-30,30 do tiles[#tiles+1]={name="refined-concrete",position={x,y}} end end
s.set_tiles(tiles)
s.always_day=true
s.peaceful_mode=true
game.map_settings.enemy_expansion.enabled=false
for _,technology in pairs(p.force.technologies) do technology.researched=true end
p.force.character_build_distance_bonus=30
p.force.character_reach_distance_bonus=30
p.teleport({0,6})
p.zoom=0.75
p.cheat_mode=false
p.admin=false
local denied={"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action","craft","cheat","stack_transfer","stack_split","inventory_transfer","inventory_split","fast_entity_transfer","fast_entity_split","drop_item"}
local group=game.permissions.create_group("mall-operator")
for _,g in pairs(game.permissions.groups) do
  for _,name in ipairs(denied) do g.set_allows_action(defines.input_action[name],false) end
  for _,name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"}) do g.set_allows_action(defines.input_action[name],true) end
end
group.add_player(p)
local q={fixed={},machines={},sources={},buffers={},boards={},inserters={},trash={},inventory_entities={},force=p.force,surface=s,character_unit=p.character.unit_number,
  products={"inserter","transport-belt","assembling-machine-1"},intermediates={"iron-gear-wheel","electronic-circuit"},raws={"iron-plate","copper-cable"},
  kit={["decider-combinator"]=30,["arithmetic-combinator"]=16,["constant-combinator"]=8,["small-electric-pole"]=20,["small-lamp"]=12}}
storage.mall=q
local function put(name,x,y,direction,operable)
  local e=s.create_entity{name=name,position={x,y},direction=direction,force=p.force}
  assert(e,name)
  e.minable=false e.destructible=false e.rotatable=false e.operable=operable or false
  q.fixed[#q.fixed+1]={entity=e,name=name,position=e.position,direction=e.direction,operable=e.operable}
  if e.type=="container" or e.type=="infinity-container" or e.type=="assembling-machine" then q.inventory_entities[#q.inventory_entities+1]=e end
  return e
end
local function arm(name,x,y,direction,filters,stack)
  local e=put(name,x,y,direction)
  e.inserter_stack_size_override=stack
  if filters then e.use_filters=true for i,item in ipairs(filters) do e.set_filter(i,item) end end
  q.inserters[#q.inserters+1]=e
  return e
end
local function source(x,y,item)
  local e=put("infinity-chest",x,y)
  e.set_infinity_container_filter(1,{name=item,count=200,mode="at-least"})
  q.sources[#q.sources+1]={entity=e,item=item}
end
local function trash(x,y)
  local e=put("infinity-chest",x,y)
  e.remove_unfiltered_items=true
  q.trash[#q.trash+1]=e
end
q.machines[1]=put("assembling-machine-3",-2.5,-2.5,nil,true)
q.machines[2]=put("assembling-machine-3",5.5,-2.5,nil,true)
q.machines[3]=put("assembling-machine-3",1.5,1.5,nil,true)
source(-2.5,-5.5,"iron-plate")
source(4.5,-5.5,"iron-plate")
source(6.5,-5.5,"copper-cable")
source(1.5,-1.5,"iron-plate")
arm("bulk-inserter",-2.5,-4.5,defines.direction.north,{"iron-plate"},12)
arm("bulk-inserter",4.5,-4.5,defines.direction.north,{"iron-plate"},12)
arm("bulk-inserter",6.5,-4.5,defines.direction.north,{"copper-cable"},12)
arm("bulk-inserter",1.5,-0.5,defines.direction.north,{"iron-plate"},12)
q.buffers[1]=put("steel-chest",-2.5,0.5)
q.buffers[2]=put("steel-chest",5.5,0.5)
arm("bulk-inserter",-2.5,-0.5,defines.direction.north,{"iron-gear-wheel"},2)
arm("bulk-inserter",5.5,-0.5,defines.direction.north,{"electronic-circuit"},2)
arm("long-handed-inserter",-0.5,0.5,defines.direction.west,nil,3)
arm("long-handed-inserter",3.5,0.5,defines.direction.east,nil,3)
q.dispatch=put("steel-chest",0.5,4.5)
arm("bulk-inserter",0.5,3.5,defines.direction.north,q.products,1)
trash(2.5,4.5)
arm("bulk-inserter",2.5,3.5,defines.direction.north,{"iron-plate","iron-gear-wheel","electronic-circuit"},12)
trash(-5.5,-2.5)
arm("bulk-inserter",-4.5,-2.5,defines.direction.east,q.raws,12)
trash(8.5,-2.5)
arm("bulk-inserter",7.5,-2.5,defines.direction.west,q.raws,12)
q.solar={} q.bank={}
for i=0,SOLAR-1 do q.solar[#q.solar+1]=put("solar-panel",18.5+3*(i%6),-10.5-3*math.floor(i/6)) end
for i=0,BANK-1 do
  local a=put("accumulator",17+2*(i%6),-3+3*math.floor(i/6))
  a.energy=a.electric_buffer_size
  q.bank[#q.bank+1]=a
end
for _,v in ipairs({{15,-7},{27,-7}}) do put("substation",v[1],v[2]) end
for _,v in ipairs({{-8.5,-5.5},{1.5,-7.5},{11.5,1.5},{-20.5,7.5},{-12.5,7.5},{-4.5,7.5},{3.5,7.5},{11.5,7.5},{-12.5,21.5},{-4.5,21.5},{3.5,21.5},{11.5,21.5}}) do put("substation",v[1],v[2]) end
for i,x in ipairs({-14.5,-10.5,-6.5}) do q.boards[i]=put("constant-combinator",x,0.5) end
q.receipt=put("constant-combinator",-18.5,6.5)
q.raw=put("constant-combinator",11.5,5.5)
q.reset=put("constant-combinator",-18.5,0.5)
local r=defines.wire_connector_id.circuit_red
local g=defines.wire_connector_id.circuit_green
local function wire(a,b,color) assert(a.get_wire_connector(color,true).connect_to(b.get_wire_connector(color,true))) end
q.stock_ports={}
for i,x in ipairs({-7.5,0.5,8.5}) do
  q.stock_ports[i]=put("medium-electric-pole",x,6.5)
  if i>1 then wire(q.stock_ports[i-1],q.stock_ports[i],r) wire(q.stock_ports[i-1],q.stock_ports[i],g) end
end
for _,e in ipairs({q.buffers[1],q.buffers[2],q.dispatch}) do e.get_or_create_control_behavior().read_contents=true end
wire(q.buffers[1],q.stock_ports[1],r)
wire(q.buffers[2],q.stock_ports[3],r)
wire(q.raw,q.stock_ports[3],g)
q.machine_ports={}
for i,v in ipairs({{-5.5,1.5},{8.5,-0.5},{4.5,4.5}}) do
  q.machine_ports[i]=put("medium-electric-pole",v[1],v[2])
  wire(q.machines[i],q.machine_ports[i],g)
end
q.dispatch_port=put("medium-electric-pole",-3.5,4.5)
wire(q.dispatch,q.dispatch_port,r)
for _,record in ipairs(q.fixed) do
  local e=record.entity
  if e.type=="inserter" then
    record.filters={}
    for i=1,e.filter_slot_count do record.filters[i]=e.get_filter(i) or false end
    record.use_filters=e.use_filters record.filter_mode=e.inserter_filter_mode record.stack=e.inserter_stack_size_override
    local cb=e.get_or_create_control_behavior()
    local settings={}
    for _,key in ipairs({"circuit_condition","circuit_enable_disable","connect_to_logistic_network","logistic_condition","circuit_read_hand_contents","circuit_hand_read_mode","circuit_set_filters","circuit_set_stack_size","circuit_stack_control_signal"}) do settings[key]=cb[key] end
    record.control=helpers.table_to_json(settings)
  end
end
p.clear_items_inside()
for name,count in pairs(q.kit) do p.insert{name=name,count=count} end
for i,name in ipairs({"decider-combinator","arithmetic-combinator","constant-combinator","small-electric-pole","small-lamp"}) do p.set_quick_bar_slot(i,name) end
for i,e in ipairs(q.boards) do rendering.draw_text{text="SLOT "..i,surface=s,target={e.position.x,-0.8},alignment="center",color={1,1,1},scale=0.7} end
for _,v in ipairs({{"RESET Z",q.reset},{"RECEIPT I",q.receipt},{"RAW",q.raw},{"DISPATCH",q.dispatch}}) do rendering.draw_text{text=v[1],surface=s,target={v[2].position.x,v[2].position.y-1},alignment="center",color={1,1,1},scale=0.7} end
remote.call("mall","start_demo")
return "two-stage recipe mall ready"
