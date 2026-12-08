remote.add_interface("dst_world",{
  inspect=function()
    return {schema_version="v2",rehearsal_stopped=storage.rehearsal_stopped==true}
  end,
  stop_rehearsal=function()
    storage.rehearsal_stopped=true
    return true
  end,
})

script.on_nth_tick(60,function()
  if storage.rehearsal_stopped or not storage.shift then return end
  local elapsed = (game.tick-storage.shift.started_at)%32400
  local phase = math.floor(elapsed/10800)
  local names = {"normal","solar-dark","input-dip"}
  local name = names[phase+1]
  if storage.shift.phase ~= name then
    storage.shift.phase = name
    game.print("Factory shift: "..name)
  end
  game.surfaces[1].daytime = phase==1 and 0.5 or 0
  local supplying = phase~=2 or elapsed%10800>=5400
  storage.shift.supplying = supplying
  storage.primary_iron.active = supplying
  storage.primary_copper.active = supplying
end)
