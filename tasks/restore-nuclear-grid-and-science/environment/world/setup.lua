local s,f=game.surfaces.nauvis,game.forces.player
local p=assert(game.connected_players[1])
assert(not p.admin)
if not p.character then assert(p.create_character()) end
p.cheat_mode=false
p.clear_cursor()
p.character.clear_items_inside()
local armor=p.get_inventory(defines.inventory.character_armor)
armor.clear()
assert(armor.insert{name="power-armor-mk2",count=1}==1)
local grid=assert(armor[1].grid)
for _,name in ipairs({"fission-reactor-equipment","personal-roboport-mk2-equipment","battery-mk2-equipment","exoskeleton-equipment"}) do
  local equipment=assert(grid.put{name=name})
  equipment.energy=equipment.max_energy
end
assert(p.insert{name="construction-robot",count=25}==25)
p.teleport(assert(s.find_non_colliding_position("character",{146,-475},8,0.5)),s)
p.zoom=0.55
p.game_view_settings.show_entity_info=true
for i,name in ipairs({"express-transport-belt","bulk-inserter","pump","pipe","medium-electric-pole","repair-pack"}) do
  p.insert{name=name,count=10}
  p.set_quick_bar_slot(i,name)
end
local pump=assert(s.find_entity("pump",{46,-510.5}))
local circuit=pump.get_control_behavior()
circuit.circuit_condition={first_signal={type="fluid",name="lubricant"},comparator=">",constant=25000}
local arm=assert(s.find_entity("bulk-inserter",{83.5,-386.5}))
arm.set_filter(1,"copper-cable")
local request=assert(s.find_entity("requester-chest",{82.5,-386.5})).get_logistic_point(defines.logistic_member_index.logistic_container).get_section(1)
request.set_slot(1,{value={type="item",name="copper-cable",quality="normal"},min=240})
local acid_pump=assert(s.find_entity("pump",{105,-388.5}))
acid_pump.direction=defines.direction.west
for _,x in ipairs({135.5,136.5,137.5,162.5,163.5,164.5}) do
  assert(s.find_entity("pump",{x,-650})).direction=defines.direction.north
end
local cells=0
for _,reactor in pairs(s.find_entities_filtered{force=f,type="reactor"}) do
  local fuel=reactor.get_fuel_inventory()
  cells=cells+fuel.get_item_count("uranium-fuel-cell")
  fuel.clear()
end
assert(cells==400)
assert(p.insert{name="uranium-fuel-cell",count=cells}==cells)
for _,e in pairs(s.find_entities_filtered{force=f,type={"reactor","heat-pipe","heat-exchanger"}}) do e.temperature=575 end
local drained={"battery","electric-engine-unit","flying-robot-frame","utility-science-pack"}
for _,e in pairs(s.find_entities_filtered{force=f}) do
  local battery_works=e.position.y>=-396 and e.position.y<-375 and e.position.x>=83
  if e.type=="transport-belt" or e.type=="underground-belt" or e.type=="splitter" then
    for i=1,e.get_max_transport_line_index() do
      local line=e.get_transport_line(i)
      for _,n in ipairs(drained) do line.remove_item{name=n,count=10000} end
      if battery_works then line.remove_item{name="copper-plate",count=10000} end
    end
  elseif e.type=="assembling-machine" or e.type=="container" or e.type=="logistic-container" then
    for _,n in ipairs(drained) do e.remove_item{name=n,count=100000} end
    if e.type=="assembling-machine" then
      if battery_works then e.remove_item{name="copper-plate",count=100000} end
      local rec=e.get_recipe()
      if rec and (rec.name=="battery" or rec.name=="electric-engine-unit" or rec.name=="flying-robot-frame" or rec.name=="utility-science-pack") then
        e.crafting_progress=0
        e.bonus_progress=0
        e.products_finished=0
      end
    end
  elseif e.type=="inserter" and e.held_stack.valid_for_read then
    local item=e.held_stack.name
    for _,n in ipairs(drained) do if item==n then e.held_stack.clear(); break end end
    if battery_works and item=="copper-plate" then e.held_stack.clear() end
  end
  if e.fluidbox and e.position.x>=46 then
    e.remove_fluid{name="lubricant",amount=1000000}
  end
end
remote.call("yard_shift","start")
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()
storage.incident_tick=game.tick

do
  assert(script.active_mods.base == '2.0.77')
  local denied = {
    'import_blueprint_string','export_blueprint','alternative_copy','select_blueprint_entities','alt_select_blueprint_entities','open_item',
    'import_blueprint',
    'import_blueprints_filtered',
    'open_blueprint_library_gui',
    'open_blueprint_record',
    'grab_blueprint_record',
    'drop_blueprint_record',
    'reassign_blueprint',
    'delete_blueprint_record',
    'delete_blueprint_library',
    'copy_opened_blueprint',
    'copy_large_opened_blueprint',
    'cycle_blueprint_book_forwards',
    'cycle_blueprint_book_backwards',
    'add_permission_group',
    'delete_permission_group',
    'edit_permission_group',
    'import_permissions_string',
    'admin_action',
    'toggle_map_editor',
    'map_editor_action'
  }
  local allowed = {
    'copy',
    'activate_paste',
    'setup_blueprint',
    'setup_single_blueprint_record',
    'open_mod_item',
    'open_parent_of_opened_item',
    'copy_opened_item',
    'copy_large_opened_item'
  }
  local group = game.permissions.get_group('task-controls') or game.permissions.create_group('task-controls')
  for _, existing in pairs(game.permissions.groups) do
    for _, name in pairs(denied) do
      existing.set_allows_action(assert(defines.input_action[name], name), false)
    end
    for _, name in pairs(allowed) do
      existing.set_allows_action(assert(defines.input_action[name], name), true)
    end
  end
  for _, player in pairs(game.players) do
    if player.controller_type == defines.controllers.cutscene then
      player.exit_cutscene()
    end
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end
