local economy = require("economy")
local gui = require("gui")
local map = require("map")
local market = require("market")

local session = {}

function session.balance(player)
  local sim = storage.sim
  if sim then return sim.start_balance + sim.income end
  return economy.balance_building(player)
end

function session.refresh()
  local player = game.players[1]
  if not player or not player.connected then return end
  gui.balance(session.balance(player))
  local sim = storage.sim
  if sim and not sim.finished then
    gui.progress(math.min(1, (game.tick - sim.start) / market.sim_ticks), game.speed)
  end
end

local function restore(player)
  local body = storage.body
  assert(body and body.valid, "the planning character is gone")
  if player.surface ~= body.surface then player.teleport(body.position, body.surface) end
  player.set_controller{type = defines.controllers.character, character = body}
end

function session.start(sequence, name)
  local player = game.players[1]
  if player.controller_type == defines.controllers.remote then
    if player.connected then
      player.print("Leave remote view before pressing Start.")
      return false
    end
    player.exit_remote_view()
  end
  local sim = market.start(sequence, name, economy.coins(player) + economy.refund(player) - storage.ts.debt)
  if player.controller_type == defines.controllers.character then
    storage.body = player.character
    storage.view = player.position
  end
  if player.connected then
    player.set_controller{type = defines.controllers.ghost}
    player.teleport(storage.view, sim.surface)
    storage.speed = storage.speed or 8
    game.speed = storage.speed
    gui.run_mode(player, game.speed)
    session.refresh()
  end
  return true
end

function session.reset()
  local player = game.players[1]
  if player.controller_type == defines.controllers.remote then player.exit_remote_view() end
  local sim = storage.sim
  if sim then
    if player.controller_type ~= defines.controllers.character or player.surface == sim.surface then restore(player) end
    game.delete_surface(sim.surface)
    storage.sim = nil
  elseif player.controller_type ~= defines.controllers.character then
    restore(player)
  end
  game.speed = 1
  if player.connected then
    gui.build_mode(player)
    session.refresh()
  end
end

function session.on_click(event)
  local name = event.element.name
  if name == "tightspot_start" then
    session.start(market.standard, "standard")
  elseif name == "tightspot_reload" then
    session.reset()
  elseif name == "tightspot_faster" and storage.speed < 64 then
    storage.speed = storage.speed * 2
    game.speed = storage.speed
  elseif name == "tightspot_slower" and storage.speed > 1 then
    storage.speed = storage.speed / 2
    game.speed = storage.speed
  end
end

function session.audit()
  local player = game.players[1]
  local intact = true
  for _, fixture in ipairs(storage.fixtures) do
    local entity = game.surfaces[1].find_entity(fixture.name, fixture.position)
    if not entity or entity.operable ~= fixture.operable then
      intact = false
    end
  end
  local body = storage.body
  local body_ok = storage.character_unit ~= nil
    and (not (player and player.connected) or (body ~= nil and body.valid and body.unit_number == storage.character_unit))
  local actor_ok = player ~= nil and player.index == 1 and body_ok
    and player.permission_group ~= nil and player.permission_group.name == "Default"
    and ((player.controller_type == defines.controllers.character and (not player.connected or player.character == body))
      or (storage.sim ~= nil and player.controller_type == defines.controllers.ghost))
  return {players = #game.players, player_index = player and player.index or nil,
    admin = player and player.admin or false, cheat_mode = player and player.cheat_mode or false,
    controller = player and player.controller_type or nil, original_character = actor_ok,
    fixtures_intact = intact, running = storage.sim ~= nil}
end

return session
