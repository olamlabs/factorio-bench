local s = game.surfaces[1]
local p = game.players[1]
if p.controller_type == defines.controllers.cutscene then p.exit_cutscene() end
if not p.character then p.create_character() end
p.admin=false
p.cheat_mode=false
s.request_to_generate_chunks({0, 0}, 3)
s.force_generate_chunk_requests()
for _, e in pairs(s.find_entities()) do if e.type ~= "character" then e.destroy() end end
local tiles = {}
for x = -48, 47 do for y = -48, 47 do
  tiles[#tiles+1] = {name="refined-concrete", position={x,y}}
end end
for x = -14, -11 do for y = 1, 4 do
  tiles[#tiles+1] = {name="water", position={x,y}}
end end
s.set_tiles(tiles)
s.always_day = true
s.peaceful_mode = true
p.force.research_all_technologies()
p.force.character_build_distance_bonus = 20
p.force.character_reach_distance_bonus = 20
p.clear_items_inside()
p.teleport({0.5,13.5}, s)
p.zoom = 0.5
storage.nuclear = {characters={[p.index]=p.character}, character_units={[p.index]=p.character.unit_number}, scaffold={}, tanks={}, heat={}, steam={}, turbines={}, violation=false}
local n = storage.nuclear
local function put(name,x,y,d)
  local e = assert(s.create_entity{name=name, position={x,y}, direction=d or 0, force=p.force}, name)
  e.minable = false
  e.destructible = false
  e.rotatable = false
  e.operable = false
  n.scaffold[e.unit_number] = {entity=e, name=name, x=e.position.x, y=e.position.y, direction=e.direction}
  return e
end
n.reactor = put("nuclear-reactor",0.5,8.5)
n.reactor.get_or_create_control_behavior().read_fuel = true
n.reactor.get_or_create_control_behavior().read_temperature = true
n.heat[#n.heat+1] = n.reactor
n.fuel = put("steel-chest",-3.5,8.5)
n.fuel.insert{name="uranium-fuel-cell",count=200}
n.spent = put("steel-chest",4.5,8.5)
local function heat(x,y)
  n.heat[#n.heat+1] = put("heat-pipe",x,y)
end
heat(0.5,5.5)
heat(0.5,4.5)
for x=-4.5,4.5 do heat(x,3.5) end
for _,x in ipairs{-4.5,-1.5,1.5,4.5} do
  local e=put("heat-exchanger",x,2)
  n.heat[#n.heat+1]=e
  n.steam[#n.steam+1]=e
  n.steam[#n.steam+1]=put("pipe",x,0.5)
end
n.water_pump=put("offshore-pump",-10.5,2.5,defines.direction.west)
for x=-9.5,-6.5 do n.steam[#n.steam+1]=put("pipe",x,2.5) end
for x=-4.5,20.5 do n.steam[#n.steam+1]=put("pipe",x,-0.5) end
for _,x in ipairs{-4.5,-1.5,1.5,4.5,7.5,10.5,13.5,16.5} do
  n.steam[#n.steam+1]=put("pipe",x,-1.5)
  local e=put("steam-turbine",x,-4.5)
  n.turbines[#n.turbines+1]=e
  n.steam[#n.steam+1]=e
end
for _,x in ipairs{10.5,13.5,16.5,19.5} do
  n.steam[#n.steam+1]=put("pipe",x-1,0.5)
  n.steam[#n.steam+1]=put("pipe",x-1,1.5)
  local e=put("storage-tank",x,3.5)
  n.tanks[#n.tanks+1]=e
  n.steam[#n.steam+1]=e
end
n.output = put("substation",0,-9)
put("substation",14,-9)
n.solar = put("solar-panel",-11.5,11.5)
put("solar-panel",-11.5,15.5)
n.control = put("small-electric-pole",-9.5,12.5)
for _,item in ipairs{{"small-electric-pole",24},{"fast-inserter",2},{"decider-combinator",4},{"arithmetic-combinator",4},{"constant-combinator",2},{"small-lamp",8}} do
  p.insert{name=item[1], count=item[2]}
end
for i,name in ipairs{"fast-inserter","decider-combinator","small-electric-pole","arithmetic-combinator","constant-combinator","small-lamp"} do
  p.set_quick_bar_slot(i,name)
end
local group=game.permissions.create_group("plant-operator")
for _,g in pairs(game.permissions.groups) do
  for _,name in ipairs{"import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action","stack_transfer","stack_split","inventory_transfer","inventory_split","fast_entity_transfer","fast_entity_split","drop_item","craft"} do
    g.set_allows_action(defines.input_action[name],false)
  end
  for _,name in ipairs{"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"} do
    g.set_allows_action(defines.input_action[name],true)
  end
end
group.add_player(p)
return "nuclear plant ready"
