local world={}
local d=defines.direction


function world.fixtures(s)
  s.request_to_generate_chunks({0,0},3)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do if e.type~='character' then e.destroy() end end
  s.destroy_decoratives{}
  local tiles={}
  for x=-64,63 do for y=-32,31 do
    local pad=x>=-28 and x<28 and y>=-1 and y<2
    tiles[#tiles+1]={name=pad and 'refined-hazard-concrete-left' or 'refined-concrete',position={x,y}}
  end end
  s.set_tiles(tiles)
  s.always_day=true
  s.peaceful_mode=true
  local force=game.forces.player
  local f={fixed={},belts={},north={},south={},furnaces={},sources={},inputs={},beacons={},pad={x1=-28,x2=28,y1=-1,y2=2}}
  local function put(name,x,y,direction)
    local e=assert(s.create_entity{name=name,position={x,y},direction=direction or 0,force=force},name..' at '..x..','..y)
    e.minable=false
    e.destructible=false
    e.rotatable=false
    e.operable=false
    f.fixed[#f.fixed+1]={entity=e,name=name,position=e.position,direction=e.direction,force=e.force.index}
    return e
  end
  for x=-28,28 do f.belts[#f.belts+1]=put('transport-belt',x+.5,.5,d.east) end
  local exit_read=f.belts[#f.belts].get_or_create_control_behavior()
  exit_read.read_contents=true
  exit_read.read_contents_mode=defines.control_behavior.transport_belt.content_read_mode.hold
  for _,side in ipairs{-1,1} do
    for i=0,12 do
      local x=-25.5+i*4
      local furnace=put('electric-furnace',x,side==-1 and -2.5 or 3.5)
      f.furnaces[#f.furnaces+1]=furnace
      f[side==-1 and 'north' or 'south'][#f[side==-1 and 'north' or 'south']+1]=furnace
      local chest=put('steel-chest',x,side==-1 and -5.5 or 6.5)
      chest.insert{name='iron-ore',count=2400}
      f.sources[#f.sources+1]=chest
      f.inputs[#f.inputs+1]=put('bulk-inserter',x,side==-1 and -4.5 or 5.5,side==-1 and d.north or d.south)
    end
  end
  for x=-24,24,8 do
    put('substation',x,-9)
    put('substation',x,10)
  end
  for _,x in ipairs{-28,-20,-12,-4,4,12,20} do
    for _,y in ipairs{-7.5,8.5} do
      local beacon=put('beacon',x,y)
      beacon.get_module_inventory().insert{name='speed-module-3',count=2}
      beacon.active=false
      f.beacons[#f.beacons+1]=beacon
    end
  end
  local power=put('electric-energy-interface',-31,-9)
  put('substation',-31,.5)
  power.power_production=100000000
  power.electric_buffer_size=100000000
  power.energy=100000000
  f.loader=put('loader',30,.5,d.east)
  f.loader.loader_type='input'
  f.loader.direction=d.east
  f.sink=put('infinity-chest',31.5,.5)
  f.sink.remove_unfiltered_items=true
  put('roboport',0,15)
  f.board=put('constant-combinator',27,1.5,d.east)
  force.add_chart_tag(s,{position={27,1.5},text='Shift board'})
  for _,v in ipairs(f.fixed) do v.direction=v.entity.direction end
  return f
end

return world
