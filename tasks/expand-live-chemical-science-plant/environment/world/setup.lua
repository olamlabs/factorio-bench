local spawn={105,-442}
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
for _,port in ipairs(s.find_entities_filtered{force=f,name="roboport",area={{55,-473},{195,-400}}}) do
  robots=robots-port.get_inventory(defines.inventory.roboport_robot).insert{name="construction-robot",count=robots}
  if robots==0 then break end
end
assert(robots==0)
f.chart(s,{{46,-821},{202,-386}})
for x=73.5,79.5 do
  assert(s.find_entity("express-transport-belt",{x,-444.5})).destroy()
end
assert(s.find_entity("big-electric-pole",{116,-514})).destroy()
assert(s.find_entity("accumulator",{116,-510})).energy=1200000
local sensor=assert(s.find_entity("express-transport-belt",{80.5,-444.5}))
for lane=1,2 do
  local line=sensor.get_transport_line(lane)
  line.clear()
  for i=0,3 do assert(line.insert_at(0.15+i*0.25,{name="chemical-science-pack",count=1})) end
end
local function clear_item(e,name)
  for i=1,e.get_max_transport_line_index() do
    local line=e.get_transport_line(i)
    local count=line.get_item_count(name)
    if count>0 then line.remove_item{name=name,count=count} end
  end
end
for _,e in ipairs(s.find_entities_filtered{force=f,area={{111,-506},{118,-463}},
    type={"transport-belt","underground-belt","splitter"}}) do
  clear_item(e,"steel-plate")
end
for _,e in ipairs(s.find_entities_filtered{force=f,area={{103,-463},{198,-441}},
    type={"transport-belt","underground-belt","splitter"}}) do
  clear_item(e,"engine-unit")
end
local recipes={["engine-unit"]=true,["chemical-science-pack"]=true}
for _,e in ipairs(s.find_entities_filtered{force=f,type="assembling-machine",area={{103,-462},{198,-438}}}) do
  local recipe=e.get_recipe()
  if recipe and recipes[recipe.name] then
    e.get_inventory(defines.inventory.assembling_machine_input).clear()
    e.get_inventory(defines.inventory.assembling_machine_output).clear()
    e.crafting_progress=0
  end
end
for _,e in ipairs(s.find_entities_filtered{force=f,type="inserter",area={{103,-462},{198,-438}}}) do
  if e.held_stack.valid_for_read and (e.held_stack.name=="engine-unit" or e.held_stack.name=="steel-plate") then
    e.held_stack.clear()
  end
end
for _,y in ipairs{-451.5,-450.5} do
  for x=195.5,198.5 do
    local chest=assert(s.create_entity{name="passive-provider-chest",position={x,y},force=f})
    assert(chest.insert{name="sulfur",count=2400}==2400)
  end
end
local function lock(e,full)
  e.minable,e.destructible=false,false
  if full then e.rotatable,e.operable=false,false end
end
for _,bay in ipairs{{54.5,-447.5,55.5,-444.5},{68.5,-470.5,69.5,-469.5}} do
  lock(assert(s.find_entity("constant-combinator",{bay[1],bay[2]})),true)
  for i=0,5 do
    for _,side in ipairs{-1,1} do
      lock(assert(s.find_entity("bulk-inserter",{bay[3]+2*i,bay[4]+side})),true)
      lock(assert(s.find_entities_filtered{position={bay[3]+2*i,bay[4]+2*side},force=f,type="container"}[1]),true)
    end
  end
end
for _,x in ipairs{53.5,56.5} do
  for _,sign in ipairs{-1,1} do
    for y=-817.5+(sign==-1 and 0 or 1),-797.5+(sign==-1 and 0 or 1),2 do
      lock(assert(s.find_entity("steel-chest",{x+sign*2,y})))
      lock(assert(s.find_entity("bulk-inserter",{x+sign,y})))
    end
  end
end
for _,name in ipairs{"roboport","logistic-robot","requester-chest","buffer-chest","active-provider-chest","beacon"} do
  f.recipes[name].enabled=false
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
