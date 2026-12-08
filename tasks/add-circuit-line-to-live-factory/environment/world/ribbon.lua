local s, f = game.surfaces[1], game.forces.player
local d = defines.direction

local function put(name, x, y, direction, mode)
  local spec = {name=name, position={x,y}, force=f, direction=direction, type=mode}
  assert(s.can_place_entity(spec), name.." blocked at "..x..","..y)
  return assert(s.create_entity(spec))
end

local function belt(x, y, direction)
  return put("transport-belt", x, y, direction)
end

local function tunnel(x, y, x2, y2, direction, name)
  name=name or "underground-belt"
  local input = put(name, x, y, direction, "input")
  local output = put(name, x2, y2, direction, "output")
  assert(input.neighbours==output, "unpaired belt tunnel at "..x..","..y)
  return output
end

local function wire_meter(meter, reader)
  local arm=meter.get_or_create_control_behavior()
  arm.circuit_enable_disable=true
  arm.circuit_condition={first_signal={type="item",name="copper-plate"},comparator="<",constant=24}
  local belt_behavior=reader.get_or_create_control_behavior()
  belt_behavior.read_contents=true
  belt_behavior.read_contents_mode=defines.control_behavior.transport_belt.content_read_mode.entire_belt_hold
  local red=defines.wire_connector_id.circuit_red
  assert(reader.get_wire_connector(red,true).connect_to(meter.get_wire_connector(red,true)))
end

local function pipe(name, x, y, direction)
  for _,entity in pairs(s.find_entities_filtered{area={{x-0.48,y-0.48},{x+0.48,y+0.48}},
      type={"tree","simple-entity","cliff"}}) do entity.destroy() end
  return put(name,x,y,direction)
end

local function buried_water(x, y, x2, y2, ends)
  local a=pipe("pipe-to-ground",x,y,ends[1])
  local b=pipe("pipe-to-ground",x2,y2,ends[2])
  for _,connection in ipairs(a.fluidbox.get_pipe_connections(1)) do
    if connection.connection_type=="underground" and connection.target and connection.target.owner==b then return end
  end
  error("unpaired water main at "..x..","..y)
end

for x=5,26 do
  assert(s.find_entity("transport-belt", {x+0.5,-119.5})).destroy()
end
for x=-22,-6 do
  assert(s.find_entity("transport-belt", {x+0.5,-119.5})).destroy()
end
for y=-125,-100 do
  assert(s.find_entity("transport-belt",{70.5,y+0.5})).destroy()
end
for _,x in ipairs({-71.5,-68.5}) do
  assert(s.find_entity("electric-mining-drill",{x,-201.5})).destroy()
end

local tiles = {}
local function water(x1, y1, x2, y2, bank)
  for y=y1,y2 do
    for x=x1,x2 do
      if not bank or x~=bank then
        local p={x+0.5,y+0.5}
        local fixture=s.find_entities_filtered{area={{x+0.05,y+0.05},{x+0.95,y+0.95}}, force=f}
        if #fixture==0 then
          for _,entity in pairs(s.find_entities_filtered{area={{x,y},{x+1,y+1}},
            type={"tree","simple-entity","cliff","resource"}}) do entity.destroy() end
          tiles[#tiles+1]={name="water",position=p}
        end
      end
    end
  end
end
water(-73,-206,-64,-200)
water(-100,-177,-19,-156)
water(-100,-154,-19,-125)
water(-18,-157,68,-125)
water(-75,-123,-40,-120)
water(-75,-119,-20,-84)
water(-39,-123,19,-120,12)
water(23,-123,68,-120,26)
water(6,-122,25,-119,12)
water(-19,-118,3,-112)
water(-8,-111,-5,-103)
water(-19,-111,-9,-84)
water(2,-111,3,-100)
water(-8,-102,3,-100)
water(-8,-99,3,-84)
water(23,-118,25,-100)
water(22,-113,22,-106)
water(25,-120,74,-112,26)
water(25,-110,74,-101,26)
water(28,-99,74,-98)
water(-74,-97,74,-59)
water(4,-108,11,-108,5)
water(11,-110,11,-102)
water(5,-112,10,-108)
water(5,-103,9,-102)
water(15,-118,20,-114)
water(-22,-120,-6,-119)
s.set_tiles(tiles, true, false, false)
local land={}
for _,p in ipairs({{-21,-121},{-20,-121},{-20,-122},{-20,-123},{-5,-119},{-5,-118},
    {9,-123},{10,-123},{10,-122},{10,-120},{10,-119},{9,-119},{5,-119},
    {18,-92},{18,-91},{18,-81},{18,-80},{18,-70},{18,-69},{18,-59}}) do
  land[#land+1]={name="concrete",position=p}
end
s.set_tiles(land,true,false,false)

local outlet=assert(s.find_entity("transport-belt",{-21.5,-120.5}))
outlet.direction=d.east
assert(outlet.direction==d.east)
belt(-20.5,-120.5,d.east)
belt(-19.5,-120.5,d.north)
belt(-19.5,-121.5,d.north)
local relay=belt(-19.5,-122.5,d.north)
local consignment=put("steel-chest",-4.5,-117.5)
assert(consignment.insert{name="copper-plate",count=1000}==1000)
put("bulk-inserter",-4.5,-118.5,d.south)
local condition=relay.get_or_create_control_behavior()
condition.circuit_enable_disable=true
condition.circuit_condition={first_signal={type="item",name="copper-plate"},comparator="<",constant=300}
local red=defines.wire_connector_id.circuit_red
local signal=consignment.get_wire_connector(red,true)
for _,e in ipairs({
  assert(s.find_entity("medium-electric-pole",{-4.5,-121.5})),
  assert(s.find_entity("medium-electric-pole",{-12.5,-121.5})), relay,
}) do
  local next_hop=e.get_wire_connector(red,true)
  assert(signal.connect_to(next_hop))
  signal=next_hop
end

assert(s.find_entity("medium-electric-pole",{4.5,-100.5})).destroy()
put("medium-electric-pole",5.5,-100.5)
assert(s.find_entity("transport-belt", {4.5,-119.5})).direction=d.south
for y=-119,-115 do belt(4.5,y+0.5,d.south) end
tunnel(4.5,-113.5,4.5,-110.5,d.south)
belt(4.5,-109.5,d.south)
tunnel(4.5,-108.5,4.5,-106.5,d.south)
for y=-106,-102 do belt(4.5,y+0.5,d.south) end
wire_meter(put("fast-inserter",4.5,-100.5,d.north),belt(4.5,-99.5,d.east))
for x=5,9 do belt(x+0.5,-99.5,d.east) end
tunnel(10.5,-99.5,14.5,-99.5,d.east)
for x=15,20 do belt(x+0.5,-99.5,d.east) end
belt(21.5,-99.5,d.south)
belt(21.5,-98.5,d.east)
belt(22.5,-98.5,d.east)
tunnel(23.5,-98.5,26.5,-98.5,d.east)
belt(27.5,-98.5,d.north)
belt(27.5,-99.5,d.west)
belt(26.5,-99.5,d.north)
for y=-101,-105,-1 do belt(26.5,y+0.5,d.north) end
for y=-106,-109,-1 do belt(26.5,y+0.5,d.north) end
tunnel(26.5,-109.5,26.5,-113.5,d.north)
for y=-115,-119,-1 do belt(26.5,y+0.5,d.north) end
belt(26.5,-119.5,d.east)

assert(s.find_entity("transport-belt",{46.5,-111.5})).destroy()
wire_meter(put("fast-inserter",46.5,-111.5,d.south),
  assert(s.find_entity("transport-belt",{46.5,-112.5})))
local remaining_campus_stock=20
for _,e in pairs(s.find_entities_filtered{type={"transport-belt","underground-belt","splitter"},
    area={{25,-120},{54,-99}},force=f}) do
  for i=1,e.get_max_transport_line_index() do
    local lane=e.get_transport_line(i)
    local count=lane.get_item_count("copper-plate")
    local keep=math.min(count,remaining_campus_stock)
    if count>keep then lane.remove_item{name="copper-plate",count=count-keep} end
    remaining_campus_stock=remaining_campus_stock-keep
  end
end

for _, furnace in pairs(s.find_entities_filtered{name="stone-furnace",
  area={{-43,-174},{-23,-127}}, force=f}) do
  local pos=furnace.position
  local input=furnace.get_inventory(defines.inventory.furnace_source)
  local output=furnace.get_inventory(defines.inventory.furnace_result)
  local fuel=furnace.get_fuel_inventory()
  local items={}
  for i, inv in ipairs({input,output,fuel}) do items[i]=inv.get_contents() end
  furnace.destroy()
  local upgraded=put("steel-furnace",pos.x,pos.y)
  for i, inv in ipairs({upgraded.get_inventory(defines.inventory.furnace_source),
    upgraded.get_inventory(defines.inventory.furnace_result),upgraded.get_fuel_inventory()}) do
    for _, stack in pairs(items[i]) do assert(inv.insert(stack)==stack.count) end
  end
end

assert(s.find_entity("offshore-pump",{40.5,-43.5})).destroy()
assert(s.find_entity("steam-engine",{49.5,-23.5})).destroy()
local former_pond={}
for y=-49,-45 do
  for x=38,42 do former_pond[#former_pond+1]={name="grass-1",position={x,y}} end
end
s.set_tiles(former_pond,true,false,false)
for y=-108,-103 do pipe("pipe",18.5,y+0.5) end
buried_water(18.5,-101.5,18.5,-91.5,{d.north,d.south})
for y=-90.5,-57.5,11 do buried_water(18.5,y,18.5,y+10,{d.north,d.south}) end
for y=-47,-43 do pipe("pipe",18.5,y+0.5) end
buried_water(19.5,-42.5,29.5,-42.5,{d.west,d.east})
buried_water(30.5,-42.5,39.5,-42.5,{d.west,d.east})

assert(s.find_entity("steel-chest",{32.5,-118.5})).get_inventory(defines.inventory.chest).clear()
assert(s.find_entity("fast-inserter",{32.5,-117.5})).destroy()
local store=assert(s.find_entity("steel-chest",{22.5,-99.5}))
store.get_inventory(defines.inventory.chest).clear()
for name,count in pairs({
  ["assembling-machine-3"]=4,["assembling-machine-1"]=1,["transport-belt"]=42,
  ["fast-transport-belt"]=42,["underground-belt"]=15,["fast-underground-belt"]=12,
  ["splitter"]=4,["fast-inserter"]=31,["bulk-inserter"]=2,["inserter"]=6,
  ["long-handed-inserter"]=4,["medium-electric-pole"]=15,["iron-chest"]=3,["pipe-to-ground"]=4,
  ["productivity-module-3"]=9,["efficiency-module-3"]=11,["speed-module-3"]=5,["coal"]=16,
}) do assert(store.insert{name=name,count=count}==count) end
local surplus=assert(s.find_entity("steel-chest",{3.5,-108.5}))
surplus.get_inventory(defines.inventory.chest).clear()
assert(s.find_entity("passive-provider-chest",{22.5,-103.5})).destroy()
local dock=put("passive-provider-chest",7.5,-117.5)
dock.minable=false
storage.circuit_dispatch=dock

assert(f.add_research("electric-energy-distribution-1"))
assert(f.add_research("modules"))
for _,tag in pairs(f.find_chart_tags(s,{{3,-124},{35,-97}})) do tag.destroy() end
f.add_chart_tag(s,{position=dock.position,text="Dispatch",icon={type="item",name="electronic-circuit"}})
f.add_chart_tag(s,{position=consignment.position,text="Stock",icon={type="item",name="copper-plate"}})

local fuel_foundations={}
for x=22,69 do fuel_foundations[#fuel_foundations+1]={name="concrete",position={x,-126}} end
for x=32,69 do
  if x~=57 then fuel_foundations[#fuel_foundations+1]={name="concrete",position={x,-99}} end
end
for _,p in ipairs({{22,-125},{23,-102},{29,-102},{30,-102},{31,-102},{32,-102}}) do
  fuel_foundations[#fuel_foundations+1]={name="concrete",position=p}
end
s.set_tiles(fuel_foundations,true,false,false)
assert(s.find_entity("transport-belt",{70.5,-125.5})).direction=d.west
for x=23,69 do belt(x+0.5,-125.5,d.west) end
belt(22.5,-125.5,d.south)
local fast="fast-underground-belt"
local fuel_head=tunnel(22.5,-124.5,22.5,-117.5,d.south,fast)
tunnel(23.5,-101.5,29.5,-101.5,d.east,fast)
for x=30,31 do belt(x+0.5,-101.5,d.east) end
tunnel(32.5,-101.5,32.5,-99.5,d.south,fast)
for x=32,55 do belt(x+0.5,-98.5,d.east) end
tunnel(56.5,-98.5,58.5,-98.5,d.east,fast)
for x=59,69 do belt(x+0.5,-98.5,d.east) end
local function clear_coal(x,y)
  local e=assert(s.find_entity("transport-belt",{x,y}))
  for i=1,2 do
    local lane=e.get_transport_line(i)
    local count=lane.get_item_count("coal")
    if count>0 then lane.remove_item{name="coal",count=count} end
  end
end
for y=-99,-54 do clear_coal(70.5,y+0.5) end
for x=36,70 do clear_coal(x+0.5,-52.5) end
for y=-52,-45 do clear_coal(36.5,y+0.5) end
for x=36,38 do clear_coal(x+0.5,-43.5) end
for y=-43,-24 do clear_coal(38.5,y+0.5) end
local reserve=put("steel-chest",38.5,-51.5)
assert(reserve.insert{name="coal",count=560}==560)
put("burner-inserter",37.5,-51.5,d.east)
for _,y in ipairs({-38.5,-33.5,-28.5,-23.5}) do
  local stoker=assert(s.find_entity("burner-inserter",{39.5,y}))
  local direction=stoker.direction
  stoker.destroy()
  put("inserter",39.5,y,direction)
end
f.add_chart_tag(s,{position=fuel_head.position,text="Live coal",icon={type="item",name="coal"}})
f.add_chart_tag(s,{position={23.5,-101.5},text="Fuel return",icon={type="item",name="coal"}})
f.add_chart_tag(s,{position=reserve.position,text="Coal reserve",icon={type="item",name="coal"}})

local function expand_science(x,y,modules)
  local old=assert(s.find_entity("assembling-machine-1",{x,y}))
  local recipe=assert(old.get_recipe()).name
  local inventories={defines.inventory.assembling_machine_input,defines.inventory.assembling_machine_output}
  local stock={}
  for i,inventory in ipairs(inventories) do stock[i]=old.get_inventory(inventory).get_contents() end
  old.destroy()
  local assembler=put("assembling-machine-3",x,y)
  assembler.set_recipe(recipe)
  for i,inventory in ipairs(inventories) do
    for _,stack in ipairs(stock[i]) do
      assert(assembler.get_inventory(inventory).insert(stack)==stack.count)
    end
  end
  for module,count in pairs(modules) do
    assert(assembler.get_module_inventory().insert{name=module,count=count}==count)
  end
end
for _,p in ipairs({{36.5,-103.5},{48.5,-109.5}}) do
  expand_science(p[1],p[2],{["speed-module-3"]=1,["efficiency-module-3"]=3})
end

local board_position={39.5,-109.5}
local legacy_buffer=assert(s.find_entity("transport-belt",board_position))
local boards=legacy_buffer.get_transport_line(1).get_item_count("electronic-circuit")
  +legacy_buffer.get_transport_line(2).get_item_count("electronic-circuit")
legacy_buffer.destroy()
local board_stock=put("steel-chest",board_position[1],board_position[2])
assert(board_stock.insert{name="electronic-circuit",count=240+boards}==240+boards)
local fabricator_out=assert(s.find_entity("fast-inserter",{38.5,-109.5}))
local release=fabricator_out.get_or_create_control_behavior()
release.circuit_enable_disable=true
release.circuit_condition={first_signal={type="item",name="electronic-circuit"},comparator="<",constant=12}
assert(board_stock.get_wire_connector(red,true).connect_to(fabricator_out.get_wire_connector(red,true)))
f.add_chart_tag(s,{position=board_stock.position,text="Campus board stock",icon={type="item",name="electronic-circuit"}})

s.set_tiles({
  {name="concrete",position={35,-93}},{name="concrete",position={35,-92}},
  {name="concrete",position={36,-92}},{name="concrete",position={49,-91}},
  {name="concrete",position={50,-91}},
},true,false,false)
put("medium-electric-pole",35.5,-92.5)
put("steel-chest",35.5,-91.5)
put("fast-inserter",36.5,-91.5,d.east)
put("steel-chest",50.5,-90.5)
put("fast-inserter",49.5,-90.5,d.west)

for _,area in ipairs({{{-104,-192},{-66,-185}},{{-104,-205},{-88,-198}}}) do
  for _,drill in ipairs(s.find_entities_filtered{name="electric-mining-drill",area=area,force=f}) do
    local modules=drill.get_module_inventory()
    assert(modules.insert{name="speed-module",count=1}==1)
    assert(modules.insert{name="efficiency-module-2",count=1}==1)
  end
end
