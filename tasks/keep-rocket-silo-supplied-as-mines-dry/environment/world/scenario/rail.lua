local rail = {}
local D = defines.direction
local lanes = {
  {item='coal', count=4300, y=7, shipment=140},
  {item='iron-ore', count=4600, y=-5, shipment=165},
  {item='copper-ore', count=4800, y=1, shipment=320},
}
local turnout = {
  {'curved-rail-a', -24, 1, 6, 12},
  {'half-diagonal-rail', -19, 3, 6, 4},
  {'half-diagonal-rail', -15, 5, 6, 4},
  {'curved-rail-a', -10, 7, 14, 4},
}

local function mirror(d)
  return d % 4 == 0 and d+2 or d-2
end

function rail.setup(ctx)
  local put = ctx.put
  local state = {ports = {}, trains = {}}
  local tracks = {}
  local function line(from, to, y)
    for x = from, to, 2 do
      if not (y == 1 and x >= -53 and x <= -43) then
        tracks[x..':'..y] = put('straight-rail', x, y, D.east)
      end
    end
  end
  line(-121,19,1)
  for _, y in ipairs({-5,7}) do line(-121,-87,y); line(-9,19,y) end
  for _, p in ipairs(turnout) do
    put(p[1],p[2],p[3],p[4]); put(p[1],p[2],2-p[3],mirror(p[4]))
    put(p[1],-96-p[2],p[3],p[5]); put(p[1],-96-p[2],2-p[3],mirror(p[5]))
  end
  for _, y in ipairs({-5,1,7}) do
    local ending = tracks[-89 .. ':' .. y].get_rail_end(0)
    for _, key in ipairs({'in_signal_location','out_signal_location'}) do
      local slot = ending[key]
      put(key == 'in_signal_location' and 'rail-signal' or 'rail-chain-signal',slot.position.x,slot.position.y,slot.direction)
    end
  end
  for _, p in ipairs({{-98,-8},{-98,10},{-115,-8},{-132,-8},{-132,10},{-115,10}}) do
    put('substation',p[1],p[2],D.north)
  end
  local water=put('storage-tank',-146.5,7.5,D.north)
  water.fluidbox[1]={name='water',amount=25000}
  for x=-144.5,-132.5 do
    if x < -141.5 or (x > -139.5 and x < -135.5) or x > -133.5 then put('pipe',x,8.5,D.north) end
  end
  for _,x in ipairs({-140.5,-134.5}) do
    local boiler=put('boiler',x,8,D.north)
    boiler.burner.inventory.insert{name='coal',count=12}
    local fuel=put('steel-chest',x,10.5,D.north)
    fuel.insert{name='coal',count=188}
    local burner=put('burner-inserter',x,9.5,D.south)
    burner.burner.inventory.insert{name='coal',count=2}
    put('pipe',x,6.5,D.north)
    put('pipe',x,5.5,D.north)
    put('steam-engine',x,2.5,D.north)
    put('steam-engine',x,-2.5,D.north)
  end
  for j, lane in ipairs(lanes) do
    local item, count, y = lane.item, lane.count, lane.y
    local name = item .. ' dispatch'
    local dest = item .. ' intake'
    local source = put('train-stop',-113,y-3,D.west)
    source.backer_name = name
    local target = put('train-stop',17,y+2,D.east)
    target.backer_name = dest
    local loco = put('locomotive',-96,y,D.east,{dynamic=true})
    local wagon = put('cargo-wagon',-103,y,D.east,{dynamic=true})
    local rear = put('locomotive',-110,y,D.west,{dynamic=true})
    assert(#loco.train.carriages == 3, 'Freight train failed to couple: '..item)
    loco.burner.inventory.insert{name='coal',count=50}
    rear.burner.inventory.insert{name='coal',count=50}
    local stocks, loaders = {}, {}
    local slots = math.floor(lane.shipment / prototypes.item[item].stack_size + 0.5)
    local cargo = wagon.get_inventory(defines.inventory.cargo_wagon)
    cargo.set_bar(slots + 1)
    for i=1,slots do cargo.set_filter(i,item) end
    for i=-2,2 do
      local x=-103+i+0.5
      local stock=put('steel-chest',x,y-2.5,D.north)
      local amount=math.floor(count/5)+(i==2 and count%5 or 0)
      assert(stock.insert{name=item,count=amount}==amount)
      stocks[#stocks+1]=stock
      loaders[#loaders+1]=put('bulk-inserter',x,y-1.5,D.north)
    end
    loco.train.schedule = {current=1,records={
      {station=dest,wait_conditions={{type='empty',compare_type='and'}}},
      {station=name,wait_conditions={{type='time',compare_type='and',ticks=100000000}}},
    }}
    loco.train.manual_mode=true
    local side = item == 'coal' and 1 or -1
    local port = {chests={},arms={},y=y+side*2.5}
    for i=-2,2 do
      local x=7+i+0.5
      local arm=put(item=='coal' and 'burner-inserter' or 'fast-inserter',x,y+side*1.5,side==1 and D.north or D.south)
      if item=='coal' then arm.burner.inventory.insert{name='coal',count=2} end
      port.arms[#port.arms+1]=arm
      port.chests[#port.chests+1]=put('steel-chest',x,port.y,D.north)
    end
    state.ports[item]=port
    state.trains[j]={item=item,shipment=slots*prototypes.item[item].stack_size,locomotive=loco,wagon=wagon,source=source,
      destination=target,stocks=stocks,loaders=loaders,pending=0}
    if ctx.label then ctx.label(-113,y-3.5,name); ctx.label(15,port.y,dest) end
  end
  return state
end

local function start(rec)
  if rec.active or rec.pending==0 then return end
  local loaded=rec.wagon.get_inventory(defines.inventory.cargo_wagon).get_item_count(rec.item)
  if loaded < rec.shipment then
    for _, stock in ipairs(rec.stocks) do
      if stock.get_item_count(rec.item)>0 then return end
    end
    for _, loader in ipairs(rec.loaders) do
      if loader.held_stack.valid_for_read then return end
    end
  end
  rec.pending=rec.pending-1
  if loaded==0 then return end
  rec.active=true
  local train=rec.locomotive.train
  train.schedule={current=1,records={
    {station=rec.destination.backer_name,wait_conditions={{type='empty',compare_type='and'}}},
    {station=rec.source.backer_name,wait_conditions={{type='time',compare_type='and',ticks=100000000}}},
  }}
  train.manual_mode=false
end

function rail.release(state,index)
  for j, rec in ipairs(state.trains) do
    if not index or index==j then
      rec.pending=rec.pending+1
      start(rec)
    end
  end
end

function rail.next_shift(state)
  for _, rec in ipairs(state.trains) do rec.pending=0 end
end

function rail.tick(state)
  for _,rec in ipairs(state.trains) do
    if rec.active and rec.locomotive.valid and rec.wagon.valid then
      local train=rec.locomotive.train
      if train.station==rec.source then
        rec.active=false
        train.manual_mode=true
      end
    end
    if not rec.active then start(rec) end
  end
end
return rail
