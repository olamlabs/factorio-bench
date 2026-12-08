local function prune(w)
  for i, members in pairs(w.members) do
    if i < #w.log - 4 then w.members[i] = nil end
  end
end

local function spawn(s, nest_position, target, composition)
  local nests = s.find_entities_filtered{type = "unit-spawner", force = "enemy", position = nest_position, radius = 40}
  if #nests == 0 then return {} end
  local group = s.create_unit_group{position = nest_position, force = "enemy"}
  local members = {}
  for _, c in ipairs(composition) do
    for _ = 1, c[2] do
      local nest = nests[#members % #nests + 1]
      local pos = s.find_non_colliding_position(c[1], nest.position, 24, 0.5)
      if pos then
        local unit = s.create_entity{name = c[1], position = pos, force = "enemy"}
        group.add_member(unit)
        members[#members + 1] = unit
      end
    end
  end
  group.set_command{type = defines.command.attack_area, destination = target, radius = 16, distraction = defines.distraction.by_enemy}
  group.start_moving()
  return members
end

local function dispatch()
  local w = storage.fortress_waves
  if not w then return end
  local s = game.surfaces[1]
  for _, x in ipairs(w.extra or {}) do
    if x.next and game.tick >= x.next then
      x.next = x.next + x.interval
      x.log[#x.log + 1] = {tick = game.tick, units = #spawn(s, x.nest, x.target, x.composition)}
    end
  end
  if not w.next or game.tick < w.next then return end
  w.next = w.next + w.interval
  local n = #w.log + 1
  local front = w.fronts[(n - 1) % #w.fronts + 1]
  local members = spawn(s, front.nest, front.target, w.composition)
  w.log[n] = {tick = game.tick, front = front.name, units = #members}
  if #members > 0 then w.members[n] = members end
  prune(w)
end

return {on_nth_tick = {[60] = dispatch}}
