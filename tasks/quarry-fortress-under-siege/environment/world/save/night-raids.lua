local function spawn(surface, nest_position, target, composition, scale)
  local nests = surface.find_entities_filtered{type = "unit-spawner", force = "enemy", position = nest_position, radius = 40}
  if #nests == 0 then return 0 end
  local group = surface.create_unit_group{position = nest_position, force = "enemy"}
  local spawned = 0
  for _, part in ipairs(composition) do
    for _ = 1, math.floor(part[2] * scale + 0.5) do
      local nest = nests[spawned % #nests + 1]
      local position = surface.find_non_colliding_position(part[1], nest.position, 24, 0.5)
      if position then
        group.add_member(surface.create_entity{name = part[1], position = position, force = "enemy"})
        spawned = spawned + 1
      end
    end
  end
  group.set_command{type = defines.command.attack_area, destination = target, radius = 16, distraction = defines.distraction.by_enemy}
  group.start_moving()
  return spawned
end

local function update()
  local night = storage.night_raids
  if not night then return end
  local surface = game.surfaces[1]
  local scale = night.surge[night.raid_count % #night.surge + 1]
  local raided = false
  for name, raid in pairs(night.raids) do
    local at = raid.at or night.at
    if surface.daytime >= at and surface.daytime < at + 0.05 then
      if not raid.raided then
        raid.raided, raided = true, true
        local nest = raid.nests[night.raid_count % #raid.nests + 1]
        local spawned = spawn(surface, nest, raid.target, raid.composition, scale)
        log("night raid " .. name .. " tick=" .. game.tick .. " scale=" .. scale .. " nest=" .. nest[1] .. "," .. nest[2] .. " spawned=" .. spawned)
        game.print({"", "Night raid: the southern nests are moving on the ", name == "quarry" and "quarry" or "south wall", "."})
      end
    else
      raid.raided = false
    end
  end
  if raided then night.raid_count = night.raid_count + 1 end
end

return {on_nth_tick = {[60] = update}}
