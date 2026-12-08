local event_handler = require('event_handler')
remote.add_interface('wave-task-controls', require('permissions'))
event_handler.add_lib(require('wave_defense'))
event_handler.add_lib({events = {
  [defines.events.on_tick] = function()
    local s = storage.wave_defense
    if not storage.round_start_tick then return end
    if s.state == 1 and s.day_number > 20 then s.state = 3 end
    if s.state == 4 or s.state == 3 then
      game.set_game_state{game_finished = true, player_won = s.state == 4, can_continue = false}
    end
  end,
  [defines.events.on_pre_scenario_finished] = function(event)
    if not event.player_won then log("Task scenario defeated") end
  end
}})
