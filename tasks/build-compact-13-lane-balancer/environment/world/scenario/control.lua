local NOTCHES = {{-48, 29, 32, 39}, {34, -6, 59, -2}}

script.on_init(function()
  local s = game.surfaces[1]
  s.request_to_generate_chunks({8,4}, 3)
  s.force_generate_chunk_requests()
  for _, e in pairs(s.find_entities()) do if e.type ~= "character" then e.destroy() end end
  local tiles = {}
  for x = -64, 80 do
    for y = -64, 96 do
      local name = "refined-concrete"
      for _, n in ipairs(NOTCHES) do
        if x >= n[1] and x <= n[3] and y >= n[2] and y <= n[4] then name = "deepwater" end
      end
      tiles[#tiles+1] = {name = name, position = {x,y}}
    end
  end
  s.set_tiles(tiles)
  s.peaceful_mode = true
  s.freeze_daytime = true
  s.daytime = 0
end)

script.on_event(defines.events.on_player_created, function(event)
  local player = game.get_player(event.player_index)
  player.admin = false
  player.cheat_mode = false
  if event.player_index ~= 1 then
    player.clear_items_inside()
    player.set_controller({type = defines.controllers.spectator})
    return
  end
end)
