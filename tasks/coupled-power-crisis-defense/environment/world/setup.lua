local s, f = game.surfaces[1], game.forces.player
local p = game.players[1]
local function at(name, x, y)
  return (assert(s.find_entity(name, {x, y}), name .. " missing at " .. x .. ", " .. y))
end
local function place(name, x, y, direction, force)
  local position = {x,y}
  for _, e in pairs(s.find_entities_filtered{position=position, radius=2, type={"tree","simple-entity"}}) do e.destroy() end
  local options = {name=name, position=position, direction=direction, force=force or f, create_build_effect_smoke=false}
  assert(s.can_place_entity(options), name .. " clashes at " .. x .. ", " .. y)
  return assert(s.create_entity(options))
end
local function wire(a, b, a_id, b_id)
  local from = a.get_wire_connector(a_id or defines.wire_connector_id.pole_copper, true)
  local to = b.get_wire_connector(b_id or defines.wire_connector_id.pole_copper,true)
  for _, c in pairs(from.connections) do if c.target == to then return end end
  assert(from.connect_to(to, false, defines.wire_origin.player),
    "cannot wire " .. a.name .. " " .. a.position.x .. "," .. a.position.y .. " to " .. b.name .. " " .. b.position.x .. "," .. b.position.y)
end
local function cut(a, b)
  local id = defines.wire_connector_id.pole_copper
  assert(a.get_wire_connector(id,false).disconnect_from(b.get_wire_connector(id,false),defines.wire_origin.player))
end
local E, W, N, S = defines.direction.east, defines.direction.west, defines.direction.north, defines.direction.south
local function belt(x,y,d) return place("transport-belt",x+.5,y+.5,d) end
local function stock(chest, items)
  local inv = chest.get_inventory(defines.inventory.chest)
  inv.clear()
  for name, count in pairs(items) do assert(inv.insert{name=name, count=count} == count) end
end
local function street(x1,y1,x2,y2)
  local paving = {}
  for x=x1,x2 do for y=y1,y2 do paving[#paving+1]={position={x,y},name="stone-path"} end end
  s.set_tiles(paving,true,false,true,false)
end
local function tag(x,y,text,icon)
  assert(f.add_chart_tag(s,{position={x,y},text=text,icon=icon and {type="item",name=icon}}))
end

game.map_settings.enemy_expansion.enabled = false
f.chart(s,{{41,-14},{363,203}})
stock(at("steel-chest",61.5,60.5),{coal=415})
for x=37,59 do
  for y=54,57 do place("coal",x+.5,y+.5).amount=650 end
end
for x=38,58,4 do
  local drill = place("electric-mining-drill",x+.5,56.5,S)
  assert(drill.get_module_inventory().insert{name="efficiency-module",count=2}==2)
end
for x=38,59 do belt(x,58,x==59 and S or E) end
belt(59,59,S)
place("fast-inserter",59.5,61.5,N)
place("fast-inserter",60.5,62.5,W)
for x=40,56,8 do place("medium-electric-pole",x+.5,57.5) end
for _, x in ipairs{40.5,48.5,56.5} do
  place("medium-electric-pole",x,63.5)
  place("medium-electric-pole",x,69.5)
  place("medium-electric-pole",x,75.5)
end
for x=38,54,4 do
  place("solar-panel",x+.5,67.5)
  place("solar-panel",x+.5,71.5)
end
for x=37,55,2 do place("accumulator",x,77) end
for _, pole in pairs(s.find_entities_filtered{area={{37,54},{57,77}}, type="electric-pole", force=f}) do
  local c = pole.get_wire_connector(defines.wire_connector_id.pole_copper,false)
  for _, connection in pairs(c.connections) do
    if connection.target.owner.position.x>57 then
      assert(c.disconnect_from(connection.target,defines.wire_origin.player))
    end
  end
end
tag(55,58,"Coal reclaim and starter hopper","coal")
street(81,86,101,101)
for _,y in ipairs{91.5,96.5} do
  place("boiler",87,y,E)
  place("steam-engine",90.5,y,E)
  place("steam-engine",95.5,y,E)
end
tag(87,94,"Retired wash house","steam-engine")
stock(at("steel-chest",59.5,62.5),{})
stock(at("steel-chest",84.5,82.5),{
  ["transport-belt"]=80, ["medium-electric-pole"]=12, ["big-electric-pole"]=5, ["pipe"]=8,
  ["burner-inserter"]=2, ["fast-inserter"]=3, ["power-switch"]=1, ["coal"]=8,
  ["repair-pack"]=12, ["efficiency-module"]=32
})
storage.pc_scarce_recipes = {"solar-panel","accumulator","boiler","steam-engine","efficiency-module"}
for _, name in ipairs(storage.pc_scarce_recipes) do
  f.recipes[name].enabled = false
end
for _, name in ipairs{"power-switch","electric-furnace","electric-mining-drill","lab"} do
  f.recipes[name].enabled = false
end
local armor = p.get_inventory(defines.inventory.character_armor)
assert(armor.insert{name="modular-armor"}==1)
local grid=armor[1].grid
assert(grid.put{name="personal-roboport-equipment",position={0,0}})
assert(grid.put{name="battery-equipment",position={2,0}})
for x=0,4 do
  assert(grid.put{name="solar-panel-equipment",position={x,2}})
  assert(grid.put{name="solar-panel-equipment",position={x,3}})
end
assert(p.insert{name="construction-robot",count=12}==12)
assert(p.insert{name="copper-wire",count=1}==1)

local west = at("medium-electric-pole",216.5,125.5)
local east = at("medium-electric-pole",225.5,125.5)
cut(west,east)
local tie = place("power-switch",220,121)
wire(west,tie,nil,defines.wire_connector_id.power_switch_left_copper)
wire(east,tie,nil,defines.wire_connector_id.power_switch_right_copper)
tie.power_switch_state = true
tag(218,119,"Depot intertie","power-switch")
street(220,92,253,120)
for x=223,251,4 do for y=94,106,4 do place("solar-panel",x+.5,y+.5) end end
for x=221,251,2 do for _,y in ipairs{109,112,116} do place("accumulator",x,y) end end
for _,x in ipairs{225.5,233.5,241.5,249.5} do
  for _, y in ipairs{96.5,104.5,113.5} do
    place("medium-electric-pole",x,y)
  end
end
local apron = place("medium-electric-pole",225.5,119.5)
wire(apron, east)
tag(232,106,"Depot solar and batteries","solar-panel")

for x=222,246,8 do
  for y=125,149,8 do
    at("steel-chest",x+.5,y-2.5).destroy()
    at("inserter",x+.5,y-1.5).destroy()
    place("inserter",x-1.5,y+.5,W)
    local furnace = at("electric-furnace",x+.5,y+.5)
    furnace.get_inventory(defines.inventory.furnace_source).clear()
  end
  for y=125,154 do belt(x-3,y,N) end
  if x>222 then place("splitter",x-1.5,155,W) end
end
for x=219,252 do
  if x~=228 and x~=236 and x~=244 and x~=250 then belt(x,155,x==219 and N or W) end
end
local first = {}
for _,y in ipairs{128.5,136.5,144.5,152.5} do first[#first+1]=place("medium-electric-pole",218.5,y) end
wire(first[1],east)
for _, pole in ipairs(first) do
  local c = pole.get_wire_connector(defines.wire_connector_id.pole_copper,false)
  for _, connection in pairs(c.connections) do
    if connection.target.owner.position.x < 218 then
      assert(c.disconnect_from(connection.target,defines.wire_origin.player))
    end
  end
end
tag(227,148,"Night steel depot","steel-plate")

street(252,150,291,164)
for x=253,291 do
  for y=151,154 do
    for _, e in pairs(s.find_entities_filtered{position={x+.5,y+.5},radius=.1,type="resource"}) do e.destroy() end
    place("iron-ore",x+.5,y+.5).amount=1250
  end
end
for x=254,290,4 do
  place("electric-mining-drill",x+.5,153.5,S)
  place("inserter",x+.5,156.5,N)
  place("electric-furnace",x+.5,158.5)
  place("inserter",x+.5,160.5,N)
end
for x=253,291 do belt(x,155,x==253 and S or W); belt(x,161,W) end
for y=156,161 do belt(252,y,N) end
for x=254,286,8 do
  place("medium-electric-pole",x+.5,162.5)
  place("medium-electric-pole",x+.5,150.5)
  place("medium-electric-pole",x+2.5,157.5)
end
place("medium-electric-pole",290.5,162.5)
place("medium-electric-pole",290.5,150.5)
wire(at("medium-electric-pole",290.5,162.5),place("medium-electric-pole",293.5,157.5))
wire(at("medium-electric-pole",290.5,150.5),at("medium-electric-pole",293.5,157.5))
local borrowed=place("medium-electric-pole",252.5,150.5)
wire(borrowed,at("medium-electric-pole",249.5,149.5))
cut(at("medium-electric-pole",254.5,150.5),at("medium-electric-pole",249.5,149.5))
tag(266,162,"Ore mill / borrowed depot power","iron-ore")
place("fast-inserter",251.5,154.5,S)
place("steel-chest",251.5,153.5)
local overflow = place("medium-electric-pole",250.5,152.5)
wire(overflow,at("medium-electric-pole",249.5,149.5))
local overflow_wire=overflow.get_wire_connector(defines.wire_connector_id.pole_copper,false)
for _, connection in pairs(overflow_wire.connections) do
  if connection.target.owner.position.x>=252 then
    assert(overflow_wire.disconnect_from(connection.target,defines.wire_origin.player))
  end
end
tag(251,154,"Plate overflow warehouse","iron-plate")
stock(place("steel-chest",253.5,146.5),{["efficiency-module"]=30,["repair-pack"]=16,["transport-belt"]=20})
place("medium-electric-pole",204.5,141.5)
tag(203,143,"Works feeder","medium-electric-pole")

for y=144,171 do
  for x=300,301 do place("stone-wall",x+.5,y+.5) end
end
for _, y in ipairs{143.5,172.5} do
  for x=290,301 do place("stone-wall",x+.5,y) end
end
for _, y in ipairs{150,157,164} do
  local turret = place("gun-turret",297.5,y+.5)
  assert(turret.insert{name="piercing-rounds-magazine",count=65}==65)
  place("inserter",296.5,y+.5,W)
end
for y=147,168 do if y~=148 and y~=149 then belt(295,y,S) end end
local ammo = place("steel-chest",295.5,145.5)
stock(ammo,{["piercing-rounds-magazine"]=800})
stock(place("steel-chest",292.5,145.5),{["gun-turret"]=2,["repair-pack"]=20})
place("inserter",295.5,146.5,N)
local ammo_pole = place("medium-electric-pole",293.5,148.5)
wire(ammo_pole,at("medium-electric-pole",290.5,150.5))
place("medium-electric-pole",293.5,165.5)
wire(at("medium-electric-pole",293.5,165.5),at("medium-electric-pole",290.5,162.5))
tag(294,146,"East berm ammunition","piercing-rounds-magazine")
for _, site in ipairs{{318.5,147.5},{318.5,155.5},{325.5,151.5},{325.5,163.5},{324.5,174.5}} do
  local kind = site[2] > 150 and "spitter-spawner" or "biter-spawner"
  for _, tree in pairs(s.find_entities_filtered{position=site,radius=4,type="tree"}) do tree.destroy() end
  place(kind,site[1],site[2],nil,"enemy")
end
place("medium-worm-turret",334.5,160.5,nil,"enemy")
tag(329,151,"East nests","stone-wall")
f.technologies["physical-projectile-damage-1"].researched=true
f.technologies["physical-projectile-damage-2"].researched=true
game.forces.enemy.set_evolution_factor(.33,s)
game.map_settings.pollution.ageing=.30
s.pollute({315,150},190)
f.chart(s,{{41,-14},{363,203}})

local p = game.players[1]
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
