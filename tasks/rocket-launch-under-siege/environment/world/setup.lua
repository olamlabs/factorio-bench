local player = game.players[1]
if player.controller_type == defines.controllers.cutscene then
  player.exit_cutscene()
end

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
    assert(player.controller_type == defines.controllers.character, 'task player must be a normal character')
    player.admin = false
    player.opened = nil
    group.add_player(player)
  end
end

local s, f, d = game.surfaces[1], game.forces.player, defines.direction
local function place(name, x, y, direction)
  local spec = {name = name, position = {x, y}, direction = direction, force = f}
  assert(s.can_place_entity(spec), ("blocked %s at %g,%g"):format(name, x, y))
  return assert(s.create_entity(spec))
end
local function stock(e, name, count)
  assert(e.insert{name = name, count = count} == count, name)
end
local function pipes(x1, y1, x2, y2)
  assert(x1 == x2 or y1 == y2)
  for x = math.min(x1, x2), math.max(x1, x2) do
    for y = math.min(y1, y2), math.max(y1, y2) do
      if not s.find_entity("pipe", {x,y}) then place("pipe", x,y) end
    end
  end
end

for i = 2, 4 do
  for _, e in pairs(s.find_entities_filtered{area = storage.power_units[i], name = {"boiler", "steam-engine", "burner-inserter"}, force = f}) do
    e.destroy()
  end
end
for _, e in pairs(s.find_entities_filtered{
  area = {{102,13},{168,27}}, name = {"boiler","steam-engine","burner-inserter"}, force = f,
}) do
  e.destroy()
end
for _, e in pairs(s.find_entities_filtered{name="steam-engine",force=f}) do
  e.destroy()
end
for _, e in pairs(s.find_entities_filtered{
  area = {{132,-2},{168,13}}, name = {"boiler","steam-engine","burner-inserter"}, force = f,
}) do
  e.destroy()
end

for _, e in pairs(s.find_entities_filtered{area = {{361,-315},{468,-191}}, type = {"tree","simple-entity","cliff"}}) do
  e.destroy()
end

local function fuel_station(x)
  place("steel-chest", x - 1, -251.5)
  place("inserter", x - 1, -252.5, d.south)
  place("inserter", x + 1, -252.5, d.north)
  place("steel-chest", x + 1, -251.5)
end
for _, x in ipairs{382.5,389.5,402.5} do
  local reactor = place("nuclear-reactor", x, -255.5)
  reactor.temperature = 635
  stock(reactor, "uranium-fuel-cell", 1)
  fuel_station(x)
  if x < 400 then
    local stem = x == 389.5 and 387.5 or x
    for y = -268.5,-258.5 do place("heat-pipe", stem,y).temperature = 525 end
  else
    for y = -252.5,-213.5 do place("heat-pipe", x,y).temperature = 525 end
  end
end
for x = 370.5,407.5 do
  if not s.find_entity("heat-pipe", {x,-268.5}) then place("heat-pipe", x,-268.5).temperature = 510 end
end
for i = 0,15 do
  local x = (i < 6 and 370.5 or 371.5) + 3*i
  if i <= 12 then place("heat-exchanger", x,-270, d.north).temperature = 500 end
  place("steam-turbine", x,-274.5, d.north)
  if i % 2 == 0 then place("steam-turbine", x,-279.5, d.north) end
  place("steam-turbine", x,-286.5, d.north)
end
pipes(370.5,-271.5,416.5,-271.5)
place("storage-tank", 365.5,-274.5)
place("storage-tank", 365.5,-278.5)
pipes(367.5,-273.5,367.5,-281.5)
pipes(367.5,-289.5,367.5,-281.5)
pipes(367.5,-289.5,416.5,-289.5)

for x = 374.5,407.5 do
  place("heat-pipe", x,-212.5).temperature = 510
end
for y = -242.5,-213.5 do place("heat-pipe",392.5,y).temperature = 510 end
for x = 374.5,407.5,3 do
  place("heat-exchanger",x,-211,d.south).temperature = 500
end
for x = 374.5,419.5,3 do
  place("steam-turbine",x,-206.5,d.south)
end
pipes(366.5,-209.5,419.5,-209.5)
place("storage-tank",369.5,-213.5)
pipes(370.5,-211.5,370.5,-209.5)
pipes(366.5,-272.5,366.5,-263.5)
place("pipe-to-ground",366.5,-262.5,d.north)
place("pipe-to-ground",366.5,-252.5,d.south)
pipes(366.5,-251.5,366.5,-218.5)
pipes(366.5,-215.5,366.5,-209.5)

local function intake(x,y)
  local e = place("offshore-pump",x,y,d.north)
  return e.fluidbox.get_pipe_connections(1)[1].target_position.y
end
s.request_to_generate_chunks({424,-448},6)
s.force_generate_chunk_requests()
local embankment = {}
for x = 417,433 do
  for y = -583,-294 do
    if s.get_tile(x,y).collides_with("water_tile") then
      embankment[#embankment+1] = {name="landfill",position={x,y}}
    end
  end
end
for _, x in ipairs{422,426,430} do
  for y = (x == 430 and -585 or -593),-584 do
    if s.get_tile(x,y).collides_with("water_tile") then
      embankment[#embankment+1] = {name="landfill",position={x,y}}
    end
  end
end
s.set_tiles(embankment)
for _, e in pairs(s.find_entities_filtered{area={{417,-594},{434,-294}},type={"tree","simple-entity","cliff"}}) do
  e.destroy()
end
for _, x in ipairs{422.5,426.5} do
  pipes(x,intake(x,-594.5),x,-308.5)
end
pipes(418.5,-308.5,426.5,-308.5)
for _, x in ipairs{418.5,421.5} do
  pipes(x,-308.5,x,-297.5)
  pipes(x,-294.5,x,-273.5)
end
place("pump",418.5,-296,d.south)
pipes(418.5,-273.5,421.5,-273.5)
pipes(418.5,-273.5,418.5,-269.5)
pipes(409.5,-269.5,419.5,-269.5)
pipes(430.5,intake(430.5,-586.5),430.5,-304.5)
pipes(426.5,-304.5,430.5,-304.5)
pipes(426.5,-304.5,426.5,-297.5)
pipes(426.5,-294.5,426.5,-292.5)
place("pipe-to-ground",426.5,-291.5,d.north)
place("pipe-to-ground",426.5,-282.5,d.south)
pipes(426.5,-281.5,426.5,-275.5)
place("pipe-to-ground",426.5,-274.5,d.north)
place("pipe-to-ground",426.5,-264.5,d.south)
pipes(426.5,-263.5,426.5,-254.5)
place("pipe-to-ground",426.5,-253.5,d.north)
place("pipe-to-ground",426.5,-246.5,d.south)
pipes(426.5,-245.5,426.5,-211.5)
pipes(409.5,-211.5,422.5,-211.5)

intake(410.5,-301.5)
for _, x in ipairs{404.5,409.5} do
  place("boiler",x,-299,d.south)
  place("steam-turbine",x,-294.5,d.south)
  place("pipe",x,-297.5)
  place("steel-chest",x-3,-298.5)
  place("burner-inserter",x-2,-298.5,d.west)
end
pipes(410.5,-300.5,411.5,-300.5)
place("pipe",411.5,-299.5)
pipes(406.5,-299.5,407.5,-299.5)

local function sub(x,y)
  return place("substation", x,y)
end
for _, x in ipairs{369,387,405,424} do sub(x,-283) end
for _, x in ipairs{369,386,403,421} do sub(x,-261) end
sub(375,-248)
for _, x in ipairs{386,398,409,423} do sub(x,-250) end
sub(369,-265)
sub(422,-265)
sub(429,-279)
sub(429,-262)
sub(429,-245)
for _, x in ipairs{369,386,404,421,429} do sub(x,-228) end
sub(371,-235)
sub(429,-217)
sub(431,-204)
for _, x in ipairs{375.5,367.5,359.5,352.5} do place("medium-electric-pole", x,-266.5) end
place("medium-electric-pole", 364.5,-270.5)
place("medium-electric-pole", 358.5,-272.5)
place("medium-electric-pole", 353.5,-275.5)
place("medium-electric-pole", 359.5,-280.5)
place("medium-electric-pole", 359.5,-287.5)

for _, x in ipairs{425,428,431,434} do
  for y = -287,-237,2 do
    local spec = {name = "laser-turret", position = {x,y}, force = f}
    if s.can_place_entity(spec) then place("laser-turret", x,y) end
  end
end
for _, x in ipairs{428,432} do
  for _, y in ipairs{-213,-209,-205} do
    if s.can_place_entity{name="laser-turret",position={x,y},force=f} then place("laser-turret",x,y) end
  end
end
for _, x in ipairs{437.5,439.5,441.5} do
  for y = -299.5,-199.5 do
    if not s.get_tile(x,y).collides_with("water_tile") then place("stone-wall", x,y) end
  end
end
for y = -199.5,-195.5 do
  for x = 362.5,441.5 do
    if not s.find_entity("stone-wall", {x,y}) then place("stone-wall", x,y) end
  end
end
for x = 362.5,363.5 do
  for y = -304.5,-200.5 do
    local name = y >= -258.5 and y <= -254.5 and "gate" or "stone-wall"
    place(name, x,y,d.east)
  end
end
for y = -304.5,-303.5 do
  for x = 364.5,436.5 do
    local gate = x >= 432.5 and x <= 433.5
    local name, direction = gate and "gate" or "stone-wall", gate and d.north or nil
    if s.can_place_entity{name = name, position = {x,y}, direction = direction, force = f} then
      place(name, x,y,direction)
    end
  end
end
for _, at in ipairs{{365,-295},{370,-298},{379,-298},{388,-298},{397,-298},{365,-265},{365,-247},{369,-206}} do
  stock(place("gun-turret", at[1],at[2]), "piercing-rounds-magazine", 100)
end
for x = 375,420,3 do
  place("laser-turret", x,-203)
  place("laser-turret", x,-201)
end
for x = 376.5,421.5,3 do
  place("small-electric-pole",x,-200.5)
end
place("small-electric-pole",425.5,-200.5)
place("medium-electric-pole",364.5,-225.5)
place("medium-electric-pole",364.5,-216.5)
place("medium-electric-pole",371.5,-290.5)
local reserve_signal = {
  {"storage-tank",365.5,-274.5}, {"medium-electric-pole",364.5,-270.5},
  {"medium-electric-pole",367.5,-266.5}, {"substation",369,-265},
  {"substation",369,-261}, {"substation",375,-248},
  {"substation",371,-235}, {"substation",369,-228},
  {"medium-electric-pole",364.5,-225.5}, {"medium-electric-pole",364.5,-216.5}
}
local previous
for _, node in ipairs(reserve_signal) do
  local connector = assert(s.find_entity(node[1],{node[2],node[3]}))
    .get_wire_connector(defines.wire_connector_id.circuit_red,true)
  if previous then assert(previous.connect_to(connector)) end
  previous = connector
end

local dispatch = {}
for _, y in ipairs{-258.5,-250.5,-242.5,-234.5,-226.5,-222.5} do
  local pole = place("medium-electric-pole",359.5,y)
  dispatch[pole.unit_number] = true
end
local crossing = place("medium-electric-pole",367.5,-221.5)
dispatch[crossing.unit_number] = true
for _, x in ipairs{373,390,407,414} do
  local pole = sub(x,-215)
  dispatch[pole.unit_number] = true
end
local copper = defines.wire_connector_id.pole_copper
for _, pole in pairs(s.find_entities_filtered{area={{361,-301},{437,-196}},type="electric-pole",force=f}) do
  if not dispatch[pole.unit_number] then
    local connector = pole.get_wire_connector(copper,true)
    for _, link in pairs(connector.connections) do
      local peer = link.target.owner
      if dispatch[peer.unit_number] or peer.position.x < 361 then
        connector.disconnect_from(link.target)
      end
    end
  end
end
local pilot_west = sub(413,-299).get_wire_connector(defines.wire_connector_id.pole_copper,true)
local pilot_east = sub(424,-299).get_wire_connector(defines.wire_connector_id.pole_copper,true)
pilot_west.disconnect_all()
pilot_east.disconnect_all()
assert(pilot_west.connect_to(pilot_east))
for i = 1,5 do f.technologies["laser-shooting-speed-" .. i].researched = true end
f.technologies["laser"].researched = true
f.technologies["laser-turret"].researched = true
for i = 1,6 do f.technologies["laser-weapons-damage-" .. i].researched = true end

for _, at in ipairs{{414,-265},{414,-259},{414,-248},{414,-228},{374,-294}} do
  local port = place("roboport",at[1],at[2])
  assert(port.get_inventory(defines.inventory.roboport_robot).insert{name = "construction-robot",count = 60} == 60)
  assert(port.get_inventory(defines.inventory.roboport_material).insert{name = "repair-pack",count = 50} == 50)
end
for _, y in ipairs{-265,-259,-248,-228} do
  local reserve = place("steel-chest",414.5,y-3.5)
  stock(reserve, "construction-robot", 1200)
  place("inserter",414.5,y-2.5,d.north)
end
local wall_stores = place("passive-provider-chest", 411.5,-259.5)
stock(wall_stores, "stone-wall", 4200)
local defense_stores = place("passive-provider-chest", 411.5,-257.5)
stock(defense_stores, "repair-pack", 4200)
stock(defense_stores, "laser-turret", 48)
for _, y in ipairs{-255.5,-253.5,-251.5,-249.5} do
  stock(place("passive-provider-chest",411.5,y),"repair-pack",4200)
end
stock(place("passive-provider-chest",412.5,-255.5),"stone-wall",4200)

local spares = place("steel-chest", 375.5,-249.5)
for name,count in pairs{["heat-pipe"]=100,["pipe"]=100,["pipe-to-ground"]=20,["pump"]=4,["medium-electric-pole"]=30,["inserter"]=10,["steel-chest"]=4,["stone-wall"]=100,["repair-pack"]=30,["uranium-fuel-cell"]=27,["decider-combinator"]=4,["coal"]=1000} do
  stock(spares, name, count)
end
if player.character then
  assert(player.teleport(assert(s.find_non_colliding_position("character", {360,-257}, 3, 0.5))))
end
for _, tag in ipairs{
  {{383,-256},"Steam annex","nuclear-reactor"},
  {{420,-296},"Water transfer","pump"},
  {{409,-299},"Coal starter","boiler"},
  {{426,-594},"North intake","offshore-pump"},
  {{365,-276},"Defense reserve","storage-tank"},
  {{366,-217},"Steam spillway","pump"},
  {{391,-213},"Dispatch heat bank","heat-exchanger"},
  {{375,-249},"Annex maintenance stores","repair-pack"},
  {{352,-302},"Rocket dispatch","rocket-silo"}
} do
  f.add_chart_tag(s, {position = tag[1], text = tag[2], icon = {type = "item", name = tag[3]}})
end
local nests = {}
for _, at in ipairs{{490,-284},{490,-268},{490,-252},{490,-241},{384,-163},{414,-163}} do
  local spec = {name = "biter-spawner", position = at, force = "enemy"}
  spec.position = assert(s.find_non_colliding_position(spec.name, spec.position, 8, 1))
  nests[#nests + 1] = assert(s.create_entity(spec))
end
f.chart(s, {{350,-315},{510,-154}})
f.chart(s, {{403,-605},{443,-304}})
storage.annex_siege = {wave = 0, nests = nests}

for _, c in pairs(s.find_entities_filtered{type = {"container", "rocket-silo"}, area = {{340, -312}, {364, -290}}}) do
  c.remove_item{name = "rocket-fuel", count = 100000}
end
for x = 353.5, 356.5 do
  for _, y in pairs({-295.5, -297.5}) do assert(s.find_entity("fast-inserter", {x, y})).destroy() end
  assert(s.find_entity("iron-chest", {x, -296.5})).destroy()
  assert(s.create_entity{name = "long-handed-inserter", position = {x, -296.5}, direction = defines.direction.south, force = f})
end
local function only(x, y, item)
  local i = s.find_entity("fast-inserter", {x, y})
  if i then i.use_filters = true i.set_filter(1, item) end
end
for _, y in pairs({-301.5, -302.5, -303.5, -304.5}) do only(347.5, y, "low-density-structure") end
for x = 348.5, 351.5 do only(x, -297.5, "processing-unit") end
only(357.5, -301.5, "satellite")

storage.incident_tick = game.tick
