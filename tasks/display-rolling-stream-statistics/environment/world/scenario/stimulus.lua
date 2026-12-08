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

local function write_input(input)
  local behavior=storage.input.get_or_create_control_behavior()
  behavior.enabled=true
  while behavior.sections_count>0 do behavior.remove_section(1) end
  local filters={}
  for _,name in ipairs({'X','R','V','S'}) do
    filters[#filters+1]={value={type='virtual',name='signal-'..name,quality='normal'},min=input[name]}
  end
  behavior.add_section().filters=filters
end

local function live_actions(random)
  local actions={}
  local now=0
  local function write(state)
    actions[#actions+1]={tick=now,write=state}
    now=now+1
  end
  local function burst(length)
    for _=1,length do write({X=value(random),V=random(3)==0 and random(5) or nil,S=1,R=0}) end
    write({S=0})
    now=now+random(10)
  end
  local roll=random(10)
  if roll==0 then
    write({X=value(random),R=1+random(3),S=random(2)==0 and 1 or 0})
    now=now+random(6)
    write({R=0,S=0})
  elseif roll<3 then
    write({V=random(5),S=0})
  else
    for _=1,1+random(3) do burst(1+random(20)) end
  end
  return actions,math.max(now,1)
end

local M={}

function M.start_live()
  storage.live={seed=20261125,input={X=0,R=0,V=0,S=0},queue={},start=game.tick+1}
end

function M.tick()
  local live=storage.live
  if not live then return end
  local now=game.tick
  if now==live.start then
    local random=rng(live.seed)
    live.seed=live.seed*48271%2147483647
    local actions,length=live_actions(random)
    for _,action in ipairs(actions) do live.queue[#live.queue+1]={tick=now+action.tick,write=action.write} end
    live.start=now+length
  end
  local kept={}
  local applied=false
  for _,action in ipairs(live.queue) do
    if action.tick==now then
      for name,value in pairs(action.write) do live.input[name]=value end
      applied=true
    else
      kept[#kept+1]=action
    end
  end
  live.queue=kept
  if applied then write_input(live.input) end
end

return M
