local shift={}
local SECOND=60

local function profile(segments,loop) return {segments=segments,loop=loop} end
local function seg(seconds,state)
  state=state or {}
  state.ticks=seconds*SECOND
  return state
end

local function extend(state,extra)
  local merged={}
  for key,value in pairs(state or {}) do merged[key]=value end
  for key,value in pairs(extra or {}) do merged[key]=value end
  return merged
end

local function heldout(stress,world,after)
  local segments={seg(180,extend(world))}
  for _,item in ipairs(stress) do segments[#segments+1]=seg(item[1],extend(world,item[2])) end
  segments[#segments+1]=seg(120,extend(after or world))
  return profile(segments)
end

local profiles={
  live=profile({
    seg(90),seg(30,{north=false,south=false}),
    seg(90,{hand=6}),seg(40,{hand=6,north=false}),
    seg(90,{hand=10}),seg(40,{hand=10,south=false}),
    seg(90,{hand=12}),seg(20,{hand=12,loader=false}),
    seg(120,{beacons=true}),seg(60),
  },true),
  heldout_1=heldout({{90,{north=false,south=false}}},{hand=8}),
  heldout_2=heldout({{90,{north=false}}},{hand=6}),
  heldout_3=heldout({{90,{south=false}}},{hand=10}),
  heldout_4=heldout({{30,{north=false,south=false}},{20},{30,{north=false,south=false}},{20},{30,{north=false,south=false}}},{hand=12}),
  heldout_5=heldout({{60,{loader=false}}},{hand=6}),
  heldout_6=heldout({{90,{north=false,south=false,beacons=true}}},{hand=8},{hand=8,beacons=true}),
  heldout_7=heldout({{90,{north=false,south=false}}},{hand=12,beacons=true}),
  heldout_8=heldout({{90,{north=false}}},{hand=6,beacons=true}),
}

function shift.heldout()
  local names={}
  for name in pairs(profiles) do
    if name:find('^heldout_') then names[#names+1]=name end
  end
  table.sort(names)
  return names
end

local function reset(f)
  local s=game.surfaces[1]
  for _,e in pairs(s.find_entities()) do
    if e.type=='item-entity' then
      e.destroy()
    elseif e.type=='transport-belt' or e.type=='loader' then
      for i=1,e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
    elseif e.type=='inserter' then
      e.held_stack.clear()
    end
  end
  for _,e in ipairs(f.furnaces) do
    e.clear_items_inside()
    e.crafting_progress=0
    e.bonus_progress=0
  end
  for _,e in ipairs(f.sources) do
    e.clear_items_inside()
    e.insert{name='iron-ore',count=2400}
  end
  f.sink.get_inventory(defines.inventory.chest).clear()
end

local function broadcast(f,spec)
  local speed=math.huge
  for _,furnace in ipairs(f.furnaces) do speed=math.min(speed,furnace.crafting_speed) end
  local section=f.board.get_control_behavior().get_section(1)
  section.set_slot(1,{value={type='virtual',name='signal-H',quality='normal'},min=spec.hand or 8})
  section.set_slot(2,{value={type='virtual',name='signal-S',quality='normal'},min=math.floor(speed*10+.5)})
end

local function apply(f,state,spec)
  for i,e in ipairs(f.inputs) do e.active=spec[i<=13 and 'north' or 'south']~=false end
  f.loader.active=spec.loader~=false
  for _,b in ipairs(f.beacons) do b.active=spec.beacons==true end
  game.forces.player.bulk_inserter_capacity_bonus=(spec.hand or 8)-1
  state.broadcasts=2
  broadcast(f,spec)
end

function shift.start(f,name)
  local roster=assert(profiles[name],'unknown roster '..tostring(name))
  if name~='live' then reset(f) end
  storage.shift={name=name,profile=roster,index=1,elapsed=0}
  apply(f,storage.shift,roster.segments[1])
end

function shift.tick(f,state,event_id)
  local roster=state.profile
  local spec=roster.segments[state.index]
  if state.broadcasts>0 then
    state.broadcasts=state.broadcasts-1
    broadcast(f,spec)
  end
  local segment_end=state.elapsed+1==spec.ticks
  local last=state.index==#roster.segments
  script.raise_event(event_id,{
    elapsed=state.elapsed,ticks=spec.ticks,hand=spec.hand or 8,
    north=spec.north~=false,south=spec.south~=false,loader=spec.loader~=false,beacons=spec.beacons==true,
    shift_end=segment_end and last and not roster.loop
  })
  if storage.shift~=state then return end
  state.elapsed=state.elapsed+1
  if not segment_end then return end
  if last and not roster.loop then
    storage.shift=nil
    return
  end
  state.index=last and 1 or state.index+1
  state.elapsed=0
  apply(f,state,roster.segments[state.index])
end

return shift
