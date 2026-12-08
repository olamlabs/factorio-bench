local shift={}
local SECOND=60

local function seg(from,to,shock) return {from=from*SECOND,to=to*SECOND,shock=shock} end

local live={
  ticks=1800*SECOND,
  segments={
    seg(60,360,{copper='north',radars=2}),
    seg(420,720,{iron='south'}),
    seg(780,1260,{sink='upper'}),
    seg(900,1100,{radars=5}),
    seg(1320,1720,{sink='lower'}),
    seg(1400,1700,{copper='south',iron='north'}),
  },
}

local function condition(elapsed)
  local shock={radars=0}
  for _,s in ipairs(live.segments) do
    if elapsed>=s.from and elapsed<s.to then
      for key,value in pairs(s.shock) do shock[key]=value end
    end
  end
  return shock
end

local function open(combinator,running)
  combinator.get_or_create_control_behavior().enabled=running
end

function shift.tick(f)
  local elapsed=game.tick%live.ticks
  if elapsed%SECOND>0 then return end
  local shock=condition(elapsed)
  for _,half in ipairs{'north','south'} do
    open(f.banks.copper[half],shock.copper~=half)
    open(f.banks.iron[half],shock.iron~=half)
  end
  for _,half in ipairs{'upper','lower'} do open(f.drains[half],shock.sink~=half) end
  for i,radar in ipairs(f.radars) do radar.active=i<=shock.radars end
end

return shift
