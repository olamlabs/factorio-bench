local s, f = game.surfaces[1], game.forces.player
local N, E = defines.direction.north, defines.direction.east
local W = defines.direction.west
local circuit = defines.wire_connector_id
local cargo = {"piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel"}

local function put(name, x, y, direction)
  local spec = {name=name, position={x,y}, direction=direction or N, force=f}
  assert(s.can_place_entity(spec), name .. " cannot be placed at " .. x .. "," .. y)
  return assert(s.create_entity(spec))
end

local function fill(entity, name, count)
  assert(entity.insert{name=name, count=count} == count, "no space for " .. name)
end

local function label(entity, item, text)
  f.add_chart_tag(s, {position=entity.position, icon={type="item", name=item}, text=text})
end

local function dock(name, x, y)
  local stop = put("train-stop", x + 2, y)
  assert(stop.connected_rail, name .. " isn't on the rail")
  stop.backer_name = name
  stop.trains_limit = 1
  label(stop, "repair-pack", name)
  return stop
end

local function signal(x, y, northbound)
  local sign = northbound and 1 or -1
  local e = put("rail-signal", x + sign * 1.5, y, northbound and defines.direction.south or N)
  assert(#e.get_connected_rails() > 0, "signal does not connect at " .. x .. "," .. y)
end

for _, spec in ipairs{
  {-217,-469.5,true}, {-217,-429.5,true}, {-221,-469.5,true}, {-221,-429.5,true},
  {-279,-469.5,false},
  {-253,-531.5,false}, {-247,-531.5,true},
  {-253,-688.5,false}, {-247,-688.5,true},
  {-53,-853.5,false}, {-47,-853.5,true},
  {-253,-990.5,false}, {-247,-990.5,true},
  {-253,-1110.5,false}, {-247,-1110.5,true},
  {-3,-990.5,false}, {3,-990.5,true},
  {-3,-1110.5,false}, {3,-1110.5,true},
  {-221,-1310.5,true}, {29,-1310.5,true},
  {-279,-1292.5,false}, {-29,-1292.5,false},
} do signal(table.unpack(spec)) end
for _, spec in ipairs{
  {-142.5,-754.5,E}, {-142.5,-745.5,W}, {-142.5,-954.5,E}, {-142.5,-945.5,W},
} do
  local e = put("rail-signal",table.unpack(spec))
  assert(#e.get_connected_rails() > 0, "signal does not connect at " .. spec[1] .. "," .. spec[2])
end

local depot = dock("Maintenance Dispatch", -217, -465)
local original = assert(game.train_manager.get_trains{surface=s,force=f}[1])
local schedule = original.schedule
assert(#original.carriages == 5, "expected the original locomotive and four wagons")
for _, carriage in ipairs(original.carriages) do carriage.destroy() end
local engine = put("locomotive", -217, -456, N)
engine.color = {r=0.15,g=0.65,b=0.85}
for i=1,4 do
  local wagon = put("cargo-wagon", -217, -456+i*7, N)
  if i ~= 2 then
    local inventory = wagon.get_inventory(defines.inventory.cargo_wagon)
    for slot=1,#inventory do assert(inventory.set_filter(slot, {name="iron-ore",quality="normal"})) end
  end
end
assert(#engine.train.carriages == 5, "freight train not coupled")
engine.train.schedule = schedule
engine.train.manual_mode = true
local last_wire = depot.get_wire_connector(circuit.circuit_red, true)
for _, y in ipairs{-462.5,-453.5,-447.5} do
  local pole = put("medium-electric-pole", -213.5, y)
  local wire = pole.get_wire_connector(circuit.circuit_red, true)
  assert(wire.connect_to(last_wire))
  last_wire = wire
end
depot.get_or_create_control_behavior().read_from_train = true
for i, name in ipairs(cargo) do
  local y = -450.5 + i - 1
  local chest = put("steel-chest", -214.5, y)
  fill(chest, name, ({4800,2400,2300,1200,1200})[i])
  local arm = put("bulk-inserter", -215.5, y, E)
  assert(arm.get_wire_connector(circuit.circuit_red, true).connect_to(last_wire))
  local cb = arm.get_or_create_control_behavior()
  cb.circuit_enable_disable = true
  cb.circuit_condition = {
    first_signal={type="item", name=name}, comparator="<", constant=2*prototypes.item[name].stack_size-11,
  }
  if i == 1 then
    label(chest, name, "Dispatch: old ammunition loader")
    storage.dispatch_ammo_loader = arm
  end
end
local fuel = put("steel-chest", -214.5, -462.5)
fill(fuel, "rocket-fuel", 70)
label(fuel, "rocket-fuel", "Engine fuel rack")
put("big-electric-pole", -209, -453)
storage.dispatch_depot = depot

local parts = {
  {"decider-combinator",24}, {"constant-combinator",20}, {"arithmetic-combinator",20},
  {"gun-turret",36}, {"piercing-rounds-magazine",800}, {"train-stop",12},
  {"fast-inserter",40}, {"storage-chest",24}, {"roboport",8},
  {"electric-mining-drill",40}, {"car",2}, {"cargo-wagon",2},
}
for i,row in ipairs(parts) do
  fill(put("passive-provider-chest", -237.5+(i-1)%9, -421.5+math.floor((i-1)/9)), row[1], row[2])
end

storage.mine_service = {}
for _, spec in ipairs{
  {"West Mine Supplies",-221,-218,-263.5}, {"East Mine Supplies",29,32,-13.5},
} do
  local name, x, port_x, defense_x = table.unpack(spec)
  local stop = dock(name, x, -1305)
  local onsite = assert(s.find_entity("roboport", {port_x,-1300}))
  local robots = onsite.get_inventory(defines.inventory.roboport_robot)
  for _, item in ipairs{"construction-robot","logistic-robot"} do
    assert(robots.insert{name=item, count=20} == 20)
  end
  local shelf = put("passive-provider-chest", x + 5.5, -1283.5)
  fill(shelf, "decider-combinator", 4)
  fill(shelf, "constant-combinator", 2)
  fill(shelf, "medium-electric-pole", 8)
  fill(shelf, "bulk-inserter", 8)
  fill(shelf, "rail-signal", 6)
  label(shelf, "decider-combinator", "Outpost electrical spares")
  put("medium-electric-pole", x+5.5, -1287.5)
  local loader = put("decider-combinator", x+6.5, -1288, N)
  for i, item in ipairs(cargo) do
    local y = -1289.5 + i - 1
    local bin = put("passive-provider-chest", x+2.5, y)
    bin.get_inventory(defines.inventory.chest).set_bar(2)
    local arm = put("bulk-inserter", x+1.5, y, W)
    arm.use_filters = true
    arm.inserter_filter_mode = "whitelist"
    arm.set_filter(1, item)
    assert(arm.get_filter(1))
    assert(bin.get_wire_connector(circuit.circuit_red, true).connect_to(
      loader.get_wire_connector(circuit.combinator_input_red, true), false))
  end
  assert(loader.get_wire_connector(circuit.combinator_output_green, true).connect_to(
    stop.get_wire_connector(circuit.circuit_green, true), false))
  local cb = stop.get_or_create_control_behavior()
  cb.set_trains_limit = true
  cb.trains_limit_signal = {type="virtual", name="signal-L"}

  local guard = put("medium-electric-pole", defense_x, -1338.5)
  label(guard, "gun-turret", "Mine perimeter")
  for i=0,4 do
    local gx = defense_x - 8 + i*4
    local gun = put("gun-turret", gx, -1347)
    fill(gun, "piercing-rounds-magazine", 1)
    put("fast-inserter", gx+0.5, -1345.5, defines.direction.south)
    local req = put("requester-chest", gx+0.5, -1344.5)
    req.get_logistic_sections().add_section().set_slot(1, {
      value={type="item", name="piercing-rounds-magazine", quality="normal", comparator="="}, min=24,
    })
    put("medium-electric-pole", gx+1.5, -1343.5)
  end
  for i=-10,11 do
    local gx = defense_x+i
    if i == -8 or i == 7 then
      assert(s.create_entity{name="entity-ghost", inner_name="stone-wall", position={gx,-1350.5}, force=f})
    else
      local wall = put("stone-wall", gx, -1350.5)
      if i % 4 == 0 then wall.health = 175 end
    end
  end
  s.request_to_generate_chunks({defense_x,-1382}, 2)
  storage.mine_service[#storage.mine_service+1] = {name=name:sub(1,4):lower(), stop=stop, x=defense_x, shelf={port_x,-1300}}
end
s.force_generate_chunk_requests()
f.chart(s, {{-310,-1395},{56,-1258}})
f.chart(s, {{-291,-500},{-198,-412}})
return "Maintenance dispatch and both mine yards commissioned"
