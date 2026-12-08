local p = game.players[1]
local spawn = {7.5, 23.5}
p.teleport(assert(p.surface.find_non_colliding_position('character', spawn, 4, 0.2)))
p.zoom = 0.48
p.game_view_settings.show_entity_info = true
p.surface.daytime = 0.05
for i, name in ipairs({'transport-belt', 'underground-belt', 'splitter', 'electric-mining-drill', 'steel-furnace', 'inserter', 'fast-inserter', 'medium-electric-pole', 'small-lamp', 'coal'}) do
  p.set_quick_bar_slot(i, name)
end

do
  local s, f, d = p.surface, p.force, defines.direction
  local function belt(x, y, direction)
    assert(s.create_entity{name = 'transport-belt', position = {x, y}, direction = direction, force = f})
  end
  for _, x in ipairs{15.5, 16.5, 17.5, 21.5} do
    assert(s.find_entity('transport-belt', {x, 17.5})).destroy()
  end
  for _, y in ipairs{15.5, 19.5} do
    assert(s.find_entity('underground-belt', {20.5, y})).destroy()
  end
  assert(s.find_entity('transport-belt', {14.5, 17.5})).direction = d.north
  for x = 14.5, 17.5 do belt(x, 16.5, d.east) end
  belt(18.5, 16.5, d.south)
  assert(s.find_entity('transport-belt', {20.5, 20.5})).direction = d.west
  belt(19.5, 20.5, d.west)
  for y = 18.5, 20.5 do belt(18.5, y, d.north) end
  local sorter = assert(s.create_entity{name = 'splitter', position = {21.5, 17}, direction = d.east, force = f})
  sorter.splitter_output_priority = 'left'
  sorter.splitter_filter = 'copper-plate'
  belt(22.5, 16.5, d.north)
  belt(22.5, 15.5, d.north)
  f.add_chart_tag(s, {position = {18.5, 17.5}, text = 'Shared plate transfer', icon = {type = 'item', name = 'splitter'}})
end

do
  local s, f, d = p.surface, p.force, defines.direction
  local function put(name, x, y, direction)
    local spec = {name = name, position = {x, y}, direction = direction, force = f}
    assert(s.can_place_entity(spec), name..":"..x..","..y)
    return assert(s.create_entity(spec))
  end
  local function line(x1, x2, y)
    for x = x1, x2 do put('transport-belt', x, y, d.east) end
  end
  for _, obstacle in pairs(s.find_entities_filtered{area = {{48, -1}, {78, 13}}, type = {'tree', 'simple-entity', 'cliff'}}) do
    obstacle.destroy()
  end
  for x = 52, 64, 3 do
    put('steel-furnace', x, 5)
    put('inserter', x - 0.5, 6.5, d.south)
    put('long-handed-inserter', x + 0.5, 6.5, d.south)
    put('inserter', x - 0.5, 3.5, d.south)
  end
  for y = 8.5, 11.5 do put('transport-belt', 49.5, y, d.north) end
  line(49.5, 71.5, 7.5)
  put('transport-belt', 72.5, 7.5, d.north)
  line(50.5, 64.5, 8.5)
  put('fast-inserter', 50.5, 9.5, d.south)
  put('transport-belt', 50.5, 10.5, d.north)
  line(51.5, 68.5, 2.5)
  put('transport-belt', 69.5, 2.5, d.north)
  line(69.5, 74.5, 1.5)
  put('fast-inserter', 73.5, 2.5, d.north)
  put('fast-inserter', 74.5, 0.5, d.south)
  put('steel-chest', 74.5, -0.5)
  for _, pos in ipairs{{48.5, 10.5}, {55.5, 10.5}, {63.5, 10.5}, {70.5, 10.5},
      {53.5, 6.5}, {59.5, 6.5}, {66.5, 6.5}, {69.5, 6.5},
      {54.5, 1.5}, {62.5, 1.5}, {70.5, 0.5}, {74.5, 3.5}, {76.5, 8.5}} do
    put('medium-electric-pole', pos[1], pos[2])
  end
  f.recipes['piercing-rounds-magazine'].enabled = true
  put('assembling-machine-2', 73.5, 10.5).set_recipe('firearm-magazine')
  put('assembling-machine-1', 72.5, 4.5).set_recipe('piercing-rounds-magazine')
  put('fast-inserter', 72.5, 8.5, d.north)
  put('fast-inserter', 74.5, 8.5, d.south)
  put('transport-belt', 74.5, 7.5, d.west)
  put('transport-belt', 73.5, 7.5, d.north)
  put('fast-inserter', 73.5, 6.5, d.south)
  for y = 4.5, 11.5 do put('transport-belt', 75.5, y, d.north) end
  put('fast-inserter', 74.5, 4.5, d.east)
  put('fast-inserter', 70.5, 4.5, d.east)
  put('steel-chest', 69.5, 4.5)
  f.add_chart_tag(s, {position = {52, 7.5}, text = 'Steel works iron inlet', icon = {type = 'item', name = 'iron-plate'}})
  f.add_chart_tag(s, {position = {75.5, 10.5}, text = 'Magazine works copper inlet', icon = {type = 'item', name = 'copper-plate'}})
end

do
  local s, f, d = p.surface, p.force, defines.direction
  local function put(name, x, y, direction, kind)
    local spec = {name = name, position = {x, y}, direction = direction, force = f, type = kind}
    assert(s.can_place_entity(spec), name..":"..x..","..y)
    return assert(s.create_entity(spec))
  end
  local function line(x, y, count, direction)
    local dx = direction == d.east and 1 or direction == d.west and -1 or 0
    local dy = direction == d.south and 1 or direction == d.north and -1 or 0
    for i = 0, count - 1 do put('transport-belt', x + i * dx, y + i * dy, direction) end
  end
  for y = -6.5, 23.5, 3 do put('electric-mining-drill', -36.5, y, d.west) end
  for y = -5.5, 30.5, 9 do put('medium-electric-pole', -34.5, y) end
  line(-38.5, -6.5, 36, d.south)
  line(-38.5, 29.5, 25, d.east)
  put('underground-belt', -13.5, 28.5, d.north, 'input')
  put('underground-belt', -13.5, 26.5, d.north, 'output')
  line(-13.5, 25.5, 28, d.north)
  line(-13.5, -3.5, 1, d.west)
  line(-14.5, -3.5, 28, d.south)
  for y = -1, 23, 3 do
    put('steel-furnace', -11, y)
    put('inserter', -12.5, y - 0.5, d.west)
    put('long-handed-inserter', -12.5, y + 0.5, d.west)
    put('inserter', -9.5, y + 0.5, d.west)
  end
  for y = 24.5, 28.5, 4 do put('medium-electric-pole', -11.5, y) end
  line(-8.5, -0.5, 27, d.south)
  put('underground-belt', -8.5, 26.5, d.south, 'input')
  put('underground-belt', -8.5, 29.5, d.south, 'output')
  line(-7.5, 30.5, 1, d.east)
  line(-6.5, 30.5, 3, d.north)
  f.add_chart_tag(s, {position = {-13.5, 29.5}, text = 'Annex ore tie', icon = {type = 'item', name = 'iron-ore'}})
  f.add_chart_tag(s, {position = {-8.5, 30.5}, text = 'Annex plate tie', icon = {type = 'item', name = 'iron-plate'}})

  assert(s.find_entity('transport-belt', {24.5, 17.5})).destroy()
  put('splitter', 24.5, 17, d.east).splitter_output_priority = 'right'
  put('underground-belt', 25.5, 16.5, d.east, 'input')
  put('underground-belt', 28.5, 16.5, d.east, 'output')
  line(29.5, 16.5, 18, d.east)
  for _, x in ipairs{47.5, 48.5} do assert(s.find_entity('transport-belt', {x, 17.5})).destroy() end
  put('transport-belt', 47.5, 16.5, d.south)
  put('transport-belt', 47.5, 17.5, d.east)
  put('transport-belt', 48.5, 17.5, d.north)
  put('underground-belt', 48.5, 16.5, d.north, 'input')
  put('underground-belt', 48.5, 12.5, d.north, 'output')
  put('transport-belt', 48.5, 11.5, d.east)

  line(25.5, 12.5, 3, d.east)
  put('underground-belt', 28.5, 12.5, d.east, 'input')
  put('underground-belt', 32.5, 12.5, d.east, 'output')
  put('transport-belt', 33.5, 12.5, d.east)
  put('underground-belt', 34.5, 12.5, d.east, 'input')
  put('underground-belt', 38.5, 12.5, d.east, 'output')
  put('transport-belt', 39.5, 12.5, d.south)
  put('transport-belt', 39.5, 13.5, d.south)
  assert(s.find_entity('transport-belt', {73.5, 14.5})).destroy()
  put('splitter', 73.5, 15, d.east).splitter_output_priority = 'right'
  put('transport-belt', 74.5, 15.5, d.south)
  put('transport-belt', 74.5, 16.5, d.east)
  put('transport-belt', 75.5, 16.5, d.north)
  put('underground-belt', 75.5, 15.5, d.north, 'input')
  put('underground-belt', 75.5, 12.5, d.north, 'output')
  f.add_chart_tag(s, {position = {25, 13}, text = 'Dispatch controls', icon = {type = 'item', name = 'splitter'}})

  local function battery(x0, x1, y0, y1, turrets, cache)
    for x = x0, x1 do
      for y = y0, y1 do put('stone-wall', x, y) end
    end
    for _, pos in ipairs(turrets) do put('gun-turret', pos[1], pos[2]) end
    local box = put('steel-chest', cache[1], cache[2])
    assert(box.insert{name = 'piercing-rounds-magazine', count = 420} == 420)
  end
  battery(-55.5, -54.5, -12.5, 24.5,
    {{-48, -7}, {-48, -2}, {-48, 3}, {-48, 8}, {-48, 13}, {-48, 18}, {-48, 23}}, {-45.5, 8.5})
  battery(49.5, 50.5, 83.5, 113.5,
    {{42, 90}, {45, 89}, {42, 95}, {45, 98}, {42, 101}, {45, 104}, {45, 108}}, {43.5, 103.5})
  f.add_chart_tag(s, {position = {-45.5, 8.5}, text = 'West emplacement ammo', icon = {type = 'item', name = 'piercing-rounds-magazine'}})
  f.add_chart_tag(s, {position = {43.5, 103.5}, text = 'Steam yard ammo and utility parts', icon = {type = 'item', name = 'steel-chest'}})
  local car = put('car', 10.5, 24.5)
  assert(car.get_fuel_inventory().insert{name = 'coal', count = 30} == 30)
end

do
  local s, f = p.surface, p.force
  assert(s.find_entity('medium-electric-pole', {34.5, 106.5})).destroy()
  for _, y in ipairs{105.5, 106.5} do
    assert(s.find_entity('pipe', {30.5, y})).destroy()
  end
  for _, e in pairs(s.find_entities_filtered{area = {{30, 107}, {43, 126}}, type = {'pipe', 'boiler', 'generator'}, force = f}) do
    e.clear_fluid_inside()
  end
  local spec = {name = 'steel-chest', position = {40.5, 80.5}, force = f}
  assert(s.can_place_entity(spec))
  local stores = assert(s.create_entity(spec))
  for _, item in ipairs{
    {name = 'pipe', count = 30},
    {name = 'offshore-pump', count = 1},
    {name = 'medium-electric-pole', count = 4},
    {name = 'transport-belt', count = 4},
    {name = 'coal', count = 30},
  } do
    assert(stores.insert(item) == item.count, item.name)
  end
  for y = 89.5, 95.5 do
    local spec = {name = 'pipe', position = {34.5, y}, force = f}
    assert(s.can_place_entity(spec))
    assert(s.create_entity(spec))
  end
  assert(s.create_entity{name = 'pipe', position = {33.5, 95.5}, force = f})
  for x = 31.5, 33.5 do
    assert(s.create_entity{name = 'pipe', position = {x, 96.5}, force = f})
  end
  f.add_chart_tag(s, {position = {32, 95}, text = 'Steam plant', icon = {type = 'item', name = 'steam-engine'}})
  f.add_chart_tag(s, {position = {36, 114}, text = 'Reserve bank', icon = {type = 'item', name = 'boiler'}})
  f.add_chart_tag(s, {position = {40.5, 80.5}, text = 'Steam utility parts and starter coal', icon = {type = 'item', name = 'pipe'}})
end

do
  local s, f, d = p.surface, p.force, defines.direction
  local function put(name, x, y, direction, kind)
    local spec = {name = name, position = {x, y}, direction = direction, force = f, type = kind}
    assert(s.can_place_entity(spec), name..":"..x..","..y)
    return assert(s.create_entity(spec))
  end

  for _, e in ipairs(s.find_entities_filtered{area = {{20, 65}, {31, 98}}, type = {'tree', 'simple-entity', 'cliff'}}) do
    e.destroy()
  end
  for _, seam in ipairs(s.find_entities_filtered{area = {{22, 92}, {27, 97}}, type = 'resource', name = 'coal'}) do
    seam.amount = 4
  end
  assert(s.find_entity('transport-belt', {26.5, 92.5})).destroy()
  assert(s.find_entity('fast-inserter', {27.5, 95.5})).destroy()
  assert(s.find_entity('bulk-inserter', {28.5, 96.5})).destroy()
  assert(s.find_entity('steel-chest', {28.5, 95.5})).destroy()
  put('splitter', 26, 97.5, d.south).splitter_output_priority = 'left'
  for x = 26.5, 27.5 do put('transport-belt', x, 98.5, d.east) end
  for x = 22.5, 25.5 do put('transport-belt', x, 98.5, d.west) end
  for y = 68.5, 98.5 do put('transport-belt', 21.5, y, d.north) end
  put('transport-belt', 21.5, 66.5, d.west)
  put('transport-belt', 20.5, 66.5, d.north)
  put('transport-belt', 22.5, 67.5, d.north)
  put('underground-belt', 22.5, 66.5, d.north, 'input')
  put('underground-belt', 22.5, 64.5, d.north, 'output')
  for x = 21.5, 22.5 do put('transport-belt', x, 63.5, d.west) end

  for x = 25.5, 49.5 do put('transport-belt', x, 15.5, d.east) end
  put('underground-belt', 50.5, 15.5, d.north, 'input')
  put('underground-belt', 50.5, 11.5, d.north, 'output')
  f.add_chart_tag(s, {position = {26.5, 92.5}, text = 'Coal field feeders', icon = {type = 'item', name = 'coal'}})
  f.add_chart_tag(s, {position = {21.5, 67.5}, text = 'Coal and copper haul junction', icon = {type = 'item', name = 'copper-plate'}})
  f.add_chart_tag(s, {position = {24.5, 15.5}, text = 'Foundry fuel takeoff', icon = {type = 'item', name = 'coal'}})
end

do
  local s, f = p.surface, p.force
  for _, y in ipairs{118.5, 123.5} do
    assert(s.find_entity('boiler', {31, y})).destroy()
    for _, x in ipairs{34.5, 39.5} do assert(s.find_entity('steam-engine', {x, y})).destroy() end
  end
  for _, pos in ipairs{{-15.5, -9.5}, {54.5, 49.5}} do
    assert(s.find_entity('steel-chest', pos)).clear_items_inside()
  end
  local crib = storage.smelt_yard.stores
  assert(crib.remove_item{name = 'coal', count = 150} == 150)
  for _, seam in pairs(s.find_entities_filtered{type = 'resource', name = 'coal'}) do
    local x, y = seam.position.x, seam.position.y
    if not (x > 22 and x < 27 and y > 78 and y < 84) then seam.destroy() end
  end
  local settings = s.map_gen_settings
  settings.autoplace_controls.coal.size = 0
  s.map_gen_settings = settings
  for _, item in ipairs{{name = 'efficiency-module', count = 30}, {name = 'productivity-module', count = 6}, {name = 'speed-module', count = 9}} do
    assert(crib.insert(item) == item.count, item.name)
  end
  f.technologies['circuit-network'].researched = true
  f.research_queue = {'logistics', 'logistics-2', 'railway', 'automated-rail-transportation', 'fluid-wagon', 'concrete', 'electric-energy-accumulators'}
  storage.smoke_scarce_recipes = {'boiler', 'steam-engine', 'solar-panel', 'accumulator', 'offshore-pump', 'efficiency-module', 'productivity-module', 'speed-module', 'efficiency-module-2', 'productivity-module-2', 'speed-module-2', 'efficiency-module-3', 'productivity-module-3', 'speed-module-3', 'beacon'}
  for _, name in ipairs(storage.smoke_scarce_recipes) do f.recipes[name].enabled = false end

  local enemy = game.forces.enemy
  game.map_settings.enemy_expansion.enabled = false
  game.map_settings.pollution.ageing = 1
  game.map_settings.pollution.enemy_attack_pollution_consumption_modifier = 4
  enemy.set_evolution_factor(0.2, s)
  local function nest(cx, cy, spawners, worms)
    for _, e in pairs(s.find_entities_filtered{area = {{cx - 22, cy - 22}, {cx + 22, cy + 22}}, type = {'tree', 'simple-entity', 'cliff'}}) do e.destroy() end
    for _, spec in ipairs(spawners) do
      local spot = assert(s.find_non_colliding_position(spec[1], {cx + spec[2], cy + spec[3]}, 6, 1))
      assert(s.create_entity{name = spec[1], position = spot, force = enemy})
    end
    for _, spec in ipairs(worms) do
      local spot = assert(s.find_non_colliding_position(spec[1], {cx + spec[2], cy + spec[3]}, 6, 1))
      assert(s.create_entity{name = spec[1], position = spot, force = enemy})
    end
    f.chart(s, {{cx - 40, cy - 40}, {cx + 40, cy + 40}})
  end
  local spawners = {{'biter-spawner', -6, -6}, {'spitter-spawner', 6, -6}, {'biter-spawner', -6, 6}, {'spitter-spawner', 6, 6}}
  local worms = {{'big-worm-turret', 0, -14}, {'big-worm-turret', 14, 0}, {'big-worm-turret', 0, 14}, {'big-worm-turret', -14, 0},
    {'medium-worm-turret', 11, -11}, {'medium-worm-turret', 11, 11}, {'medium-worm-turret', -11, 11}, {'medium-worm-turret', -11, -11}, {'big-worm-turret', 0, 0}}
  nest(-175, 0, spawners, worms)
  nest(-85, 150, spawners, worms)
  f.add_chart_tag(s, {position = {-175, 0}, text = 'Nests past the ore face', icon = {type = 'virtual', name = 'signal-skull'}})
  f.add_chart_tag(s, {position = {-85, 150}, text = 'Nests south-west of the lake', icon = {type = 'virtual', name = 'signal-skull'}})
end

game.print('Works dispatch: the steam yard seam is the only coal left, and it now fuels every furnace in the works.')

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
    player.opened = nil
    group.add_player(player)
  end
end