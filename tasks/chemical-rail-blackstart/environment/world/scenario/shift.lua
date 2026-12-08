local M={}
local live={
  {name="Routine freight",duration=9000,bank=1},
  {name="Copper loading stepped up; well 2 is out",duration=12600,bank=2,well=2},
  {name="Reduced coal; movement south of the bridge",duration=10800,bank=3,raid="south",attack_size=6,
    blackstart=true},
  {name="Freight restored",duration=10800,bank=4},
}
local docks={
  [1]={coal=3,["iron-plate"]=2,["copper-plate"]=1},
  [2]={coal=3,["iron-plate"]=1,["copper-plate"]=2},
  [3]={coal=1,["iron-plate"]=2,["copper-plate"]=1},
  [4]={coal=3,["iron-plate"]=2,["copper-plate"]=1},
}
local nests={north={19.5,-34.5},south={20.5,12.5}}
local dispatch_delay=600

function M.build(s)
  local f={}
  for name,pos in pairs(nests) do
    local e=assert(s.create_entity{name="biter-spawner",position=pos,force="enemy"})
    e.active=false
    e.destructible=false
    e.minable=false
    f[name]=e
  end
  return f
end

function M.apply_phase(f,p)
  p=p or live[1]
  for i,e in ipairs(f.plant.wells) do if e.valid then e.active=i~=p.well end end
  for item,feeders in pairs(f.rail.feeders) do
    for i,e in ipairs(feeders) do if e.valid then e.active=i<=docks[p.bank][item] end end
  end
  if f.plant.startup_intake and f.plant.startup_intake.valid then f.plant.startup_intake.active=true end
  for _,e in ipairs(f.plant.boiler_intakes) do if e.valid then e.active=not p.blackstart end end
end

function M.start(schedule,repeat_shift)
  local start=game.tick+30-game.tick%30
  storage.shift={schedule=schedule or live,repeat_shift=repeat_shift,phase=1,phase_start=start}
  return start
end

local function raid(s,side,scale)
  local pos=nests[side]
  local group=assert(s.create_unit_group{position=pos,force="enemy"})
  for i=1,scale do
    local name=i%3==0 and "medium-biter" or "small-biter"
    local at=s.find_non_colliding_position(name,pos,8,.5)
    if at then group.add_member(assert(s.create_entity{name=name,position=at,force="enemy"})) end
  end
  group.set_command{type=defines.command.attack_area,destination={24,-10},radius=12,
    distraction=defines.distraction.by_enemy}
end

function M.tick(f,tick)
  local r=storage.shift
  if not r or tick<r.phase_start then return end
  local p=r.schedule[r.phase]
  if not p then return end
  if (not p.blackstart or r.restart_tick) and tick-r.phase_start>=p.duration then
    r.phase=r.phase+1
    if r.phase>#r.schedule then
      if not r.repeat_shift then return end
      r.phase=1
    end
    r.phase_start=tick
    r.fuel_cut_tick=nil
    r.dark_tick=nil
    r.restart_tick=nil
    r.online_tick=nil
    p=r.schedule[r.phase]
  end
  if p.blackstart and not r.restart_tick then
    if not r.fuel_cut_tick then
      r.fuel_cut_tick=tick
      for _,e in ipairs(f.plant.boiler_intakes) do e.active=false end
      f.plant.startup_intake.active=false
      game.print("Boiler intake trip: the works is running on the fuel and steam still inside the plant.")
    end
    for _,e in ipairs(f.plant.customers) do
      if e.energy>0 then return end
    end
    r.dark_tick=tick
    r.restart_tick=tick+dispatch_delay
    r.phase_start=r.restart_tick
    game.print("The works grid is dark. The auxiliary boiler fuel intake will reopen first.")
    return
  end
  local elapsed=tick-r.phase_start
  if elapsed==0 then
    M.apply_phase(f,p)
    if r.repeat_shift then game.print(p.name) end
  end
  if p.blackstart and not r.online_tick then
    for _,e in ipairs(f.plant.customers) do
      if e.energy>0 then
        r.online_tick=tick
        for _,arm in ipairs(f.plant.boiler_intakes) do arm.active=true end
        game.print("The works grid is back. The regular boiler fuel intakes have reopened.")
        break
      end
    end
  end
  if p.raid and elapsed==900 then
    raid(f.surface,p.raid,p.attack_size)
  end
end

return M
