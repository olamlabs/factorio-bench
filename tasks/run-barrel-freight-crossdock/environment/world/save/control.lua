require('__base__/script/freeplay/control.lua')

local function lock_single_actor(event)
  local player = game.get_player(event.player_index)
  if not player then return end
  player.admin = false
  player.cheat_mode = false
  if event.player_index ~= 1 then
    if player.controller_type == defines.controllers.cutscene then player.exit_cutscene() end
    player.clear_items_inside()
    local character = player.character
    if player.controller_type ~= defines.controllers.spectator then
      player.set_controller{type = defines.controllers.spectator}
    end
    if character and character.valid then character.destroy() end
    return
  end
end

require('event_handler').add_lib({
  events = {
    [defines.events.on_player_created] = lock_single_actor,
    [defines.events.on_player_joined_game] = lock_single_actor,
  },
})

local shift = require('shift')

remote.add_interface('crossdock', {start_shift = shift.start, status = shift.status, held_out = shift.held_out})
script.on_nth_tick(30, shift.tick)
