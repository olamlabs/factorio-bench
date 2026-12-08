local s, f = game.surfaces[1], game.forces.player
f.get_item_production_statistics(s).clear()
f.get_fluid_production_statistics(s).clear()
remote.call("fortress_waves", "install")
storage.oil_incidents = nil
for _, pj in ipairs(storage.fortress.pumpjacks) do
  local well = assert(s.find_entity("crude-oil", pj.position))
  well.amount = 60000
end
for _, position in ipairs{{-25.5,162.5}, {-25.5,174.5}} do
  assert(s.create_entity{name="crude-oil",position=position,amount=425000})
end
local oil_stock = storage.fortress.mall.storage[10]
assert(oil_stock.insert{name="pipe-to-ground",count=24} == 24, "mall lacks space for underground pipes")
for _, chest in ipairs(storage.fortress.mall.storage) do
  local refineries = chest.get_item_count("oil-refinery")
  if refineries > 0 then chest.remove_item{name="oil-refinery",count=refineries} end
end
for _, e in pairs(s.find_entities_filtered{force=f}) do
  for i=1,e.fluids_count do
    local fluid=e.get_fluid(i)
    if fluid and fluid.name=="crude-oil" then e.set_fluid(i) end
  end
end
for _,e in pairs(s.find_entities_filtered{force=f}) do
  assert(e.get_fluid_count("crude-oil")==0,"undrained crude in "..e.name)
end
for _, t in ipairs(storage.fortress.tanks) do t.insert_fluid{name="crude-oil",amount=100} end
for _, e in pairs(s.find_entities_filtered{type="transport-belt",force=f}) do
  for i=1,2 do e.get_transport_line(i).remove_item{name="solid-fuel",count=100000} end
end
for _, b in ipairs(storage.pc_power.boilers) do
  b.get_fuel_inventory().clear()
  b.burner.remaining_burning_fuel = 0
  b.insert{name="solid-fuel",count=5}
end
storage.fortress_oil.priority.get_or_create_control_behavior().circuit_enable_disable = false
local wall_pump=storage.fortress.oil_pumps[1]
local tank=storage.fortress.tanks[2]
tank.get_or_create_control_behavior().read_contents=true
assert(wall_pump.get_wire_connector(defines.wire_connector_id.circuit_red,true).connect_to(tank.get_wire_connector(defines.wire_connector_id.circuit_red,true)))
local cb=wall_pump.get_or_create_control_behavior()
cb.circuit_enable_disable=true
cb.circuit_condition={first_signal={type="fluid",name="crude-oil"},comparator=">",constant=7000}
local east_lift = storage.fortress.oil_pumps[5]
east_lift.direction = defines.direction.south
for y = 189.5, 191.5 do
  assert(s.find_entity("pipe", {326.5, y}), "east bridge pipe missing").destroy()
end

do
  local circuit = {defines.wire_connector_id.circuit_red, defines.wire_connector_id.circuit_green}
  local seen, queue, head = {[storage.pc_evening.clock.unit_number] = true}, {storage.pc_evening.clock}, 1
  while queue[head] do
    local e = queue[head]
    head = head + 1
    e.minable, e.destructible, e.operable = false, false, false
    for _, id in ipairs(circuit) do
      local connector = e.get_wire_connector(id, false)
      for _, link in ipairs(connector and connector.connections or {}) do
        local other = link.target.owner
        if not seen[other.unit_number] then
          seen[other.unit_number] = true
          queue[#queue + 1] = other
        end
        if link.origin == defines.wire_origin.player and e.unit_number < other.unit_number then
          connector.disconnect_from(link.target, defines.wire_origin.player)
          assert(connector.connect_to(link.target, false, defines.wire_origin.script))
        end
      end
    end
  end
end

local p = game.players[1]
p.teleport({87,77})
p.zoom = 0.40
p.game_view_settings.show_entity_info = true
game.tick_paused = true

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
    'delete_blueprint_record',
    'delete_blueprint_library',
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
