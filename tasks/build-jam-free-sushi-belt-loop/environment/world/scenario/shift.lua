local shift={}
local COUNT=12
local DEMO={
  {label="all live",ticks=3600},
  {label="supply outage",ticks=5400,missing={2,5,9}},
  {label="consumer stop",ticks=5400,stopped={1,4,7,10}},
  {label="throttled demand",ticks=5400,duties={[3]=120,[6]=120,[8]=120,[11]=120}},
  {label="skewed feeds",ticks=5400,periods={[1]=16,[4]=16,[7]=16,[12]=16}},
  {label="mixed outage",ticks=7200,missing={3,8},stopped={5,6,11},duties={[1]=120,[9]=120},periods={[2]=16,[10]=16}},
  {label="all consumers stopped",ticks=7200,stopped={1,2,3,4,5,6,7,8,9,10,11,12}},
  {label="supply blackout",ticks=7200,stopped={1,2,3,4,5,6,7,8,9,10,11,12},missing={1,2,3,4,5,6,7,8,9,10,11,12}},
  {label="recovery",ticks=5400},
}

local function flags(list)
  local set={}
  for _,i in ipairs(list or {}) do set[i]=true end
  return set
end

function shift.apply(q,stage)
  q.mode={missing=flags(stage.missing),stopped=flags(stage.stopped),periods=stage.periods or {},duties=stage.duties or {}}
end

function shift.start_demo()
  storage.shift={index=1,t=0}
end

function shift.stop_demo()
  storage.shift=nil
end

function shift.tick(q)
  local s=storage.shift
  if not s then return end
  if s.t==0 then shift.apply(q,DEMO[s.index]) end
  s.t=s.t+1
  if s.t<DEMO[s.index].ticks then return end
  s.index=s.index%#DEMO+1
  s.t=0
end

return shift
