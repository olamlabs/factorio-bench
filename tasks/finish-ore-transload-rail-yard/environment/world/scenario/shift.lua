local world=require('world')
local shift={}
local STORAGE_FUEL=32
local profiles={
  {name='balanced',ticks=2400,arrivals={{1,0,1000,1000},{2,0,1000,1000}}},
  {name='iron_surge',ticks=2700,arrivals={{1,0,1450,550},{2,180,1450,550}},pause='copper-ore',reopen=1000},
  {name='copper_surge',ticks=2700,arrivals={{2,0,550,1450},{1,180,550,1450}},pause='iron-ore',reopen=900,load=16,load_until=1080,after_load=1},
  {name='recovery',ticks=2400,arrivals={{2,0,1000,1000},{1,120,1000,1000}},blocked=4,reopen=720},
}
local rehearsals={
  {name='balanced',ticks=2500,arrivals={{1,0,950,1050},{2,0,1050,950}}},
  {name='iron_surge',ticks=2600,arrivals={{2,0,1350,650},{1,120,1400,600}},pause='copper-ore',reopen=780},
  {name='copper_surge',ticks=2700,arrivals={{1,0,650,1350},{2,240,600,1400}},pause='iron-ore',reopen=640,load=16,load_until=960,after_load=2},
  {name='recovery',ticks=2800,arrivals={{1,0,950,1050},{2,240,1050,950}},blocked=6,reopen=840},
}

local function clear_transport(e)
  if e.type=='transport-belt' or e.type=='underground-belt' or e.type=='splitter' then
    for i=1,e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
  elseif e.type=='inserter' then
    e.held_stack.clear()
  end
end

local function set_load(f,count)
  for i,radar in ipairs(f.radars) do radar.active=i<=count end
end

local function begin(f,state,index)
  local schedule=state.rehearsal and rehearsals or profiles
  state.index=index
  state.start=game.tick+(not state.rehearsal and index==1 and 120 or 0)
  set_load(f,schedule[index].load or 0)
end

local function resupply(f)
  for _,c in ipairs(f.fuel) do
    local missing=STORAGE_FUEL-c.get_item_count('coal')
    if missing>0 then c.insert{name='coal',count=missing} end
  end
  for _,t in ipairs(f.tanks) do t.insert_fluid{name='water',amount=25000} end
end

function shift.rehearse(f)
  storage.shift={rehearsal=true}
  begin(f,storage.shift,1)
end

function shift.start(f)
  for _,e in pairs(game.surfaces[1].find_entities()) do
    if e.type=='item-entity' then
      e.destroy()
    else
      e.cancel_deconstruction(e.force)
      clear_transport(e)
      if e.type=='pipe' then e.fluidbox[1]=nil end
    end
  end
  for _,w in ipairs(f.wagons) do w.get_inventory(defines.inventory.cargo_wagon).clear() end
  for _,chest in ipairs(f.buffers) do chest.get_inventory(defines.inventory.chest).clear() end
  for _,b in ipairs(f.boilers) do
    b.burner.inventory.clear()
    b.burner.remaining_burning_fuel=0
    for i=1,#b.fluidbox do b.fluidbox[i]=nil end
  end
  for _,e in ipairs(f.engines) do e.fluidbox[1]=nil end
  for _,t in ipairs(f.tanks) do t.fluidbox[1]={name='water',amount=25000} end
  for _,c in ipairs(f.fuel) do
    c.get_inventory(defines.inventory.chest).clear()
    c.insert{name='coal',count=STORAGE_FUEL}
  end
  for _,b in ipairs(f.burners) do
    b.burner.inventory.clear()
    b.burner.remaining_burning_fuel=0
    b.burner.inventory.insert{name='coal',count=2}
  end
  for _,a in ipairs(f.accumulators) do a.energy=5000000 end
  storage.shift={}
  begin(f,storage.shift,1)
end

function shift.tick(f,state,event_id)
  local schedule=state.rehearsal and rehearsals or profiles
  local profile=schedule[state.index]
  local elapsed=game.tick-state.start-1
  if elapsed<0 then return end
  if elapsed==profile.load_until then set_load(f,profile.after_load) end
  local arrivals,departures,closed={},{},{}
  for _,arrival in ipairs(profile.arrivals) do
    local i,at,iron,copper=arrival[1],arrival[2],arrival[3],arrival[4]
    if elapsed==at then
      world.arrive(f,i,iron,copper)
      arrivals[#arrivals+1]=i
    elseif elapsed==at+900 then
      departures[#departures+1]=i
    end
  end
  for i,out in ipairs(f.outputs) do
    closed[i]=elapsed<(profile.reopen or 0) and (profile.pause==out.ore or profile.blocked==i)
  end
  local wave_end=elapsed+1==profile.ticks
  if not state.rehearsal then
    script.raise_event(event_id,{
      wave=profile.name,elapsed=elapsed,arrivals=arrivals,departures=departures,
      closed=closed,wave_end=wave_end,shift_end=wave_end and state.index==#schedule
    })
  end
  for _,i in ipairs(departures) do
    f.wagons[i].get_inventory(defines.inventory.cargo_wagon).clear()
  end
  for i,out in ipairs(f.outputs) do
    if not closed[i] then
      for lane=1,2 do out.entity.get_transport_line(lane).clear() end
    end
  end
  if wave_end then
    if state.index==#schedule then
      if state.rehearsal then
        resupply(f)
        begin(f,state,1)
      else
        storage.shift=nil
        game.tick_paused=true
      end
    else
      begin(f,state,state.index+1)
    end
  end
end

return shift
