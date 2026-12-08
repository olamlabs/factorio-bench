local surface = game.surfaces[1]
local player = game.players[1]
if player.controller_type == defines.controllers.cutscene then player.exit_cutscene() end
surface.request_to_generate_chunks({0,0},3)
surface.force_generate_chunk_requests()
for _, entity in pairs(surface.find_entities_filtered{area={{-64,-64},{64,64}}}) do
  if entity.type ~= "character" then entity.destroy() end
end
local tiles = {}
for x=-64,63 do
  for y=-64,63 do
    local name = "stone-path"
    if x>=-17 and x<17 and y>=-12 and y<12 then
      name = "refined-concrete"
    elseif x>=-18 and x<=17 and y>=-13 and y<=12 then
      name = "refined-hazard-concrete-left"
    end
    tiles[#tiles+1]={name=name,position={x,y}}
  end
end
surface.set_tiles(tiles)
surface.always_day=true
surface.peaceful_mode=true
game.map_settings.pollution.enabled=false
game.forces.enemy.kill_all_units()
player.force.research_all_technologies()
player.clear_items_inside()
player.teleport({-.5,4.5})
player.zoom=0.65
player.admin=false
local permissions=game.permissions.create_group("plant-engineer")
local denied={"craft","import_blueprint_string","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}
local export_denied={"export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item"}
for _,group in pairs(game.permissions.groups) do
  for _,name in ipairs(denied) do group.set_allows_action(defines.input_action[name],false) end
  for _,name in ipairs(export_denied) do group.set_allows_action(assert(defines.input_action[name],name),false) end
  for _,name in ipairs({"copy","activate_paste","setup_blueprint","setup_single_blueprint_record"}) do group.set_allows_action(defines.input_action[name],true) end
end
player.permission_group=permissions
local task={variant=false,seed=160,character_id=player.character.unit_number,fixtures={},denied=denied}
remote.call('fuel-plant-audit','begin')
local function fixture(name,x,y,label)
  local entity=surface.create_entity{name=name,position={x,y},force=player.force}
  entity.minable=false
  entity.destructible=false
  task.fixtures[#task.fixtures+1]={name=name,position={x,y},id=entity.unit_number,label=label}
  return entity
end
fixture("steel-chest",-17.5,-8.5,"U-235 catalyst").insert{name="uranium-235",count=task.seed}
local feeds={
  ore={item="uranium-238",rate=300,chest=fixture("steel-chest",-17.5,-3.5,"U-238 feed")},
  iron={item="iron-plate",rate=100,chest=fixture("steel-chest",-17.5,1.5,"Iron plate feed")},
  solid={item="solid-fuel",rate=100,chest=fixture("steel-chest",-17.5,6.5,"Solid fuel feed")},
}
for key,feed in pairs(feeds) do
  feed.chest.insert{name=feed.item,count=key=="ore" and 96 or feed.rate}
end
local dispatch={
  ["uranium-fuel-cell"]=fixture("steel-chest",17.5,-5.5,"Fuel cell dispatch"),
  ["nuclear-fuel"]=fixture("steel-chest",17.5,5.5,"Nuclear fuel dispatch"),
}
local supply=fixture("electric-energy-interface",0,17,"Site supply")
supply.energy=supply.electric_buffer_size
fixture("substation",-8,14)
fixture("substation",8,14)
task.kit={centrifuge=6,["assembling-machine-3"]=10,["bulk-inserter"]=120,["long-handed-inserter"]=30,["steel-chest"]=40,["transport-belt"]=400,["underground-belt"]=100,splitter=40,["medium-electric-pole"]=40,["arithmetic-combinator"]=30,["decider-combinator"]=30,["constant-combinator"]=20,["power-switch"]=8,["small-lamp"]=10,roboport=2,["active-provider-chest"]=50,["requester-chest"]=50,["passive-provider-chest"]=20,["storage-chest"]=8}
for name,count in pairs(task.kit) do player.insert{name=name,count=count} end
player.insert{name='construction-robot',count=100}
player.insert{name='logistic-robot',count=24}
for slot,name in ipairs({"centrifuge","bulk-inserter","steel-chest","medium-electric-pole","assembling-machine-3","transport-belt","underground-belt","splitter","arithmetic-combinator","long-handed-inserter"}) do player.set_quick_bar_slot(slot,name) end
for slot,name in ipairs({'roboport','construction-robot','active-provider-chest','requester-chest','passive-provider-chest','logistic-robot','storage-chest'}) do player.set_quick_bar_slot(slot+10,name) end
player.force.chart(surface,{{-40,-30},{40,30}})
remote.call('fuel-plant-audit','configure',task,feeds,dispatch)
return "plant setup complete"
