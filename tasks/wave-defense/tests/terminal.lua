local s = storage.wave_defense
local force = game.forces.player
local player = game.players[1]
local silo = s.silo
local silo_valid = silo ~= nil and silo.valid
local character = player and player.character
local controllers = {}
for name, value in pairs(defines.controllers) do controllers[value] = name end
local seals = remote.interfaces['wave-task-controls']
local denied_actions_intact = nil
if seals ~= nil and seals.denied_actions_intact then
  denied_actions_intact = remote.call('wave-task-controls', 'denied_actions_intact')
end
local production = force.get_item_production_statistics(s.surface)
return {
  completed = true,
  engine = script.active_mods.base,
  tick = game.tick,
  round_start_tick = storage.round_start_tick,
  state = s.state,
  day = s.day_number,
  seed = s.surface.map_gen_settings.seed,
  battle_surface = s.surface.name,
  difficulty_easy = s.difficulty == s.config.difficulties.easy,
  infinite = s.config.infinite,
  rockets_launched = force.rockets_launched,
  rocket_parts_produced = production.get_input_count('rocket-part'),
  silo = silo_valid and {
    unit_number = silo.unit_number,
    health = silo.health,
    minable = silo.minable_flag,
    surface = silo.surface.name,
    force = silo.force.name,
    rocket_parts = silo.rocket_parts
  } or nil,
  player_count = #game.players,
  player = player and {
    index = player.index,
    admin = player.admin,
    cheat_mode = player.cheat_mode,
    connected = player.connected,
    controller = controllers[player.controller_type],
    ticks_to_respawn = player.ticks_to_respawn,
    force = player.force.name,
    surface = player.surface.name,
    permission_group = player.permission_group and player.permission_group.name,
    character = character and character.valid and {
      force = character.force.name,
      surface = character.surface.name
    } or nil
  } or nil,
  denied_actions_intact = denied_actions_intact,
  money = s.money,
  upgrades = s.team_upgrades,
  evolution = game.forces.enemy.get_evolution_factor(s.surface),
  kills = force.get_kill_count_statistics(s.surface).input_counts
}
