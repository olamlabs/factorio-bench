local player = game.players[1]
local dock = storage.circuit_dispatch
local witness = {tick = game.tick, build_start_tick = storage.build_to_spec_start_tick}
if player then
  witness.actor = {index = player.index, name = player.name, connected = player.connected, admin = player.admin}
end
if dock and dock.valid then
  witness.dispatch = {name = dock.name, x = dock.position.x, y = dock.position.y, held = dock.get_item_count("electronic-circuit")}
end
return helpers.table_to_json(witness)
