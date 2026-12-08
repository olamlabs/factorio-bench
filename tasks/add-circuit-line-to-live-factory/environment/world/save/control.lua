require('__base__/script/freeplay/control.lua')

local function restrict_player(event)
  local player = game.get_player(event.player_index)
  if not player then return end
  player.admin = false
  player.cheat_mode = false
  local group = game.permissions.get_group('task-controls')
  if group then group.add_player(player) end
  if event.player_index == 1 then return end
  player.clear_items_inside()
  local character = player.character
  player.set_controller{type = defines.controllers.spectator}
  if character and character.valid then character.destroy() end
end

require('event_handler').add_lib({
  events = {
    [defines.events.on_player_created] = restrict_player,
    [defines.events.on_player_joined_game] = restrict_player,
  },
})
