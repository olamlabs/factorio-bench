local SETTLE_PACE=16
local RESET_PACE=3
local WINDOW=15

local function rng(seed)
  local state=seed
  return function(n)
    state=state*16807%2147483647
    return state%n
  end
end

local function value(random)
  local pick=random(100)
  if pick<14 then return ({99999,-99999,99998,-99998,0,1,-1,50000,-50000})[random(9)+1] end
  if pick<38 then return random(41)-20 end
  if pick<60 then return random(2001)-1000 end
  return random(199999)-99999
end

local function line()
  return {actions={},anchors={},now=0,mark=0}
end

local function write(o,state,meaningful)
  o.actions[#o.actions+1]={tick=o.now,write=state}
  if meaningful~=false then o.mark=o.now end
  o.now=o.now+1
end

local function idle(o,ticks)
  o.now=o.now+ticks
end

local function finish(o)
  o.anchors[#o.anchors+1]={tick=o.mark,kind='settle'}
  o.length=math.max(o.now,o.mark+SETTLE_PACE+1)
  return o
end

local function burst(o,list)
  for _,s in ipairs(list) do write(o,{X=s[1],V=s[2],S=1,R=0}) end
  write(o,{S=0},false)
end

local function view(o,v)
  write(o,{V=v,S=0})
end

local function reset(o,random,length,options)
  options=options or {}
  local base=o.now
  write(o,{X=options.x or value(random),R=options.r or 1+random(3),S=options.s and 1 or 0,V=options.v})
  for t=1,length-1 do
    local state={S=random(3)==0 and 1 or 0,X=value(random)}
    if random(4)==0 then state.V=random(5) end
    write(o,state,false)
  end
  o.anchors[#o.anchors+1]={tick=base,kind='reset'}
  local sample=options.release and length>=RESET_PACE
  write(o,{R=0,S=sample and 1 or 0,X=options.x2 or value(random),V=options.v2})
  if sample then write(o,{S=0},false) end
  if length<RESET_PACE then idle(o,RESET_PACE-length-1) end
  if options.release and not sample then
    write(o,{S=1,X=options.x2 or value(random)})
    write(o,{S=0},false)
  end
end

local function values(random,count,generator)
  local list={}
  for i=1,count do list[i]={generator and generator(i) or value(random)} end
  return list
end

local function flips(random,list,odds)
  for _,s in ipairs(list) do
    if random(odds)==0 then s[2]=random(5) end
  end
  return list
end

local function slice(list,first,last)
  local part={}
  for i=first,last do part[#part+1]=list[i] end
  return part
end

local suites={}
local names={}

local function suite(name,build)
  suites[name]=build
  names[#names+1]=name
end

local function add(ops,build)
  local o=line()
  build(o)
  ops[#ops+1]=finish(o)
end

local function views(ops,from,to)
  for v=from or 0,to or 4 do add(ops,function(o) view(o,v) end) end
end

local function epoch_start(ops,random,length)
  add(ops,function(o) reset(o,random,length or 4) end)
end

local function split_bursts(random,list,low,high)
  local parts={}
  local i=1
  while i<=#list do
    local n=low+random(high-low+1)
    parts[#parts+1]=slice(list,i,math.min(#list,i+n-1))
    i=i+n
  end
  return parts
end

suite('extremes',function()
  local ops={}
  local random=rng(11)
  local function run(generator,count)
    epoch_start(ops,random,3+random(3))
    for _,part in ipairs(split_bursts(random,values(random,count,generator),2,20)) do
      add(ops,function(o) burst(o,flips(random,part,4)) end)
    end
    views(ops)
  end
  run(function() return 99999 end,60)
  run(function() return -99999 end,60)
  run(function(i) return i%2==0 and 99999 or -99999 end,61)
  run(function(i) return i%15==0 and 99999 or -99999 end,90)
  run(function(i) return i%15==0 and -99999 or 99999 end,90)
  run(function(i) return i<=15 and 99999 or -99999 end,40)
  run(function(i) return i<=15 and -99999 or 99999 end,40)
  run(function(i) return i%2==0 and 1 or -1 end,33)
  return ops
end)

suite('partial-windows',function()
  local ops={}
  local random=rng(21)
  local regimes={
    function() return -(1+random(99999)) end,
    function() return 1+random(99999) end,
    function() return 0 end,
    function() return random(7)-3 end,
    function() return value(random) end,
    function() return 77 end,
  }
  for _,regime in ipairs(regimes) do
    for _=1,2 do
      epoch_start(ops,random,4)
      for _=1,WINDOW+2 do
        add(ops,function(o) burst(o,{{regime()}}) end)
        views(ops,1,4)
      end
    end
  end
  return ops
end)

suite('window-eviction',function()
  local ops={}
  local random=rng(31)
  local function ramp(generator,count)
    epoch_start(ops,random,3)
    for i=1,count do
      add(ops,function(o) burst(o,{{generator(i)}}) end)
      if i%3==0 or i>=WINDOW-1 and i<=WINDOW+3 then views(ops,0,4) end
    end
  end
  ramp(function(i) return 99999-i*2000 end,48)
  ramp(function(i) return -99999+i*2000 end,48)
  ramp(function(i) return i<=15 and 90000+i or -i end,45)
  ramp(function(i) return i<=15 and -90000-i or i end,45)
  ramp(function(i) return i%15==1 and 80000 or random(2001)-1000 end,60)
  ramp(function(i) return i%15==1 and -80000 or random(2001)-1000 end,60)
  return ops
end)

suite('bursts',function()
  local ops={}
  local random=rng(41)
  for _=1,26 do
    epoch_start(ops,random,3+random(3))
    for _=1,3+random(4) do
      add(ops,function(o)
        for _=1,1+random(3) do
          burst(o,flips(random,values(random,2+random(19)),3))
          idle(o,random(7))
        end
      end)
    end
    views(ops)
  end
  return ops
end)

suite('view-flips',function()
  local ops={}
  local random=rng(51)
  epoch_start(ops,random,3)
  for i=1,200 do
    add(ops,function(o)
      local list=values(random,1+random(4))
      for _,s in ipairs(list) do s[2]=random(5) end
      burst(o,list)
      if random(2)==0 then view(o,random(5)) end
    end)
  end
  views(ops)
  return ops
end)

suite('resets',function()
  local ops={}
  local random=rng(61)
  epoch_start(ops,random,3)
  for i=1,120 do
    add(ops,function(o)
      burst(o,values(random,1+random(20)))
      local length=1+random(7)
      reset(o,random,length,{s=random(2)==0,release=random(3)==0,v=random(5),v2=random(5)})
      if random(2)==0 then burst(o,values(random,random(5))) end
    end)
    if i%4==0 then views(ops) end
  end
  for _,length in ipairs({1,2,3,4,5,9}) do
    add(ops,function(o)
      burst(o,values(random,17))
      reset(o,random,length,{s=true,release=true})
    end)
    views(ops)
  end
  return ops
end)

suite('truncation',function()
  local ops={}
  local random=rng(71)
  local function run(list,tailed)
    epoch_start(ops,random,3)
    local parts=split_bursts(random,values(random,#list,function(i) return list[i] end),2,20)
    for _,part in ipairs(parts) do add(ops,function(o) burst(o,part) end) end
    views(ops,0,4)
  end
  local function repeated(v,count,extra)
    local list={}
    for i=1,count do list[i]=v end
    if extra then list[#list+1]=extra end
    return list
  end
  run({-2,-2,-2,-2,-2,-2,-2,-2,-2,-1})
  run({-1,0})
  run({-1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0})
  run({1,0,0}) run({-1,0,0}) run({-1,-1,0}) run({-2,0,0}) run({1,1,0})
  run({-7,0,0}) run({7,0,0}) run({-1,-1,-1,0,0,0,0,0,0,0})
  run(repeated(0,40,-1)) run(repeated(0,9,-1)) run(repeated(3,5,-1)) run(repeated(-3,5,1))
  run(repeated(99999,6,-99999)) run(repeated(-99999,7,99999))
  run({19,0,0,0,0,0,0,0,0,0}) run({-19,0,0,0,0,0,0,0,0,0}) run({5,-5,1}) run({5,-5,-1})
  run({-1,0}) run({0,-1}) run({-1,-2}) run({-2,-3,-4,-5}) run({1,2}) run({1,2,3,4})
  run({-3,-4,0,0}) run({0,-1,0,0}) run({-1,-1,-1,-1}) run({-5,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0})
  for _=1,50 do
    local list={}
    for i=1,2+random(14) do list[i]=random(41)-20 end
    run(list)
  end
  return ops
end)

local function overflow(seed,sign)
  local ops={}
  local random=rng(seed)
  local function run(count,generator)
    epoch_start(ops,random,3)
    local done=0
    while done<count do
      local n=math.min(count-done,20)
      add(ops,function(o)
        local list={}
        for i=1,n do list[i]={generator(done+i)} end
        burst(o,list)
      end)
      done=done+n
      if done%1000==0 then views(ops) else views(ops,0,0) end
    end
    views(ops)
  end
  run(20000,function() return sign*99999 end)
  if sign>0 then
    run(6200,function(i) return i%7==0 and 60000+random(39999) or 99999-random(100) end)
  else
    run(5500,function() return -50001-random(49000) end)
  end
  return ops
end

suite('overflow-positive',function() return overflow(81,1) end)
suite('overflow-negative',function() return overflow(82,-1) end)

for index,seed in ipairs({20261125,771053,91823,5550123}) do
  suite('mixed-'..index,function()
    local ops={}
    local random=rng(seed)
    for _=1,10 do
      epoch_start(ops,random,3+random(4))
      local count=random(5)==0 and 40+random(160) or 1+random(30)
      for _,part in ipairs(split_bursts(random,values(random,count),1,20)) do
        add(ops,function(o)
          burst(o,flips(random,part,4))
          idle(o,random(8))
          if random(12)==0 then reset(o,random,1+random(6),{s=random(2)==0,release=random(3)==0}) end
        end)
        if random(4)==0 then views(ops,random(5),random(5)) end
      end
      views(ops)
    end
    return ops
  end)
end

return {names=names,build=function(name) local build=assert(suites[name],'unknown suite '..tostring(name)) return build() end}
