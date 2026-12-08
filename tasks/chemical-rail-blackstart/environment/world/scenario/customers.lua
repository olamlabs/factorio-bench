local M={}
local D=defines.direction

function M.build(s,place,chests,tank)
  for _,name in ipairs{"advanced-circuit","accumulator","sulfuric-acid-barrel"} do
    tank.force.recipes[name].enabled=true
  end
  local function put(name,x,y,direction,recipe,kind)
    assert(s.can_place_entity{name=name,position={x,y},direction=direction or D.north,force="player"},
      name.." blocked at "..x..","..y)
    return place(name,x,y,direction,recipe,kind)
  end
  local function arm(x,y,direction,item)
    local e=put("fast-inserter",x,y,direction)
    if item then
      e.use_filters=true
      e.set_filter(1,item)
    end
  end
  local function stock(x,y,items)
    local e=put("steel-chest",x,y)
    for name,n in pairs(items or {}) do assert(e.insert{name=name,count=n}==n) end
  end
  local function wall(x,y)
    if s.can_place_entity{name="stone-wall",position={x,y},force="player"} then
      put("stone-wall",x,y)
    end
  end
  local function seal(x,y,r)
    for a=-r,r do
      wall(x+a,y-r-1)
      wall(x+a,y+r+1)
      wall(x-r-1,y+a)
      wall(x+r+1,y+a)
    end
  end

  local p=chests.plastic.position
  local plastic=put("assembling-machine-2",p.x+3,p.y,D.north,"advanced-circuit")
  arm(p.x+1,p.y,D.west,"plastic-bar")
  arm(p.x+3,p.y-2,D.north)
  stock(p.x+3,p.y-3,{["copper-cable"]=4000,["electronic-circuit"]=2000})
  arm(p.x+5,p.y,D.west)
  stock(p.x+6,p.y)
  seal(p.x+3,p.y,1)
  seal(p.x+3,p.y-3,0)
  seal(p.x+6,p.y,0)

  local b=chests.battery.position
  arm(b.x-1,b.y,D.east,"battery")
  put("transport-belt",b.x-2,b.y,D.south)
  put("underground-belt",b.x-2,b.y+1,D.south,nil,"input")
  put("underground-belt",b.x-2,b.y+3,D.south,nil,"output")
  arm(b.x-2,b.y+4,D.north)
  local battery=put("assembling-machine-1",b.x-2,b.y+6,D.north,"accumulator")
  arm(b.x-4,b.y+6,D.west)
  local iron=put("infinity-chest",b.x-5,b.y+6)
  iron.set_infinity_container_filter(1,{name="iron-plate",count=100,mode="at-least"})
  arm(b.x-4,b.y+7,D.east)
  stock(b.x-5,b.y+7)
  seal(b.x-2,b.y+6,1)
  seal(b.x-5,b.y+6,0)
  seal(b.x-5,b.y+7,0)
  for _,dy in ipairs{0,1,3} do seal(b.x-2,b.y+dy,0) end

  local a=tank.position
  put("pipe",a.x-1,a.y-2)
  put("pipe",a.x,a.y-2)
  local pump=put("pump",a.x+1.5,a.y-2,D.east)
  local red=defines.wire_connector_id.circuit_red
  assert(pump.get_wire_connector(red,true).connect_to(tank.get_wire_connector(red,true)))
  local control=pump.get_or_create_control_behavior()
  control.circuit_enable_disable=true
  control.circuit_condition={first_signal={type="fluid",name="sulfuric-acid"},comparator=">",constant=250}
  for x=a.x+3,a.x+7 do put("pipe",x,a.y-2) end
  put("pipe",a.x+7,a.y-1)
  local acid=put("assembling-machine-2",a.x+9,a.y-1,D.west,"sulfuric-acid-barrel")
  acid.direction=D.west
  for _,dy in ipairs{-2,-1} do
    arm(a.x+11,a.y+dy,D.east)
    stock(a.x+12,a.y+dy,{barrel=400})
  end
  arm(a.x+11,a.y,D.west)
  stock(a.x+12,a.y)
  arm(a.x+10,a.y+1,D.north)
  stock(a.x+10,a.y+2)
  seal(a.x+9,a.y-1,1)
  for dy=-2,0 do seal(a.x+12,a.y+dy,0) end
  seal(a.x+10,a.y+2,0)
  for x=a.x+3,a.x+7 do wall(x,a.y-3) end
  for x=a.x+3,a.x+6 do wall(x,a.y-1) end

  return {plastic=plastic,battery=battery,acid=acid}
end

return M
