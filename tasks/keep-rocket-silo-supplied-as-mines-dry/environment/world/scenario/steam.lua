local steam = {}
local d = defines.direction

function steam.build(ctx)
  local put = ctx.put
  local grid = {boilers={}, burners={}, engines={}, radars={}, seam={}, drills={}, reservoirs={}, accumulators={}}
  for _, x in ipairs{31.5,37.5,43.5,49.5} do
    local boiler = put('boiler',x,70)
    grid.boilers[#grid.boilers+1] = boiler
    local arm = put('burner-inserter',x,71.5,d.south)
    arm.burner.inventory.insert{name='coal',count=1}
    grid.burners[#grid.burners+1] = arm
    put('pipe',x,68.5)
    put('pipe',x,67.5)
    grid.engines[#grid.engines+1] = put('steam-engine',x,64.5)
    grid.engines[#grid.engines+1] = put('steam-engine',x,59.5)
  end
  for x = 27.5,53.5 do
    if (x-30.5)%6 >= 3 or x < 30.5 or x > 50.5 then put('pipe',x,70.5) end
  end
  grid.reservoirs[1] = put('storage-tank',25.5,69.5)
  grid.reservoirs[2] = put('storage-tank',55.5,71.5)
  for _, tank in ipairs(grid.reservoirs) do tank.fluidbox[1] = {name='water',amount=25000} end
  for x = 24.5,49.5 do put('transport-belt',x,72.5,d.east) end
  for x = 10.5,24.5 do
    put('transport-belt',x,74.5,x == 24.5 and d.north or d.east)
  end
  put('transport-belt',24.5,73.5,d.north)
  for _, x in ipairs{10.5,14.5,18.5} do
    for dx = -1,1 do
      local e = put('coal',x+dx,76.5,nil,{amount=28,force='neutral'})
      grid.seam[#grid.seam+1] = {entity=e,position=e.position,amount=e.amount}
    end
    grid.drills[#grid.drills+1] = put('electric-mining-drill',x,76.5,d.north)
  end
  grid.boilers[1].burner.inventory.insert{name='coal',count=12}
  for _, p in ipairs{{15,81},{24,78},{27,62},{41,65},{54,62},{66,61},{66,47}} do
    put('substation',p[1],p[2])
  end
  grid.main_output = put('substation',44,54,nil,{configurable=true})
  for i = 1,4 do
    grid.accumulators[i] = put('accumulator',52+i*2,65)
    grid.accumulators[i].energy = 1000000
  end
  for i = 0,11 do
    local x, y = 59.5+(i%4)*4, 51.5+math.floor(i/4)*4
    grid.radars[i+1] = put('radar',x,y)
    grid.radars[i+1].active = false
  end
  ctx.label(15,78.7,'LOCAL BOILER COAL — FINITE')
  ctx.label(26.5,73.9,'FREIGHT COAL IN')
  ctx.label(43,75.6,'STEAM ISLAND: BURNER FEED')
  ctx.label(65,48.2,'SHARED GRID LOAD')
  return grid
end

function steam.blackstart(ctx)
  local put = ctx.put
  local x, y = 6.5, 56
  local boiler = put('boiler',x,y)
  local burner = put('burner-inserter',x,y+1.5,d.south)
  burner.burner.inventory.insert{name='coal',count=1}
  boiler.burner.inventory.insert{name='coal',count=3}
  put('transport-belt',x,y+2.5,d.east)
  put('pipe',x,y-1.5)
  put('pipe',x,y-2.5)
  put('steam-engine',x,y-5.5)
  put('steam-engine',x,y-10.5)
  put('pipe',x+2,y+.5)
  put('pipe',x+3,y+.5)
  local tank = put('storage-tank',x+5,y+1.5)
  tank.fluidbox[1] = {name='water',amount=25000}
  local output = put('substation',3,45,nil,{configurable=true})
  ctx.label(5.5,y+5,'ISOLATED YARD BOILER — FREIGHT COAL IN')
  return {boiler=boiler,burner=burner,output=output,tank=tank}
end

function steam.load(grid, n)
  for i, e in ipairs(grid.radars) do e.active = i <= n end
end

return steam
