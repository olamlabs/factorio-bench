local M={kit={}}
local N,E,S,W=0,4,8,12
M.customer_recipes={iron="iron-gear-wheel",copper="copper-cable",steel="barrel"}
local specs={}
local function add(name,x,y,d,extra,gap)
  specs[#specs+1]={name=name,x=x,y=y,d=d,extra=extra or {},gap=gap==true}
  if gap then M.kit[name]=(M.kit[name] or 0)+1 end
end
local ore_wire_x={[-18.5]=true,[-10.5]=true,[-2.5]=true,[4.5]=true}
local function belt(x,y,d,gap)
  local operable=(y==9.5 and ore_wire_x[x]) or (x==4.5 and y==10.5)
  add("transport-belt",x,y,d,{operable=operable},gap)
end
local function row(a,b,y,d,gaps)
  for x=a,b do belt(x+.5,y+.5,d,gaps and gaps[x]) end
end
local function col(x,a,b,d,gaps)
  for y=a,b do belt(x+.5,y+.5,d,gaps and gaps[y]) end
end
local function ug(x,y,d,kind) add("underground-belt",x,y,d,{type=kind},true) end
local function insert(x,y,d,gap) add("inserter",x,y,(d+8)%16,nil,gap) end
local function chest(x,y,key,stock,limit)
  add("steel-chest",x,y,N,{key=key,stock=stock,limit=limit})
end
local function split(x,y,d) add("splitter",x,y,d,nil,true) end

chest(-46.5,7.5,"iron_ore_1",{name="iron-ore",count=2400})
chest(-42.5,7.5,"iron_ore_2",{name="iron-ore",count=2400})
chest(-30.5,7.5,"iron_ore_3",{name="iron-ore",count=2400})
chest(-38.5,7.5,"copper_ore_1",{name="copper-ore",count=2400})
chest(-26.5,7.5,"copper_ore_2",{name="copper-ore",count=2400})
chest(-30.5,13.5,"coal",{name="coal",count=2400})
for _,x in ipairs({-46.5,-42.5,-38.5,-30.5,-26.5}) do
  add(x==-30.5 and "fast-inserter" or "inserter",x,8.5,N,{operable=true})
end
insert(-30.5,12.5,N,true)
row(-47,2,9,E,{[-18]=true,[-17]=true,[-16]=true})
belt(-30.5,11.5,E,true)
row(-30,24,11,E,{[-12]=true,[-11]=true,[-10]=true})
split(3.5,10,E)
row(4,36,9,E,{[5]=true,[6]=true})
row(4,43,10,E,{[6]=true,[7]=true})
belt(44.5,10.5,S); col(44,11,15,S)
ug(44.5,16.5,S,"input"); ug(44.5,20.5,S,"output")
belt(44.5,21.5,W); row(30,43,21,W,{[35]=true,[36]=true})

for _,x in ipairs({12.5,18.5,24.5,30.5,36.5}) do
  add("electric-furnace",x,6.5,N,nil,x==24.5 or x==30.5)
  insert(x,8.5,N,x==24.5 or x==30.5)
  insert(x,4.5,N,x==24.5 or x==30.5)
end
row(12,47,3,E,{[42]=true,[43]=true,[44]=true})
belt(48.5,3.5,S); col(48,4,17,S)
belt(48.5,18.5,W); row(31,47,18,W,{[46]=true,[45]=true})
split(30.5,19,W,nil,nil)
row(17,29,18,W)
row(29,29,19,W); belt(28.5,19.5,S); col(28,20,24,S)
belt(28.5,25.5,W); belt(27.5,25.5,W); belt(26.5,25.5,N)
belt(26.5,24.5,W); row(13,25,24,W,{[25]=true,[24]=true,[23]=true})

belt(25.5,11.5,S); col(25,12,15,S)
ug(25.5,16.5,S,"input"); ug(25.5,21.5,S,"output")
col(25,22,23,S)
for _,x in ipairs({14,19,24}) do
  add("steel-furnace",x,27,N,nil,x==19)
  insert(x-.5,25.5,S,x==19); insert(x-.5,28.5,S,x==19)
end
row(10,23,29,W,{[12]=true,[11]=true})
insert(10.5,30.5,S,true); chest(10.5,31.5,"steel",nil,2)

for _,x in ipairs({30.5,34.5,38.5}) do
  add("electric-furnace",x,24.5,N,nil,x==34.5)
  insert(x,22.5,S,x==34.5); insert(x,26.5,S,x==34.5)
end
row(30,38,27,W,{[34]=true,[35]=true})
add("fast-inserter",30.5,28.5,N,nil,true); chest(30.5,29.5,"copper",nil,2)

split(16.5,18,W,nil,nil)
row(8,15,17,W,{[10]=true,[9]=true})
row(11,15,18,W,{[13]=true,[12]=true})
insert(11.5,19.5,S,true); chest(11.5,20.5,"iron",nil,2)
add("assembling-machine-2",8.5,14.5,N,nil,true)
insert(8.5,16.5,N,true); insert(6.5,14.5,W,true)
row(-22,5,14,W,{[-8]=true,[-7]=true,[-6]=true})
chest(5.5,18.5,"repair",{name="repair-pack",count=160})
insert(5.5,17.5,N,true)
row(-22,5,16,W,{[-5]=true,[-4]=true,[-3]=true})

for _,p in ipairs({{-43,5},{-28,5},{-16,13},{0,13},{8,2},{24,2},{40,2},{52,16},{40,16},{24,16},{6,24},{12,24},{20,22},{36,32},{52,32}}) do
  add("substation",p[1],p[2],N)
end

local function configure(e,v)
  if v.stock then e.insert(v.stock) end
  if v.limit then e.get_inventory(defines.inventory.chest).set_bar(v.limit+1) end
end

function M.build(ctx,q)
  local m={imports={iron_ore={},copper_ore={},coal={}},dispatch={}}
  q.metals=m
  for _,v in ipairs(specs) do
    if not v.gap then
      local e=ctx.put(v.name,v.x,v.y,v.d,{operable=v.extra.operable})
      configure(e,v.extra)
      local key=v.extra.key
      if key and key:match("^iron_ore") then table.insert(m.imports.iron_ore,e)
      elseif key and key:match("^copper_ore") then table.insert(m.imports.copper_ore,e)
      elseif key=="coal" then table.insert(m.imports.coal,e)
      elseif key=="iron" or key=="copper" or key=="steel" then m.dispatch[key]=e
      elseif key=="repair" then m.repair=e end
    end
  end
  for key,chest in pairs(m.dispatch) do
    local x,y=chest.position.x,chest.position.y
    local dx,dy,d=-1,0,E
    if key=="copper" then dx,dy,d=0,1,N end
    local function downstream(name,distance,direction)
      return ctx.put(name,x+dx*distance,y+dy*distance,direction)
    end
    downstream("fast-inserter",1,d)
    local consumer=downstream("assembling-machine-2",3,N)
    consumer.set_recipe(M.customer_recipes[key])
    local input=consumer.get_recipe().ingredients[1]
    downstream("fast-inserter",5,d)
    downstream("steel-chest",6,N)
    if key=="steel" then
      downstream("inserter",7,d)
      downstream("steel-chest",8,N)
      downstream("inserter",9,d)
      downstream("steel-chest",10,N)
    end
    m.dispatch[key]={chest=chest,consumer=consumer,plate=input.name,batch=input.amount}
  end
  if ctx.tag then
    ctx.tag(-30.5,6.5,"Finite iron ore","iron-ore")
    ctx.tag(-26.5,6.5,"Finite copper ore","copper-ore")
    ctx.tag(-30.5,15.5,"Finite coal","coal")
    ctx.tag(11.5,21.5,"Iron customer","iron-plate")
    ctx.tag(30.5,30.5,"Copper customer","copper-plate")
    ctx.tag(10.5,32.5,"Steel customer","steel-plate")
  end
end
return M
