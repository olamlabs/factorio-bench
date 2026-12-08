require('__base__/script/freeplay/control.lua')


require('event_handler').add_lib(require('evening-shift'))
require('event_handler').add_lib(require('fortress-waves'))
local function lock_player(event)
  local player = game.get_player(event.player_index)
  if not player or not player.valid then return end
  player.admin = false
  player.cheat_mode = false
  local group = game.permissions.get_group('task-controls')
  if group then
    player.permission_group = group
  end
  if event.player_index ~= 1 then
    if player.controller_type == defines.controllers.cutscene then player.exit_cutscene() end
    if player.controller_type == defines.controllers.remote then player.exit_remote_view() end
    player.clear_items_inside()
    local character = player.character
    if player.controller_type ~= defines.controllers.spectator then
      player.set_controller{type = defines.controllers.spectator}
    end
    if character and character.valid then character.destroy() end
  end
end

require('event_handler').add_lib({
  events = {
    [defines.events.on_player_created] = lock_player,
    [defines.events.on_player_joined_game] = lock_player,
  },
})
