require('__base__/script/freeplay/control.lua')
local function restrict_extra_player(event)
  local player = game.get_player(event.player_index)
  if not player then return end
  player.admin = false
  player.cheat_mode = false
  local group = game.permissions.get_group('task-controls')
  if group then group.add_player(player) end
  if storage.actor_index and event.player_index ~= storage.actor_index then
    player.clear_items_inside()
    local character = player.character
    player.set_controller{type = defines.controllers.spectator}
    if character and character.valid then character.destroy() end
    return
  end
end

require('event_handler').add_lib{
  events = {
    [defines.events.on_player_created] = restrict_extra_player,
    [defines.events.on_player_joined_game] = restrict_extra_player,
  },
}

local shift = require('shift')

remote.add_interface('dispatch', {begin = shift.begin, permutations = shift.names})
script.on_nth_tick(1, shift.tick)
script.on_event(defines.events.on_research_finished, shift.lock_recipes)
