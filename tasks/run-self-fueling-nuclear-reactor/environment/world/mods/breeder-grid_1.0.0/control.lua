script.on_event(defines.events.on_player_created, function(event)
  if event.player_index == 1 then return end
  local player = game.get_player(event.player_index)
  local character = player.character
  player.admin = false
  player.clear_items_inside()
  player.set_controller{type=defines.controllers.spectator}
  if character and character.valid then character.destroy() end
end)

local rehearsal = {
  {seconds=48, mw=18, ore=0, notice="Ore shipments are suspended."},
  {seconds=42, mw=37.8, ore=12, notice="Ore shipments resume. The customer is testing peak demand."},
  {seconds=54, mw=6, ore=18, notice="The customer's draw is back to normal."},
}

remote.add_interface("breeder-grid", {
  start_rehearsal=function(customer, ore, reactor)
    storage.rehearsal={customer=customer, ore=ore, reactor=reactor, phase=0, next_tick=0}
  end,
  stop_rehearsal=function() storage.rehearsal=nil end,
})

script.on_nth_tick(60, function(event)
  local live=storage.rehearsal
  if not live or event.tick<live.next_tick then return end
  if live.phase==0 and not live.reactor.burner.currently_burning then return end
  live.phase=live.phase%#rehearsal+1
  local phase=rehearsal[live.phase]
  live.customer.power_usage=phase.mw*1000000/60
  if phase.ore>0 then live.ore.insert{name="uranium-ore",count=phase.ore} end
  live.next_tick=event.tick+phase.seconds*60
  game.print(phase.notice)
end)
