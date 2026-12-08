local opening = {
  {15,75}, {52,30}, {50,35}, {46,29}, {52,38}, {46,31},
}
local follow_up = {44,36}

local function raid(s, site, count, wave)
  local start, target
  if site.x > 460 then
    start, target = {site.x - 14, site.y}, {404, site.y}
  else
    start, target = {site.x, site.y - 12}, {site.x, -224}
    count = math.floor(count/2)
  end
  local group = s.create_unit_group{position = start, force = "enemy"}
  for i = 1,count do
    local name = i % (wave == 1 and 5 or 3) == 0 and "behemoth-biter" or "big-biter"
    local position = s.find_non_colliding_position(name, start, 17, 0.5)
    if position then
      local unit = s.create_entity{name = name, position = position, force = "enemy"}
      group.add_member(unit)
    end
  end
  group.set_command{type = defines.command.attack_area, destination = target, radius = 42, distraction = defines.distraction.by_enemy}
  group.start_moving()
end

remote.add_interface("annex_siege", {
  begin_hold = function()
    local siege = assert(storage.annex_siege)
    assert(not siege.next_wave, "the siege has already started")
    siege.next_wave = game.tick + 3600
  end,
})

script.on_event(defines.events.on_tick, function(event)
  local siege = storage.annex_siege
  if not siege or not siege.next_wave or event.tick < siege.next_wave then return end
  local s = game.surfaces[1]
  siege.wave = siege.wave + 1
  local profile = opening[siege.wave] or follow_up
  siege.next_wave = event.tick + profile[2]*60
  for _, nest in ipairs(siege.nests) do
    if nest.valid then raid(s,nest.position,profile[1],siege.wave) end
  end
end)
