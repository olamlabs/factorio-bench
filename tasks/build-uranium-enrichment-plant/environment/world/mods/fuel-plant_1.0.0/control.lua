local function engineer(player)
  return player.index==1 and not player.admin and not player.cheat_mode and player.physical_controller_type==defines.controllers.character and player.character and player.character.valid and player.character.force==game.forces.player and player.character.surface.index==1
end
script.on_event(defines.events.on_pre_player_died,function(event)
  if not storage.audit or event.player_index~=1 then return end
  local player=game.get_player(event.player_index)
  storage.pending_death=nil
  if not engineer(player) then return end
  remote.call('freeplay','set_respawn_items',{})
  storage.pending_death={uid=player.character.unit_number,tick=event.tick,position=player.character.position}
end)
script.on_event(defines.events.on_player_respawned,function(event)
  if event.player_index~=1 then return end
  local death=storage.pending_death
  storage.pending_death=nil
  if not death then return end
  local player=game.get_player(event.player_index)
  if not engineer(player) then return end
  storage.audit.successors=storage.audit.successors or {}
  storage.audit.successors[death.uid]={uid=player.character.unit_number,tick=death.tick,position=death.position}
end)
local minute_ticks=60*60
local shipments={
  [2]={batch=2},
  [3]={batch=0,closed='uranium-fuel-cell',notice='Fuel-cell dispatch is closed.'},
  [4]={ore=false,notice='U-238 deliveries have stopped.'},
  [8]={ore=true,notice='U-238 deliveries have resumed.'},
  [9]={iron=false,solid=false,closed=false,notice='Fuel-cell dispatch has reopened. Iron and solid-fuel deliveries have stopped.'},
  [11]={iron=true,solid=true,notice='Iron and solid-fuel deliveries have resumed.'},
  [12]={solid=false,closed='nuclear-fuel',notice='Nuclear-fuel dispatch is closed. Solid-fuel deliveries have stopped.'},
  [15]={solid=true,notice='Solid-fuel deliveries have resumed.'},
  [16]={ore=false,solid=false,notice='U-238 and solid-fuel deliveries have stopped.'},
  [18]={closed=false,notice='Nuclear-fuel dispatch has reopened.'},
  [20]={ore=true,solid=true,notice='U-238 and solid-fuel deliveries have resumed.'},
}

local function reopen(live)
  if not live.closed then return end
  local inventory=live.dispatch[live.closed].get_inventory(defines.inventory.chest)
  if inventory.get_bar()==1 then inventory.set_bar() end
  live.closed=nil
end

script.on_nth_tick(minute_ticks,function()
  local live=storage.rehearsal
  if not live then return end
  live.minute=live.minute%20+1
  for item,chest in pairs(live.dispatch) do
    if item~=live.closed then
      local inventory=chest.get_inventory(defines.inventory.chest)
      local count=inventory.get_item_count(item)
      if count>0 then inventory.remove{name=item,count=count} end
    end
  end
  local change=shipments[live.minute] or {}
  if change.closed~=nil then
    reopen(live)
    if change.closed then
      live.closed=change.closed
      local inventory=live.dispatch[live.closed].get_inventory(defines.inventory.chest)
      if inventory.get_bar()==#inventory+1 then inventory.set_bar(1) end
    end
  end
  local batch=change.batch or 1
  for key,feed in pairs(live.feeds) do
    if change[key]~=nil then live.receiving[key]=change[key] end
    if batch>0 and live.receiving[key] then feed.chest.insert{name=feed.item,count=feed.rate*batch} end
  end
  if change.notice then game.print(change.notice) end
end)

remote.add_interface('fuel-plant-audit',{
  begin=function() storage.audit={} return true end,
  read=function() return storage.audit end,
  configure=function(task,feeds,dispatch)
    assert(not storage.task,'plant already configured')
    storage.task=task
    storage.rehearsal={minute=0,feeds=feeds,dispatch=dispatch,receiving={ore=true,iron=true,solid=true}}
  end,
  task=function() return storage.task end,
  dispatch_bar=function(unit_number)
    local live=storage.rehearsal
    if live and live.closed and live.dispatch[live.closed].unit_number==unit_number then return 1 end
  end,
  stop_rehearsal=function()
    if storage.rehearsal then reopen(storage.rehearsal) end
    storage.rehearsal=nil
  end,
})
