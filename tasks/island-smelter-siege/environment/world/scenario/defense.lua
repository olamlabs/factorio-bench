local M={kit={pipe=3,["transport-belt"]=4,splitter=1}}
local D=defines.direction
local raid_units={"small-biter","medium-biter","small-spitter"}

function M.build(ctx,q)
  local put=ctx.put
  local f={north={},south={},walls={},nests={}}
  q.defense=f
  local function belt(x,y,d) return put("transport-belt",x,y,d) end
  local function pipe(x,y) return put("pipe",x,y) end
  local function below(x,y,d,typ) put("underground-belt",x,y,d,{type=typ}) end
  local live={destructible=true}
  for x=-22.5,-34.5,-1 do if x~=-24.5 and x~=-25.5 then belt(x,14.5,D.west) end end
  belt(-36.5,13.5,D.west)
  belt(-37.5,13.5,D.north)
  belt(-37.5,12.5,D.north)
  below(-37.5,11.5,D.north,"input")
  below(-37.5,8.5,D.north,"output")
  for y=7.5,-16.5,-1 do belt(-37.5,y,D.north) end
  belt(-36.5,14.5,D.west)
  belt(-37.5,14.5,D.south)
  below(-37.5,15.5,D.south,"input")
  below(-37.5,17.5,D.south,"output")
  for y=18.5,21.5 do belt(-37.5,y,D.south) end
  for _,entry in ipairs({{"north",{-16.5,-12.5}},{"south",{18.5,21.5}}}) do
    for _,y in ipairs(entry[2]) do
      local gun=put("gun-turret",-40,math.floor(y)+1,D.north,live)
      gun.get_inventory(defines.inventory.turret_ammo).insert{name="firearm-magazine",count=10}
      put("inserter",-38.5,y,D.east,live)
      f[entry[1]][#f[entry[1]]+1]=gun
    end
  end
  for x=-22.5,-43.5,-1 do if x~=-29.5 and x~=-30.5 then belt(x,16.5,D.west) end end
  put("inserter",-44.5,16.5,D.east,live)
  f.repairs=put("passive-provider-chest",-45.5,16.5,D.north,live)
  f.repairs.get_inventory(defines.inventory.chest).set_bar(2)
  f.roboport=put("roboport",-45,0,D.north,live)
  f.roboport.get_inventory(defines.inventory.roboport_robot).insert{name="construction-robot",count=8}
  for _,y in ipairs({-22.5,24.5}) do
    for x=-49.5,-30.5 do
      if x~=-49.5 then f.walls[#f.walls+1]=put("stone-wall",x,y,D.north,live) end
    end
  end
  f.flamer=put("flamethrower-turret",-34,-16.5,D.north,live)
  for x=.5,-32.5,-1 do
    if x~=-8.5 and x~=-9.5 and x~=-10.5 then pipe(x,-6.5) end
  end
  for y=-7.5,-15.5,-1 do pipe(-32.5,y) end
  for _,p in ipairs({{9.5,-8.5},{1.5,-8.5},{-6.5,-8.5},{-14.5,-8.5},{-22.5,-8.5},{-30.5,-8.5}}) do
    put("medium-electric-pole",p[1],p[2],D.north)
  end
  for _,p in ipairs({{-40,-8},{-43,-17},{-41,12},{-43,20}}) do
    put("substation",p[1],p[2],D.north)
  end
  q.customer_grid=put("substation",52,-12,D.north)
  for flank,y in pairs({north=-34.5,south=32.5}) do
    f.nests[flank]=put("biter-spawner",-40.5,y,D.north,{force="enemy"})
  end
  ctx.tag(-40.5,-19.5,"North bridge picket","flamethrower-turret")
  ctx.tag(-40.5,23.5,"South bridge picket","gun-turret")
  ctx.tag(-35.5,12.5,"Magazine fork","firearm-magazine")
  ctx.tag(-44.5,17.5,"Picket maintenance supply","repair-pack")
end

function M.raid(q,flank,brood)
  local nest=q.defense.nests[flank]
  local s=nest.surface
  local origin=nest.position
  local approach=flank=="north" and -29 or 30
  local target=flank=="north" and -15 or 20
  local staging={x=origin.x,y=approach}
  local group=s.create_unit_group{position=staging,force="enemy"}
  local units={}
  for i,count in ipairs(brood) do
    for _=1,count do
      local pos=assert(s.find_non_colliding_position(raid_units[i],staging,4,.5))
      local unit=assert(s.create_entity{name=raid_units[i],position=pos,force="enemy"})
      group.add_member(unit)
      units[#units+1]=unit
    end
  end
  group.set_command{type=defines.command.attack_area,destination={-40,target},radius=14,distraction=defines.distraction.by_enemy}
  group.start_moving()
  return units
end

return M
