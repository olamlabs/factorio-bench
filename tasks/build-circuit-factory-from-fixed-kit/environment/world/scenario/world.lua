local world={}
local d=defines.direction

world.PLOT={left=-20,right=20,top=0,bottom=40}
world.ACCUMULATOR_ENERGY=5000000
world.COAL=2400
world.PLATES=4800

local KIT={
  {name='assembling-machine-1',count=10},
  {name='inserter',count=30},
  {name='long-handed-inserter',count=6},
  {name='transport-belt',count=120},
  {name='underground-belt',count=10},
  {name='splitter',count=4},
  {name='small-electric-pole',count=20},
  {name='wooden-chest',count=4},
  {name='arithmetic-combinator',count=2},
  {name='decider-combinator',count=2},
  {name='power-switch',count=2},
}

function world.fixtures(s)
  s.request_to_generate_chunks({0,0},4)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do if e.type~='character' then e.destroy() end end
  local tiles={}
  for x=-80,79 do for y=-64,63 do
    local plot=x>=world.PLOT.left and x<world.PLOT.right and y>=world.PLOT.top and y<world.PLOT.bottom
    local water=x==-55 and (y==30 or y==31)
    tiles[#tiles+1]={name=water and 'water' or plot and ((x+y)%2==0 and 'lab-dark-1' or 'lab-dark-2') or 'grass-1',position={x,y}}
  end end
  s.set_tiles(tiles,true)
  s.destroy_decoratives{}
  s.always_day=true
  s.peaceful_mode=true
  local force=game.forces.player
  local f={fixed={},inputs={},sinks={},collectors={},banks={},drains={},radars={},boilers={},engines={},pipes={},coal={},burners={},accumulators={}}
  local function put(name,x,y,direction,open)
    local e=assert(s.create_entity{name=name,position={x,y},direction=direction or 0,force=force,create_build_effect_smoke=false},name..' at '..x..','..y)
    e.minable_flag=false
    e.destructible=false
    e.rotatable=false
    e.operable=open==true
    f.fixed[#f.fixed+1]={entity=e,name=name}
    return e
  end
  local function island(x,y)
    local pole=put('substation',x,y)
    pole.get_wire_connector(defines.wire_connector_id.pole_copper,true).disconnect_all()
    return pole
  end
  local function lamp(group,x,y)
    local combinator=put('constant-combinator',x,y)
    local behavior=combinator.get_or_create_control_behavior()
    behavior.add_section().set_slot(1,{value={type='virtual',name='signal-G',quality='normal'},min=1})
    local previous=combinator
    for _,inserter in ipairs(group) do
      previous.get_wire_connector(defines.wire_connector_id.circuit_red,true).connect_to(inserter.get_wire_connector(defines.wire_connector_id.circuit_red,true),true,defines.wire_origin.script)
      local control=inserter.get_or_create_control_behavior()
      control.circuit_enable_disable=true
      control.circuit_condition={first_signal={type='virtual',name='signal-G'},comparator='>',constant=0}
      previous=inserter
    end
    return combinator
  end

  for _,input in ipairs{{item='copper-plate',first=4,last=15,key='copper'},{item='iron-plate',first=24,last=35,key='iron'}} do
    local north,south={},{}
    for y=input.first,input.last do
      local dock=put('iron-chest',-20.5,y+.5)
      dock.get_inventory(defines.inventory.chest).set_bar(2)
      local feeder=put('steel-chest',-22.5,y+.5)
      assert(feeder.insert{name=input.item,count=world.PLATES}==world.PLATES)
      f.inputs[#f.inputs+1]={dock=dock,feeder=feeder,item=input.item}
      local bulk=put('bulk-inserter',-21.5,y+.5,d.west)
      local half=y<input.first+6 and north or south
      half[#half+1]=bulk
    end
    f.banks[input.key]={north=lamp(north,-24.5,input.first+3),south=lamp(south,-24.5,input.last-2)}
  end
  local upper,lower={},{}
  for y=14,25 do
    local dock=put('steel-chest',20.5,y+.5)
    dock.get_inventory(defines.inventory.chest).set_bar(2)
    local collector=put('steel-chest',22.5,y+.5)
    f.collectors[#f.collectors+1]=collector
    local bulk=put('bulk-inserter',21.5,y+.5,d.west)
    local half=y<20 and upper or lower
    half[#half+1]=bulk
    f.sinks[#f.sinks+1]=dock
  end
  f.drains.upper=lamp(upper,24.5,17)
  f.drains.lower=lamp(lower,24.5,23)

  for _,p in ipairs{{-29,9},{-29,31},{29,20}} do island(p[1],p[2]) end
  for _,p in ipairs{{-33.5,5.5},{-33.5,8.5},{-33.5,11.5},{-33.5,14.5},{-36.5,5.5},{-36.5,8.5},{-36.5,11.5},{-36.5,14.5},{-33.5,25.5},{-33.5,28.5},{-33.5,31.5},{-33.5,34.5},{-36.5,25.5},{-36.5,28.5},{-36.5,31.5},{-36.5,34.5},{33.5,14.5},{33.5,17.5},{33.5,20.5},{33.5,23.5},{36.5,14.5},{36.5,17.5},{36.5,20.5},{36.5,23.5}} do
    put('solar-panel',p[1],p[2])
  end

  f.pole=put('small-electric-pole',-20.5,19.5)
  f.kit=put('wooden-chest',-17.5,-3.5,nil,true)
  local kit=f.kit.get_inventory(defines.inventory.chest)
  for _,item in ipairs(KIT) do assert(kit.insert(item)==item.count) end

  for _,x in ipairs{-27.5,-33.5,-39.5,-45.5,-50.5} do put('small-electric-pole',x,19.5) end
  local bx,by=-59.5,30
  f.boilers[1]=put('boiler',bx,by)
  for _,p in ipairs{{bx+2,by+.5},{bx+3,by+.5},{bx,by-1.5},{bx,by-2.5}} do f.pipes[#f.pipes+1]=put('pipe',p[1],p[2]) end
  put('offshore-pump',bx+4,by+.5,d.east)
  f.engines[1]=put('steam-engine',bx,by-5.5)
  f.engines[2]=put('steam-engine',bx,by-10.5)
  f.coal[1]=put('steel-chest',bx,by+2.5)
  f.burners[1]=put('burner-inserter',bx,by+1.5,d.south)
  f.coal[1].insert{name='coal',count=world.COAL}
  f.burners[1].burner.inventory.insert{name='coal',count=2}
  for _,p in ipairs{{-54,24},{-48,10},{-60,10}} do put('substation',p[1],p[2]) end
  for i,p in ipairs{{-50,28},{-47,28},{-50,31},{-47,31},{-53,31},{-56,28}} do
    local a=put('accumulator',p[1],p[2])
    f.accumulators[i]=a
  end
  f.monitor=put('accumulator',-23,20,nil,true)
  f.accumulators[#f.accumulators+1]=f.monitor
  for i=0,5 do
    local radar=put('radar',-44.5-4*i,5.5)
    radar.active=false
    f.radars[#f.radars+1]=radar
  end
  for _,a in ipairs(f.accumulators) do a.energy=world.ACCUMULATOR_ENERGY end

  local labels={{-52,34.5,'STEAM MICROGRID'},{-54,0,'AUXILIARY RADAR LOAD'},{-22,2,'COPPER'},{-22,22,'IRON'},{22,12,'CIRCUIT SINKS'}}
  for _,v in ipairs(labels) do rendering.draw_text{text=v[3],surface=s,target={v[1],v[2]},color={1,1,1},scale=1.2} end
  return f
end

return world
