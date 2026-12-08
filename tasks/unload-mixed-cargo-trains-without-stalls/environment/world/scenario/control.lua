local world=require('world')
local permissions=require('setup')
local commissioning={
  {at=0,blocked={},message='Mains power. All ore sinks open.'},
  {at=45*60,blocked={[1]=true,[5]=true},message='Mains test: the outer iron sinks are closed.'},
  {at=75*60,blocked={[1]=true,[4]=true,[5]=true,[8]=true},message='Mains test: the outer ore sinks are closed.'},
  {at=105*60,blocked={[2]=true,[3]=true,[6]=true,[7]=true},message='Mains test: the outer sinks reopened and the inner sinks are closed.'},
  {at=125*60,blocked={},message='Mains test: all ore sinks reopened.'},
  {at=145*60,backup=true,blocked={[1]=true,[3]=true,[6]=true,[8]=true},message='Backup power: four ore sinks are closed. Closed outlets route arriving ore to powered quarantine bins.'},
  {at=165*60,backup=true,blocked={},message='Backup power: all ore sinks reopened.'},
  {at=185*60,backup=true,blocked={[2]=true,[4]=true,[5]=true,[7]=true},message='Backup power: the other four ore sinks are closed and quarantining.'},
  {at=195*60,backup=true,blocked={},message='Backup power: all ore sinks reopened.'}
}
local rehearsal_period=240*60

remote.add_interface('wagon-world',{
  fixtures=world.fixtures,
  refill=world.refill,
  wires=world.wires,
  set_backup=world.set_backup,
  dispatch=world.dispatch,
  dispatch_notice=function() return world.dispatch_notice end,
  rejection_intact=world.rejection_intact,
  terminal_intact=world.terminal_intact,
  audit_permissions=permissions.audit,
  freeze_permissions=permissions.apply
})

script.on_init(function()
  game.forces.player.research_all_technologies()
  local settings=game.surfaces[1].map_gen_settings
  settings.seed=1
  settings.width=128
  settings.height=256
  settings.water=0
  settings.cliff_settings={cliff_elevation_interval=0,cliff_elevation_0=0}
  settings.autoplace_settings={entity={treat_missing_as_default=false,settings={}},decorative={treat_missing_as_default=false,settings={}}}
  game.surfaces[1].map_gen_settings=settings
  game.map_settings.enemy_expansion.enabled=false
  permissions.apply()
  storage.live=world.fixtures(game.surfaces[1],2)
  storage.kit={['express-transport-belt']=400,['express-underground-belt']=40,['fast-underground-belt']=24,['express-splitter']=12,
    ['bulk-inserter']=8,['arithmetic-combinator']=8,['decider-combinator']=8}
end)

script.on_event(defines.events.on_player_created,function(event)
  local p=game.get_player(event.player_index)
  p.admin=false
  p.permission_group=game.permissions.get_group('Default')
  if event.player_index~=1 or storage.original_character or storage.submission_frozen then
    local character=p.character
    p.clear_items_inside()
    p.set_controller{type=defines.controllers.spectator}
    if character and character.valid then character.destroy() end
    return
  end
  if not p.character then p.create_character() end
  storage.original_character=p.character.unit_number
  storage.rehearsal_start=game.tick
  p.teleport({12,21})
  p.zoom=0.225
  p.clear_items_inside()
  for name,count in pairs(storage.kit) do p.insert{name=name,count=count} end
  p.insert{name='construction-robot',count=50}
  local armor=p.get_inventory(defines.inventory.character_armor)
  armor.insert{name='power-armor-mk2',count=1}
  for _,name in ipairs({'fission-reactor-equipment','personal-roboport-mk2-equipment','personal-roboport-mk2-equipment','personal-roboport-mk2-equipment','personal-roboport-mk2-equipment','battery-mk2-equipment','battery-mk2-equipment'}) do
    local equipment=assert(armor[1].grid.put{name=name})
    equipment.energy=equipment.max_energy
  end
  for i,name in ipairs({'express-transport-belt','express-underground-belt','fast-underground-belt','express-splitter',
      'bulk-inserter','arithmetic-combinator','decider-combinator'}) do p.set_quick_bar_slot(i,name) end
end)

remote.add_interface('dst_world',{
  inspect=function()
    return {schema_version='v2',frozen=storage.submission_frozen==true,rehearsal_stopped=storage.rehearsal_start==nil}
  end,
  stop_rehearsal=function()
    storage.rehearsal_start=nil
    storage.submission_frozen=true
    return true
  end,
})

script.on_event(defines.events.on_tick,function()
  if not storage.rehearsal_start or storage.submission_frozen then return end
  local live=storage.live
  local elapsed=(game.tick-storage.rehearsal_start)%rehearsal_period
  local phase=#commissioning
  while elapsed<commissioning[phase].at do phase=phase-1 end
  local step=commissioning[phase]
  if phase~=live.phase then
    world.set_backup(live.sources,step.backup)
    world.dispatch(live.outputs,step.blocked,step.blocked,step.backup)
    game.print(step.message)
    live.phase=phase
  end
  local following=commissioning[phase+1]
  if elapsed==(following and following.at or rehearsal_period)-world.dispatch_notice then
    world.dispatch(live.outputs,step.blocked,(following or commissioning[1]).blocked,step.backup)
  end
  for _,w in ipairs(live.wagons) do world.refill(w) end
  for i,output in ipairs(live.outputs) do
    if not step.blocked[i] then
      for lane=1,2 do output.entity.get_transport_line(lane).clear() end
    end
  end
end)
