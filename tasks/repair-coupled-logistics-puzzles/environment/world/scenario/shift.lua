local BOARDS=require("boards")
local OUTPUT_RESET=100
local shift={}
local event_id=script.generate_event_name()

function shift.event() return event_id end

local function area(stage,ring)
  ring=ring or 0
  return {{stage.x-ring,stage.y-ring},{stage.x+stage.width+ring,stage.y+stage.height+ring}}
end

function shift.clear(stage)
  local surface=game.surfaces[storage.br.surface]
  for _,e in ipairs(surface.find_entities_filtered{area=area(stage,4)}) do
    if e.type=="transport-belt" or e.type=="underground-belt" or e.type=="splitter" or e.type=="loader" then
      for i=1,e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
    elseif e.type=="container" then e.get_inventory(defines.inventory.chest).clear()
    elseif e.type=="assembling-machine" then
      e.get_inventory(defines.inventory.assembling_machine_input).clear()
      e.get_inventory(defines.inventory.assembling_machine_output).clear()
      e.crafting_progress=0; e.bonus_progress=0; e.active=false
    elseif e.type=="inserter" then
      if e.held_stack.valid_for_read then e.held_stack.clear() end
      e.active=false
    elseif e.type=="item-entity" then e.destroy() end
  end
  for _,p in pairs(game.players) do
    for _,name in ipairs(BOARDS.products) do p.remove_item{name=name,count=100000} end
    if p.cursor_stack.valid_for_read then
      for _,name in ipairs(BOARDS.products) do if p.cursor_stack.name==name then p.cursor_stack.clear(); break end end
    end
  end
end

local function prepare(k,index,replay)
  local st=storage.br; local stage=BOARDS.stages[k]; local ss=st.world[k]
  local case=(replay and st.replay.cases or stage.live)[index]
  shift.clear(stage)
  local run={index=index,case=case,feed={},primed={},own={},foreign={}}
  for j,p in ipairs(ss.inputs) do
    p.enabled=not case.inputs or case.inputs[j]==true
    if p.loader then p.loader.active=p.enabled end
    run.feed[j]={0,0}
  end
  for j,p in ipairs(ss.outputs) do
    p.enabled=not case.outputs or case.outputs[j]==true
    p.loader.active=p.enabled
    run.own[j]=0; run.foreign[j]=0
  end
  for _,e in ipairs(game.surfaces[st.surface].find_entities_filtered{area=area(stage),type={"assembling-machine","inserter"}}) do e.active=true end
  st.run[k]=run
end

local function step(k,replay)
  local st=storage.br; local stage=BOARDS.stages[k]; local ss=st.world[k]; local run=st.run[k]
  run.first=run.first or game.tick
  local elapsed=game.tick-run.first
  local offered,consumed,sinks={},{},{}
  for j,p in ipairs(ss.inputs) do if p.enabled then
    if p.belt then
      if elapsed>0 and elapsed%8==0 then
        for lane=1,2 do
          local list=run.case.cycles[lane]
          local item=list[run.feed[j][lane]%#list+1]
          if p.belt.get_transport_line(lane).insert_at_back{name=item,count=1} then
            run.feed[j][lane]=run.feed[j][lane]+1
            offered[item]=(offered[item] or 0)+1
          end
        end
      end
    else
      local inventory=p.chest.get_inventory(defines.inventory.chest)
      local missing=OUTPUT_RESET-inventory.get_item_count(p.item)
      if run.primed[j] then consumed[p.item]=(consumed[p.item] or 0)+missing end
      run.primed[j]=true
      if missing>0 then inventory.insert{name=p.item,count=missing} end
    end
  end end
  for j,p in ipairs(ss.outputs) do
    local inventory=p.chest.get_inventory(defines.inventory.chest)
    local total=inventory.get_item_count()
    local own=inventory.get_item_count(p.item)
    sinks[j]={item=p.item,own=own,foreign=total-own,open=p.enabled}
    run.own[j]=run.own[j]+own; run.foreign[j]=run.foreign[j]+total-own
    if total>0 then inventory.clear() end
  end
  local case_ticks=replay and st.replay.case_ticks or stage.sec*60
  local last=elapsed+1>=case_ticks
  local finished=replay and last and run.index>=#st.replay.cases
  script.raise_event(event_id,{board=k,mode=replay and "replay" or "live",case=run.index,elapsed=elapsed,
    case_ticks=case_ticks,case_end=last,run_end=finished or false,inputs=run.case.inputs,outputs=run.case.outputs,
    cycles=run.case.cycles,sinks=sinks,offered=offered,consumed=consumed})
  if not last then return end
  if finished then st.replay.done=true return end
  prepare(k,replay and run.index+1 or run.index%#stage.live+1,replay)
end

function shift.start_live()
  for k in ipairs(BOARDS.stages) do prepare(k,1) end
end

function shift.tick()
  local st=storage.br
  if not st then return end
  if not st.replay then
    for k in ipairs(BOARDS.stages) do step(k,false) end
  elseif not st.replay.done then
    step(st.replay.board,true)
  end
end

function shift.replay(spec)
  local st=storage.br
  assert(not st.replay,"replay already started")
  for k,stage in ipairs(BOARDS.stages) do
    shift.clear(stage)
    for _,p in ipairs(st.world[k].inputs) do
      p.enabled=false
      if p.loader then p.loader.active=false end
    end
  end
  st.replay={board=spec.board,cases=spec.cases,case_ticks=spec.case_ticks}
  prepare(spec.board,1,true)
  return #spec.cases*spec.case_ticks
end


return shift
