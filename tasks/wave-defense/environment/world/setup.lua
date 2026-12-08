assert(game.tick_paused)
assert(#game.players == 1)
assert(not storage.round_start_tick)
local s = assert(storage.wave_defense)
s.difficulty = s.config.difficulties.easy
s.config.infinite = false
create_battle_surface(2390375328)
start_round()
game.forces.enemy.set_evolution_factor(0.1, s.surface)
storage.round_start_tick = game.tick
storage.task_character = assert(game.players[1].character)

remote.call('wave-task-controls', 'apply')
