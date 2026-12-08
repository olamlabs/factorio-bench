local RESET_TICKS=60
local FIRST_ORDER=90
local SETTLE=600
local I,B,A="inserter","transport-belt","assembling-machine-1"
local CABLE,IRON="copper-cable","iron-plate"

local function orders(list)
  local result={}
  for i,v in ipairs(list) do result[i]={id=v[3],item=v[1],count=v[2]} end
  return result
end

local function event(at,item,on) return {at=at,item=item,on=on} end

local demo={segments={{
  preference={3,1,2},
  orders=orders{{I,3,2},{B,6,5},{A,2,9},{I,2,14},{B,4,16}},
  events={event(1200,CABLE,false),event(2400,CABLE,true)}
}}}

local shift={}

local function signals(entity,values)
  local b=entity.get_or_create_control_behavior()
  while b.sections_count>0 do b.remove_section(1) end
  local section=b.add_section()
  for i,v in ipairs(values) do section.set_slot(i,{value={type=v[1],name=v[2],quality="normal"},min=v[3]}) end
end

local function publish(q)
  local r=q.run
  for i,entity in ipairs(q.boards) do
    local o=r.slots[i]
    signals(entity,o and {{"virtual","signal-I",o.id},{"item",o.item,o.count}} or {})
  end
  signals(q.receipt,{{"virtual","signal-I",r.receipt}})
  signals(q.reset,{{"virtual","signal-Z",q.resetting and 1 or 0}})
  local values={}
  for i,item in ipairs(q.raws) do values[i]={"item",item,q.available[item] and 200 or 0} end
  signals(q.raw,values)
end

local function supply(q,item,on)
  q.available[item]=on
  for _,source in ipairs(q.sources) do
    if source.item==item then
      source.entity.set_infinity_container_filter(1,{name=item,count=on and 200 or 0,mode=on and "at-least" or "at-most"})
    end
  end
end

local function clear(q)
  for _,a in ipairs(q.machines) do a.set_recipe(nil) a.crafting_progress=0 a.products_finished=0 end
  for _,e in ipairs(q.inventory_entities) do
    for _,item in ipairs(q.products) do e.remove_item{name=item,count=1000000} end
    for _,item in ipairs(q.intermediates) do e.remove_item{name=item,count=1000000} end
    for _,item in ipairs(q.raws) do e.remove_item{name=item,count=1000000} end
  end
  for _,e in ipairs(q.inserters) do if e.held_stack.valid_for_read then e.held_stack.clear() end end
  local items={}
  for _,names in ipairs({q.products,q.intermediates,q.raws}) do for _,name in ipairs(names) do items[name]=true end end
  for _,p in pairs(game.players) do
    for name in pairs(items) do p.remove_item{name=name,count=1000000} end
    if p.cursor_stack.valid_for_read and items[p.cursor_stack.name] then p.cursor_stack.clear() end
  end
  for _,e in pairs(q.surface.find_entities_filtered{type="item-entity"}) do if e.stack.valid_for_read and items[e.stack.name] then e.destroy() end end
end

local function begin(q,segment)
  q.available={}
  for _,item in ipairs(q.raws) do supply(q,item,true) end
  for _,item in ipairs(segment.initial_unavailable or {}) do supply(q,item,false) end
  q.run={orders=segment.orders,events=segment.events or {},preference=segment.preference,abort=segment.abort,
    slots={},receipt=0,done=0,arrived=0,elapsed=0}
  q.resetting=true
  for _,entities in ipairs({q.machines,q.inserters}) do for _,e in ipairs(entities) do e.active=false end end
  clear(q)
  publish(q)
end

function shift.start(q,def)
  q.case={def=def,index=1}
  begin(q,def.segments[1])
end

function shift.start_demo(q)
  shift.start(q,demo)
  q.case.loop=true
end

function shift.stop(q)
  q.case=nil
  game.tick_paused=true
end

function shift.tick(q,event_id)
  local c=q.case
  if not c then return end
  local def=c.def
  local r=q.run
  r.elapsed=r.elapsed+1
  local last=c.index==#def.segments
  local aborted=r.abort and r.elapsed==r.abort
  local finished=r.finish and r.elapsed==r.finish
  local ending=aborted or finished
  local head=r.done<r.arrived and r.orders[r.done+1] or nil
  script.raise_event(event_id,{segment=c.index,elapsed=r.elapsed,resetting=q.resetting,
    release=r.elapsed==RESET_TICKS+1,head=head,accepted=r.accepted,segment_end=ending,
    case_end=ending and last})
  r.accepted=nil
  if ending then
    if not last then
      c.index=c.index+1
      begin(q,def.segments[c.index])
    elseif c.loop then
      begin(q,def.segments[1])
    else
      shift.stop(q)
    end
    return
  end
  if r.elapsed<=RESET_TICKS+1 then
    clear(q)
    if r.elapsed==RESET_TICKS+1 then
      q.resetting=false
      for _,entities in ipairs({q.machines,q.inserters}) do for _,e in ipairs(entities) do e.active=true end end
      publish(q)
    end
    return
  end
  local changed=false
  for _,e in ipairs(r.events) do
    if e.at==r.elapsed then supply(q,e.item,e.on) changed=true end
  end
  local current=r.done<r.arrived and r.orders[r.done+1] or nil
  if current and q.dispatch.get_item_count(current.item)>=current.count then
    q.dispatch.remove_item{name=current.item,count=current.count}
    r.receipt=current.id
    r.done=r.done+1
    r.accepted={id=current.id,item=current.item,count=current.count,tick=r.elapsed}
    for i,o in pairs(r.slots) do if o.id==current.id then r.slots[i]=nil end end
    if r.done==#r.orders then r.finish=r.elapsed+SETTLE end
    changed=true
  end
  if r.elapsed>FIRST_ORDER and r.arrived<#r.orders then
    for _,slot in ipairs(r.preference) do
      if not r.slots[slot] then r.arrived=r.arrived+1 r.slots[slot]=r.orders[r.arrived] changed=true break end
    end
  end
  if changed then publish(q) end
end

return shift
