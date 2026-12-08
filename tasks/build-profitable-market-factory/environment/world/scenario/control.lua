local economy = require("economy")
local gui = require("gui")
local map = require("map")
local market = require("market")
local session = require("session")
local setup = require("setup")

remote.add_interface("tightspot", {
  reset = session.reset,
  schedules = function() return market.schedule_names end,
  start = function(name)
    return session.start(name and assert(market.schedules[name], name) or market.standard, name or "standard")
  end,
  result = market.result,
  audit = function()
    local audit = session.audit()
    audit.permissions = setup.audit()
    return audit
  end
})

script.on_init(function()
  game.map_settings.pollution.enabled = false
  game.map_settings.enemy_expansion.enabled = false
  setup.apply()
  map.build()
  map.cover_land()
  economy.init()
end)

script.on_event(defines.events.on_player_created, function(event)
  local player = game.get_player(event.player_index)
  player.admin = false
  player.cheat_mode = false
  player.permission_group = game.permissions.get_group("Default")
  if event.player_index ~= 1 then
    player.clear_items_inside()
    player.set_controller{type = defines.controllers.spectator}
    game.kick_player(event.player_index, "This task has one player.")
    return
  end
  if storage.character_unit then return end
  economy.equip(player)
  storage.body = player.character
  storage.character_unit = player.character.unit_number
  gui.init(player)
  session.refresh()
end)

script.on_event(defines.events.on_player_joined_game, function(event)
  if event.player_index ~= 1 then game.kick_player(event.player_index, "This task has one player.") end
end)

script.on_event(defines.events.on_gui_click, session.on_click)

script.on_event(defines.events.on_pre_player_mined_item, function(event)
  economy.on_mined(game.get_player(event.player_index), event.entity)
end)

script.on_event(defines.events.on_robot_pre_mined, function(event)
  economy.on_mined(game.players[1], event.entity)
end)

script.on_event(defines.events.on_built_entity, function(event)
  economy.on_built(game.get_player(event.player_index), event.entity)
end)

script.on_event(defines.events.on_robot_built_entity, function(event)
  economy.on_built(game.players[1], event.entity)
end)

script.on_event(defines.events.script_raised_built, function(event)
  economy.idle(event.entity)
end)

script.on_event(defines.events.on_market_item_purchased, economy.on_purchased)

script.on_nth_tick(30, session.refresh)

script.on_event(defines.events.on_tick, function()
  market.tick()
  local sim = storage.sim
  if sim and sim.finished and not sim.announced then
    sim.announced = true
    game.print("Final balance: " .. sim.balance)
  end
end)
