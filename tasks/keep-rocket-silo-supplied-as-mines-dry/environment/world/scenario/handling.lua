local handling = {}
local d = defines.direction

function handling.setup(ctx,world)
  local put = ctx.put
  local function path(name,x,y,dx,dy,last,direction)
    for i = 0,last do put(name,x+i*dx,y+i*dy,direction) end
  end
  local function fast(x,y,dx,dy,last,dir) path('fast-transport-belt',x,y,dx,dy,last,dir) end
  local function slow(x,y,dx,dy,last,dir) path('transport-belt',x,y,dx,dy,last,dir) end

  fast(5.5,-9.5,1,0,4,d.east)
  fast(15.5,-9.5,1,0,0,d.east)
  fast(16.5,-10.5,0,-1,1,d.north)
  fast(16.5,-18.5,0,-1,1,d.north)
  fast(17.5,-20.5,1,0,1,d.east)
  fast(24.5,-20.5,1,0,1,d.east)

  fast(5.5,-3.5,1,0,6,d.east)
  fast(20.5,-3.5,1,0,0,d.east)
  fast(21.5,-2.5,0,1,1,d.south)
  fast(21.5,5.5,0,1,4,d.south)
  fast(21.5,16.5,0,1,2,d.south)
  fast(22.5,19.5,1,0,4,d.east)
  put('bulk-inserter',27.5,19.5,d.west)

  slow(5.5,11.5,1,0,5,d.east)
  slow(13.5,11.5,1,0,3,d.east)
  slow(17.5,12.5,0,1,4,d.south)
  slow(17.5,23.5,0,1,16,d.south)
  slow(17.5,46.5,0,1,14,d.south)
  slow(17.5,67.5,0,1,4,d.south)
  slow(18.5,72.5,1,0,5,d.east)

  slow(11.5,13.5,-1,0,6,d.west)
  slow(4.5,14.5,0,1,8,d.south)
  slow(4.5,29.5,0,1,12,d.south)
  slow(4.5,48.5,0,1,8,d.south)

  local yard = put('substation',11,-2)
  local yard_input = put('substation',2,13,nil,{configurable=true})
  local plant_input = put('substation',44,32,nil,{configurable=true})
  local side = {[yard.unit_number]=true,[yard_input.unit_number]=true}
  for _, e in ipairs{yard,yard_input} do
    local copper = e.get_wire_connector(defines.wire_connector_id.pole_copper,false)
    for _, connection in pairs(copper.real_connections) do
      if not side[connection.target.owner.unit_number] then
        copper.disconnect_from(connection.target)
      end
    end
  end
  for _, port in pairs(world.rail.ports) do
    for _, e in ipairs(port.chests) do e.get_inventory(defines.inventory.chest).set_bar(2) end
  end
  world.factory.iron_input.get_inventory(defines.inventory.chest).set_bar(5)
  world.factory.copper_input.get_inventory(defines.inventory.chest).set_bar(11)
  ctx.label(2,15.8,'YARD POWER CONTACT')
  ctx.label(42,34.5,'WORKS POWER CONTACT')
  ctx.label(44,56,'MAIN STEAM CONTACT')
  ctx.label(3,42.7,'YARD STEAM CONTACT')
  ctx.label(18,73.6,'FREIGHT COAL TO WORKS')
  return {yard_input=yard_input,plant_input=plant_input,yard_arm=world.rail.ports['iron-ore'].arms[1]}
end

return handling
