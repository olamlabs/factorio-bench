local Customers=require("customers")
local M={}
local D=defines.direction

function M.build(s)
  local f={fixed={},boilers={},boiler_intakes={},engines={},wells={},refineries={},gas={},acid={},customers={},dispatch_chests={}}
  local function put(name,x,y,direction,recipe,kind)
    local e=assert(s.create_entity{name=name,position={x,y},direction=direction or D.north,force="player",type=kind},
                   name.." at "..x..","..y)
    e.minable=false
    e.rotatable=false
    e.destructible=false
    e.operable=false
    if recipe then assert(e.set_recipe(recipe),recipe) end
    f.fixed[#f.fixed+1]=e
    return e
  end
  local function pipe(x,y)
    return put("pipe",x,y)
  end
  local function under(x,y,u)
    put("pipe-to-ground",x,y,D.west)
    put("pipe-to-ground",u,y,D.east)
  end
  local function line(x,y,u,v)
    assert(x==u or y==v)
    for a=math.min(x,u),math.max(x,u) do
      for b=math.min(y,v),math.max(y,v) do pipe(a,b) end
    end
  end
  local function pond(x,y,u,v)
    local tiles={}
    for a=x,u do for b=y,v do tiles[#tiles+1]={name="water",position={a,b}} end end
    s.set_tiles(tiles)
  end
  local function duct(e,index,name)
    local at=M.port(e,index)
    local p=put(name or "pipe",at.x,at.y)
    return p.position
  end
  local function chest(x,y)
    local e=put("steel-chest",x,y)
    e.get_inventory(defines.inventory.chest).set_bar(2)
    return e
  end
  local function arm(x,y,direction)
    return put("fast-inserter",x,y,direction)
  end

  pond(74,15,77,21)
  put("offshore-pump",78.5,18.5,D.west)
  line(79.5,18.5,81.5,18.5)
  for i,x in ipairs{83.5,89.5} do
    f.boilers[i]=put("boiler",x,18)
    line(x,15.5,x,16.5)
    f.engines[2*i-1]=put("steam-engine",x,12.5)
    f.engines[2*i]=put("steam-engine",x,7.5)
    f.boiler_intakes[i]=put("burner-inserter",x,19.5,D.south)
    f.boiler_intakes[i].burner.inventory.insert{name="coal",count=1}
  end
  f.startup_intake=put("burner-inserter",90.5,19.5,D.south)
  f.startup_intake.burner.inventory.insert{name="coal",count=1}
  line(85.5,18.5,87.5,18.5)
  local function seal_port(x,y)
    if s.can_place_entity{name="stone-wall",position={x,y},force="player"} then put("stone-wall",x,y) end
  end
  for _,x in ipairs{83.5,89.5} do
    for dx=-1,1 do
      seal_port(x+dx,16.5)
      seal_port(x+dx,19.5)
    end
    for _,y in ipairs{17.5,18.5} do
      seal_port(x-2,y)
      seal_port(x+2,y)
    end
  end
  put("substation",86,10)
  put("substation",86,24)

  for i,x in ipairs{100.5,108.5,116.5,124.5} do
    local resource=assert(s.create_entity{name="crude-oil",position={x,-14.5},amount=620000})
    resource.minable=false
    resource.destructible=false
    f.fixed[#f.fixed+1]=resource
    local well=put("pumpjack",x,-14.5,D.south)
    f.wells[i]=well
    local outlet=duct(well,1)
    line(outlet.x,outlet.y+1,outlet.x,-9.5)
    local refinery=put("oil-refinery",x,-4.5,D.south,"basic-oil-processing")
    f.refineries[i]=refinery
    local feed=duct(refinery,1)
    line(feed.x,feed.y-1,feed.x,-10.5)
    local gas=duct(refinery,2)
    line(gas.x,gas.y+1,gas.x,-.5)
  end
  for x=98.5,126.5 do
    for _,y in ipairs{-9.5,.5} do
      if not s.find_entity("pipe",{x,y}) then pipe(x,y) end
    end
  end
  put("substation",104,-8)
  put("substation",120,-8)
  put("substation",104,7)
  put("substation",120,7)
  put("substation",104,23)
  put("substation",120,23)

  f.plastic=put("chemical-plant",99.5,7.5,D.north,"plastic-bar")
  f.sulfur=put("chemical-plant",109.5,7.5,D.north,"sulfur")
  f.solid=put("chemical-plant",121.5,7.5,D.north,"solid-fuel-from-petroleum-gas")
  for _,e in ipairs{f.plastic,f.sulfur,f.solid} do
    local port=duct(e,e==f.sulfur and 2 or 1)
    line(port.x,2.5,port.x,port.y-1)
  end
  f.gas[1]=put("storage-tank",130.5,1.5)
  line(127.5,3.5,131.5,3.5)
  for x=98.5,127.5 do
    if x~=100.5 and x~=112.5 and x~=124.5 and not s.find_entity("pipe",{x,2.5}) then pipe(x,2.5) end
  end
  pond(128,7,132,12)
  put("offshore-pump",127.5,9.5,D.east)
  line(124.5,9.5,126.5,9.5)
  line(124.5,5.5,124.5,8.5)
  line(123.5,4.5,124.5,4.5)
  under(119.5,4.5,122.5)
  under(109.5,4.5,118.5)
  local p=M.port(f.sulfur,1)
  line(p.x,p.y,p.x,4.5)

  f.acid_plant=put("chemical-plant",109.5,14.5,D.north,"sulfuric-acid")
  local water=duct(f.acid_plant,1)
  pipe(water.x,water.y-1)
  under(109.5,11.5,119.5)
  under(120.5,11.5,123.5)
  line(124.5,10.5,124.5,11.5)
  f.battery=put("chemical-plant",119.5,19.5,D.north,"battery")
  local acid=duct(f.acid_plant,2)
  line(acid.x+1,acid.y,110.5,acid.y)
  local electrolyte=duct(f.battery,1)
  line(116.5,electrolyte.y,electrolyte.x-1,electrolyte.y)
  pipe(116.5,18.5)
  f.acid[1]=put("storage-tank",114.5,17.5)

  arm(97.5,7.5,D.west)
  arm(99.5,9.5,D.north)
  f.dispatch_chests.plastic=chest(99.5,10.5)
  arm(110.5,9.5,D.north)
  arm(110.5,12.5,D.north)
  arm(107.5,14.5,D.west)
  arm(117.5,19.5,D.west)
  arm(121.5,19.5,D.east)
  arm(119.5,21.5,D.north)
  f.dispatch_chests.battery=chest(119.5,22.5)
  arm(121.5,9.5,D.north)

  f.ammo=put("assembling-machine-2",34.5,.5,D.north,"firearm-magazine")
  arm(36.5,.5,D.east)
  arm(34.5,2.5,D.north)
  for x=62.5,83.5 do put("transport-belt",x,24.5,D.east) end
  for x=88.5,119.5 do put("transport-belt",x,24.5,D.east) end
  for x=39.5,57.5 do put("transport-belt",x,4.5,D.west) end
  for i,x in ipairs{125.5,129.5} do f.customers[i]=put("radar",x,21.5) end
  put("substation",130,26)
  f.dispatch=Customers.build(s,put,f.dispatch_chests,f.acid[1])

  return f
end

function M.port(e,index)
  local c=assert(e.fluidbox.get_pipe_connections(index)[1],e.name.." fluidbox "..index)
  return c.target_position
end

return M
