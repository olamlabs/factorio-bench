local STAGES=require('stages')
local world={spacing=40,wagon_x=8,sink_x=25.5,dispatch_notice=30}
local MAIN_WATTS=2000000
local BACKUP_WATTS=1158000
local RESERVE_JOULES=6000000

function world.set_backup(sources,backup)
  local watts=backup and BACKUP_WATTS or MAIN_WATTS
  for _,source in ipairs(sources) do source.power_production=watts/60 end
end

function world.wires(entity,terminal)
  local wires={}
  for _,connector in pairs(entity.get_wire_connectors(false)) do
    for _,connection in pairs(connector.real_connections) do
      local target=connection.target
      if not terminal or target.owner==terminal then
        wires[#wires+1]=string.format('%d:%d:%d',connector.wire_connector_id,target.owner.unit_number,target.wire_connector_id)
      end
    end
  end
  table.sort(wires)
  return table.concat(wires,'|')
end

local function signal(name)
  return {type='virtual',name='signal-'..name,quality='normal'}
end

function world.dispatch(outputs,blocked,next_blocked,backup)
  for i,output in ipairs(outputs) do
    local closed=blocked[i]
    local section=output.terminal.get_control_behavior().get_section(1)
    section.set_slot(1,{value=signal('X'),min=closed and (not next_blocked or next_blocked[i]) and 1 or 0})
    section.set_slot(2,{value=signal('Q'),min=closed and backup and 1 or 0})
  end
end

function world.rejection_intact(entity)
  local behavior=entity.get_control_behavior()
  if not behavior or not behavior.circuit_enable_disable or behavior.circuit_read_hand_contents
      or behavior.circuit_set_filters or behavior.circuit_set_stack_size or behavior.connect_to_logistic_network then return false end
  local condition=behavior.circuit_condition
  return condition.first_signal and condition.first_signal.name=='signal-Q' and condition.first_signal.type=='virtual'
      and not condition.second_signal and condition.comparator=='>' and condition.constant==0
end

function world.terminal_intact(entity)
  local behavior=entity.get_control_behavior()
  if entity.operable or not behavior or not behavior.enabled or behavior.sections_count~=1 then return false end
  local section=behavior.get_section(1)
  if not section.active or section.group~='' or section.multiplier~=1 or section.filters_count~=2 then return false end
  for i,name in ipairs({'signal-X','signal-Q'}) do
    local slot=section.get_slot(i)
    if not slot or not slot.value or slot.value.type~='virtual' or slot.value.name~=name
        or slot.value.quality~='normal' or slot.value.comparator~='='
        or (slot.min~=0 and slot.min~=1) then return false end
  end
  return true
end

function world.refill(wagon)
  local inv=wagon.get_inventory(defines.inventory.cargo_wagon)
  for slot=1,40 do
    local item=slot<=20 and 'iron-ore' or 'copper-ore'
    if inv[slot].count<50 then inv[slot].set_stack{name=item,count=50} end
  end
end

function world.fixtures(surface,count)
  surface.request_to_generate_chunks({16,20},4)
  surface.force_generate_chunk_requests()
  for _,e in pairs(surface.find_entities()) do if e.type~='character' then e.destroy() end end
  local tiles={}
  for x=-64,63 do for y=-64,127 do
    tiles[#tiles+1]={name=x<0 and 'water' or 'lab-dark-1',position={x,y}}
  end end
  surface.set_tiles(tiles)
  surface.destroy_decoratives{}
  surface.always_day=true
  surface.peaceful_mode=true
  local f={wagons={},outputs={},fixed={},sources={}}
  local function put(name,x,y,direction)
    local e=assert(surface.create_entity{name=name,position={x,y},direction=direction,force='player'},name)
    e.minable=false
    e.destructible=false
    e.rotatable=false
    e.operable=false
    f.fixed[#f.fixed+1]={entity=e,name=e.name,x=e.position.x,y=e.position.y,direction=e.direction,orientation=e.type=='cargo-wagon' and e.orientation or nil,force=e.force.index}
    return e
  end
  for i=0,count-1 do
    local y=1+world.spacing*i
    for x=0,18,2 do put('straight-rail',x,y,4) end
    local w=put('cargo-wagon',world.wagon_x,y,4)
    local inv=w.get_inventory(defines.inventory.cargo_wagon)
    for slot=1,40 do inv.set_filter(slot,slot<=20 and 'iron-ore' or 'copper-ore') end
    world.refill(w)
    f.wagons[#f.wagons+1]=w
    for _,stage in ipairs(STAGES) do
      local e=put(stage.name,world.wagon_x-stage.y,y+stage.x-1,(stage.direction+4)%16)
      if e.type=='inserter' then
        e.use_filters=true
        e.set_filter(1,stage.x<1 and 'iron-ore' or 'copper-ore')
      end
    end
    put('rail-signal',18.5,y+1.5,4)
    for _,px in ipairs({2,17}) do
      for _,py in ipairs({-10,8}) do put('substation',px,y+py,0) end
    end
    put('substation',27,y-11,0)
    put('substation',26,y+11,0)
    for port,dy in ipairs({-18.5,-17.5,17.5,18.5}) do
      local row=y+dy
      local sign=(port==1 or port==3) and -1 or 1
      local item=dy<0 and 'iron-ore' or 'copper-ore'
      local e=put('express-transport-belt',world.sink_x,row,4)
      local spill=put('express-transport-belt',26.5,row,4)
      local rejector=put('bulk-inserter',26.5,row+sign,sign==1 and 0 or 8)
      f.fixed[#f.fixed].rejector=true
      rejector.use_filters=true
      rejector.set_filter(1,item)
      local behavior=rejector.get_or_create_control_behavior()
      behavior.circuit_enable_disable=true
      behavior.circuit_condition={first_signal=signal('Q'),comparator='>',constant=0}
      local bin=put('steel-chest',26.5,row+2*sign,0)
      local terminal=put('constant-combinator',28.5,row,0)
      f.fixed[#f.fixed].terminal=rejector
      assert(terminal.get_or_create_control_behavior().get_section(1))
      assert(terminal.get_wire_connector(defines.wire_connector_id.circuit_green,true).connect_to(
        rejector.get_wire_connector(defines.wire_connector_id.circuit_green,true),true,defines.wire_origin.script))
      f.outputs[#f.outputs+1]={entity=e,item=item,wagon=i+1,terminal=terminal,bin=bin,spill=spill,rejector=rejector}
    end
    local p=put('electric-energy-interface',23,y-13,0)
    p.electric_buffer_size=RESERVE_JOULES
    p.energy=RESERVE_JOULES
    f.sources[#f.sources+1]=p
  end
  world.set_backup(f.sources,false)
  world.dispatch(f.outputs,{},nil,false)
  for _,fixed in ipairs(f.fixed) do fixed.wires=world.wires(fixed.entity,fixed.terminal) end
  return f
end

return world
