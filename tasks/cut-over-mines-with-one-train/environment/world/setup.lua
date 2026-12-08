local spawn={-265,-442}
local s,f=game.surfaces[1],game.forces.player
local p=assert(game.connected_players[1])
if p.controller_type==defines.controllers.cutscene then p.exit_cutscene() end
assert(p.teleport(assert(s.find_non_colliding_position("character",spawn,12,0.5)),s))
p.clear_cursor()
p.character.clear_items_inside()
local armor=p.get_inventory(defines.inventory.character_armor)
assert(armor.insert{name="power-armor-mk2",count=1}==1)
local grid=armor[1].grid
for _,name in ipairs{"fission-reactor-equipment","personal-roboport-mk2-equipment","battery-mk2-equipment","exoskeleton-equipment"} do
  local e=assert(grid.put{name=name})
  if e.max_energy>0 then e.energy=e.max_energy end
end
assert(p.insert{name="construction-robot",count=25}==25)
p.game_view_settings.show_entity_info=true
local robots=150
for _,port in ipairs(s.find_entities_filtered{force=f,name="roboport",area={{-295,-466},{-214,-409}}}) do
  robots=robots-port.get_inventory(defines.inventory.roboport_robot).insert{name="construction-robot",count=robots}
  if robots==0 then break end
end
assert(robots==0)
f.chart(s,{{-297,-478},{-81,-396}})
local old_mine={{-300,-1347},{-203,-1251}}
local receiving={{-287,-478},{-204,-429}}
local mill={{-212,-473},{-80,-397}}
for _,e in ipairs(s.find_entities_filtered{name="iron-ore",area=old_mine}) do e.amount=2 end
for _,e in ipairs(s.find_entities_filtered{name="iron-ore",area={{-8,-1278},{0,-1270}}}) do e.amount=8 end
local materials={["iron-ore"]=true,["iron-plate"]=true,["steel-plate"]=true,["iron-gear-wheel"]=true}
for _,area in ipairs{old_mine,receiving,mill} do
  for _,e in ipairs(s.find_entities_filtered{force=f,area=area,type={"transport-belt","underground-belt","splitter"}}) do
    for i=1,e.get_max_transport_line_index() do
      local line=e.get_transport_line(i)
      for name in pairs(materials) do
        local n=line.get_item_count(name)
        if n>0 then line.remove_item{name=name,count=n} end
      end
    end
  end
  for _,e in ipairs(s.find_entities_filtered{force=f,area=area,type={"inserter","mining-drill"}}) do
    if e.type=="inserter" and e.held_stack.valid_for_read and materials[e.held_stack.name] then e.held_stack.clear() end
  end
  for _,e in ipairs(s.find_entities_filtered{force=f,area=area,type={"container","logistic-container"}}) do
    local i=e.get_inventory(defines.inventory.chest)
    for name in pairs(materials) do
      local n=i.get_item_count(name)
      if n>0 then i.remove{name=name,count=n} end
    end
  end
end
for _,e in ipairs(s.find_entities_filtered{force=f,area=mill,type={"furnace","assembling-machine"}}) do
  local furnace=e.type=="furnace"
  e.get_inventory(furnace and defines.inventory.furnace_source or defines.inventory.assembling_machine_input).clear()
  e.get_inventory(furnace and defines.inventory.furnace_result or defines.inventory.assembling_machine_output).clear()
  e.crafting_progress=0
end
for _,t in ipairs(game.train_manager.get_trains{surface=s,force=f}) do
  for _,wagon in ipairs(t.cargo_wagons) do wagon.get_inventory(defines.inventory.cargo_wagon).clear() end
end
storage.incident_tick=game.tick
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()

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
    'delete_blueprint_record',
    'delete_blueprint_library',
    'reassign_blueprint',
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
    player.cheat_mode = false
    player.opened = nil
    group.add_player(player)
  end
  storage.actor_index = p.index
  storage.initial_player_count = #game.players
end
