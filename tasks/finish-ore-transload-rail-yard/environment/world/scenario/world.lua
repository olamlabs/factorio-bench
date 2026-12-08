local routes=require('routes')
local world={}
local d=defines.direction

function world.wires(entity)
  local wires={}
  for _,connector in pairs(entity.get_wire_connectors(false)) do
    for _,connection in pairs(connector.real_connections) do
      local target=connection.target
      if connector.wire_connector_id==defines.wire_connector_id.pole_copper then
        wires[#wires+1]=string.format('%d:%d:%d',connector.wire_connector_id,target.owner.unit_number,target.wire_connector_id)
      end
    end
  end
  table.sort(wires)
  return table.concat(wires,'|')
end

function world.arrive(f,index,iron,copper)
  local inv=f.wagons[index].get_inventory(defines.inventory.cargo_wagon)
  inv.clear()
  assert(inv.insert{name='iron-ore',count=iron}==iron)
  assert(inv.insert{name='copper-ore',count=copper}==copper)
end

function world.fixtures(s)
  s.request_to_generate_chunks({0,0},4)
  s.force_generate_chunk_requests()
  for _,e in pairs(s.find_entities()) do if e.type~='character' then e.destroy() end end
  local tiles={}
  for x=-80,79 do for y=-56,55 do
    tiles[#tiles+1]={name=x>=-55 and x<=31 and y>=-34 and y<=40 and 'lab-dark-1' or 'out-of-map',position={x,y}}
  end end
  s.set_tiles(tiles)
  s.destroy_decoratives{}
  s.always_day=true
  s.peaceful_mode=true
  local f={fixed={},wagons={},outputs={},buffers={},loaders={},engines={},boilers={},fuel={},burners={},radars={},feeders={},tanks={},accumulators={},poles={}}
  local force=game.forces.player
  local function put(name,x,y,direction,kind)
    local spec={name=name,position={x,y},direction=direction or 0,force=force}
    if kind then spec.type=kind end
    local e=assert(s.create_entity(spec),name..' at '..x..','..y)
    e.minable=false
    e.destructible=false
    e.rotatable=false
    e.operable=false
    f.fixed[#f.fixed+1]={entity=e,name=name,position=e.position,direction=e.direction,force=e.force.index}
    return e
  end
  for i,station in ipairs{{-8,-9},{0,9}} do
    local x,y=station[1],station[2]
    for rx=x-14,x+6,2 do put('straight-rail',rx,y,d.east) end
    local w=put('cargo-wagon',x,y,d.east)
    put('locomotive',x-7,y,d.east)
    w.train.manual_mode=true
    f.wagons[i]=w
    for _,side in ipairs{-1,1} do
      local ore=side==-1 and 'iron-ore' or 'copper-ore'
      for col=-3,2 do
        local bx=x+col+.5
        local loader=put('bulk-inserter',bx,y+side*1.5,side==-1 and d.south or d.north)
        loader.operable=true
        loader.use_filters=true
        loader.set_filter(1,ore)
        f.loaders[#f.loaders+1]={entity=loader,filter=loader.get_filter(1)}
        local chest=put('steel-chest',bx,y+side*2.5)
        chest.operable=true
        f.buffers[#f.buffers+1]=chest
        f.feeders[#f.feeders+1]={x=bx,y=y+side*3.5,direction=side==-1 and d.south or d.north}
      end
    end
  end
  for _,r in ipairs(routes) do
    local x,y,kind,dir,role=r[1],r[2],r[3],r[4],r[5]
    if kind~='g' and kind~='m' then
      local entity=put(kind=='u' and 'express-underground-belt' or 'express-transport-belt',x,y,dir,role)
      entity.operable=true
      if kind=='s' then
        local ore=y< -10 and 'iron-ore' or 'copper-ore'
        f.outputs[#f.outputs+1]={entity=entity,ore=ore}
      end
    end
  end
  table.sort(f.outputs,function(a,b)
    if a.ore~=b.ore then return a.ore=='iron-ore' end
    return a.entity.position.y<b.entity.position.y
  end)
  for i,y in ipairs{-15,11} do
    local x=-45.5
    f.boilers[i]=put('boiler',x,y)
    local tank=put('storage-tank',x+5,y+1.5)
    tank.fluidbox[1]={name='water',amount=25000}
    f.tanks[i]=tank
    put('pipe',x+2,y+.5)
    put('pipe',x+3,y+.5)
    put('pipe',x,y-1.5)
    put('pipe',x,y-2.5)
    f.engines[#f.engines+1]=put('steam-engine',x,y-5.5)
    f.engines[#f.engines+1]=put('steam-engine',x,y-10.5)
    local fuel=put('steel-chest',x,y+2.5)
    fuel.insert{name='coal',count=32}
    f.fuel[i]=fuel
    local inserter=put('burner-inserter',x,y+1.5,d.south)
    inserter.burner.inventory.insert{name='coal',count=2}
    f.burners[i]=inserter
    f.poles[#f.poles+1]=put('substation',-49,y-5)
    f.poles[#f.poles+1]=put('substation',-38,y-5)
  end
  for _,pos in ipairs{{-49,-7},{-38,-7},{-25,-9},{-15,-9},{-3,-17},{-8,0},{6,9},{-25,8},{-15,10}} do
    local chosen
    for dist=0,5 do
      if chosen then break end
      for dx=-dist,dist do
        if chosen then break end
        for dy=-dist,dist do
          if math.max(math.abs(dx),math.abs(dy))==dist then
            local x,y=pos[1]+dx,pos[2]+dy
            if s.can_place_entity{name='substation',position={x,y},force=force} then
              chosen=put('substation',x,y)
              f.poles[#f.poles+1]=chosen
              break
            end
          end
        end
      end
    end
    assert(chosen,'substation placement')
  end
  for i=0,7 do
    local e=put('accumulator',-51+i%4*3,17+math.floor(i/4)*3)
    e.energy=5000000
    f.accumulators[#f.accumulators+1]=e
  end
  f.poles[#f.poles+1]=put('substation',-46,23)
  f.poles[#f.poles+1]=put('substation',-36,20)
  for i=0,15 do
    local radar=put('radar',-52.5+i*4,32.5)
    radar.active=false
    f.radars[#f.radars+1]=radar
  end
  for _,x in ipairs{-48,-32,-16,0,14} do
    f.poles[#f.poles+1]=put('substation',x,37)
  end
  for _,v in ipairs(f.fixed) do
    local e=v.entity
    v.wires=world.wires(e)
    v.operable=e.operable
    v.rotatable=e.rotatable
    if e.type=='underground-belt' then v.underground_type=e.belt_to_ground_type end
    if e.type=='cargo-wagon' or e.type=='locomotive' then
      v.orientation=e.orientation
      v.train_id=e.train.id
    end
  end
  for i,w in ipairs(f.wagons) do world.arrive(f,i,1000,1000) end
  local labels={{-8,-7,'NORTH SIDING'},{0,11,'SOUTH SIDING'},{-45,-30,'SHARED STEAM MICROGRID'},{-45,24,'FINITE RESERVE'},{-22,29.5,'COMPETING YARD RADAR BANK'}}
  for _,v in ipairs(labels) do rendering.draw_text{text=v[3],surface=s,target={v[1],v[2]},color={1,1,1},scale=1.5} end
  for i,out in ipairs(f.outputs) do
    local p=out.entity.position
    rendering.draw_text{text=(out.ore=='iron-ore' and 'IRON ' or 'COPPER ')..i,surface=s,target={p.x,p.y-1.2},color={1,1,1},scale=1.1}
  end
  return f
end

return world
