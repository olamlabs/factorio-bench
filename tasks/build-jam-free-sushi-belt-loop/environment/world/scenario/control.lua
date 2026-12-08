local shift=require("shift")
local ITEMS={"space-science-pack","utility-science-pack","production-science-pack","military-science-pack","chemical-science-pack","logistic-science-pack","automation-science-pack","low-density-structure","processing-unit","advanced-circuit","electronic-circuit","rocket-fuel"}
local DENIED={"craft","import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item","import_blueprint","import_blueprints_filtered","open_blueprint_library_gui","open_blueprint_record","grab_blueprint_record","drop_blueprint_record","delete_blueprint_record","delete_blueprint_library","reassign_blueprint","copy_opened_blueprint","copy_large_opened_blueprint","cycle_blueprint_book_forwards","cycle_blueprint_book_backwards","add_permission_group","delete_permission_group","edit_permission_group","import_permissions_string","admin_action","toggle_map_editor","map_editor_action"}
local KIT={["express-transport-belt"]=500,["fast-transport-belt"]=64,["express-underground-belt"]=80,["express-splitter"]=64,["fast-inserter"]=32,["inserter"]=32,["medium-electric-pole"]=40,["arithmetic-combinator"]=24,["decider-combinator"]=24,["constant-combinator"]=24}
local function fixed(name,x,y,direction)
  local e=game.surfaces[1].create_entity{name=name,position={x+0.5,y+0.5},direction=direction or 0,force="player"}
  e.minable=false;e.destructible=false;e.operable=false;e.rotatable=false
  local q=storage.network
  q.fixed[#q.fixed+1]={entity=e,name=name,x=e.position.x,y=e.position.y,direction=e.direction}
  q.boundary[e.unit_number]=true
  return e
end
local function prepare_player(p)
  p.admin=false
  p.cheat_mode=false
  if p.index~=1 then p.clear_items_inside();p.set_controller{type=defines.controllers.spectator};return end
  if not p.character then p.create_character() end
  p.teleport({4.5,6.5});p.clear_items_inside()
  storage.network.character=storage.network.character or p.character
  storage.network.character_unit=storage.network.character_unit or p.character.unit_number
  if p.index==1 then
    for name,count in pairs(KIT) do p.insert{name=name,count=count} end
    local armor=p.get_inventory(defines.inventory.character_armor)[1]
    armor.set_stack{name="power-armor-mk2",count=1}
    local grid=armor.grid
    grid.put{name="fission-reactor-equipment"}
    for i=1,4 do grid.put{name="personal-roboport-mk2-equipment"} end
    for i=1,2 do grid.put{name="battery-mk2-equipment"} end
    for _,equipment in pairs(grid.equipment) do equipment.energy=equipment.max_energy end
    p.insert{name="construction-robot",count=100}
  end
  for i,name in ipairs({"express-transport-belt","express-underground-belt","express-splitter","fast-inserter","medium-electric-pole","decider-combinator","arithmetic-combinator","constant-combinator","inserter","fast-transport-belt"}) do p.set_quick_bar_slot(i,name) end
  p.zoom=0.4;p.permission_group=game.permissions.get_group("network-builder")
  p.force.chart(p.surface,{{-64,-48},{64,64}})
end
script.on_init(function()
  local s=game.surfaces[1]
  local settings=s.map_gen_settings
  settings.width=128;settings.height=128
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  s.map_gen_settings=settings;s.request_to_generate_chunks({0,0},4);s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do if e.valid and e.type~="character" then e.destroy() end end
  local tiles={}
  for x=-64,63 do for y=-64,63 do tiles[#tiles+1]={name="refined-concrete",position={x,y}} end end
  s.set_tiles(tiles);s.always_day=true;s.peaceful_mode=true
  game.forces.player.research_all_technologies()
  game.forces.player.inserter_stack_size_bonus=0
  game.permissions.create_group("network-builder")
  for _,group in pairs(game.permissions.groups) do for _,name in ipairs(DENIED) do group.set_allows_action(defines.input_action[name],false) end end
  storage.network={items=ITEMS,kit=KIT,fixed={},boundary={},sources={},consumers={},sinks={},injected={},delivered={},built={},epoch=0,mode={missing={},stopped={},periods={},duties={}}}
  local q=storage.network
  for i,item in ipairs(ITEMS) do
    q.sources[i]=fixed("express-transport-belt",-19,-10+3*(i-1),defines.direction.east)
    q.sinks[i]=fixed("steel-chest",-10+3*(i-1),-18)
    q.sinks[i].get_inventory(defines.inventory.chest).set_bar(2)
    q.consumers[i]=fixed("fast-inserter",-10+3*(i-1),-17,defines.direction.south)
    q.consumers[i].set_filter(1,item);q.consumers[i].use_filters=true;q.consumers[i].inserter_stack_size_override=1
    q.injected[i]=0;q.delivered[i]=0
    rendering.draw_sprite{surface=s,sprite="item/"..item,target={-20.5,-9.5+3*(i-1)},x_scale=0.8,y_scale=0.8}
    rendering.draw_sprite{surface=s,sprite="item/"..item,target={-9.5+3*(i-1),-19.5},x_scale=0.8,y_scale=0.8}
  end
  q.checkpoint=fixed("express-transport-belt",-16,-16,defines.direction.east)
  for _,p in ipairs({{-24,-11},{-24,7},{-24,25},{-11,-23},{7,-23},{25,-23}}) do fixed("substation",p[1],p[2]) end
  q.power=fixed("electric-energy-interface",-28,-11)
  q.power.power_production=100000000;q.power.electric_buffer_size=100000000
  rendering.draw_rectangle{surface=s,left_top={-18,-16},right_bottom={31,29},color={0.2,0.8,1},width=3,filled=false}
  rendering.draw_text{surface=s,text="12-ITEM NETWORK: BUILD ALL ROUTING",target={6,30},color={0.2,0.8,1},scale=1,alignment="center"}
  shift.start_demo()
  game.tick_paused=true
end)
script.on_event(defines.events.on_player_created,function(e) prepare_player(game.get_player(e.player_index)) end)
local function record_build(event)
  local e=event.entity
  if e and e.valid and e.unit_number then storage.network.built[e.unit_number]=true end
end
script.on_event(defines.events.on_built_entity,record_build)
script.on_event(defines.events.on_robot_built_entity,record_build)
script.on_event(defines.events.on_tick,function(event)
  local q=storage.network
  local tick=event.tick-q.epoch
  for i,item in ipairs(ITEMS) do
    q.consumers[i].active=not q.mode.stopped[i] and ((tick+i*17)%240<(q.mode.duties[i] or 240))
    local inv=q.sinks[i].get_inventory(defines.inventory.chest)
    q.delivered[i]=q.delivered[i]+inv.get_item_count(item);inv.clear()
    if tick%(q.mode.periods[i] or 24)==0 and not q.mode.missing[i] then
      if q.sources[i].get_transport_line(1).insert_at_back{name=item,count=1} then q.injected[i]=q.injected[i]+1 end
    end
  end
  shift.tick(q)
end)
remote.add_interface("sushi",{
  prepare_player=function(index) prepare_player(game.get_player(index)) end,
  info=function() return storage.network end,
  set_mode=function(mode)
    shift.stop_demo()
    shift.apply(storage.network,mode)
  end
})
