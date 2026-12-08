local MINUTE = 3600

local COMPOSITIONS = {
  full = {{"medium-biter", 20}, {"big-biter", 42}, {"medium-spitter", 15}, {"big-spitter", 27}},
  reduced = {{"medium-biter", 20}, {"big-biter", 42}, {"medium-spitter", 15}, {"big-spitter", 19}},
  west = {{"big-biter", 24}, {"behemoth-biter", 3}, {"big-spitter", 14}, {"behemoth-spitter", 2}},
}
local COMPOSITION_OF = {["east-north"] = "full", ["south-east"] = "full", ["east-south"] = "reduced", ["south-west"] = "reduced", ["west-oil"] = "west"}

local LIVE = {
  first = 3 * MINUTE,
  cycle = {
    {2, {"east-north"}}, {4, {"west-oil"}}, {4, {"south-east"}}, {4, {"east-south"}}, {4, {"south-west"}},
    {4, {"east-north", "south-east"}}, {4, {"east-south", "south-west", "west-oil"}},
  },
}

local HELD_OUT = {
  {name = "far-east-with-southwest", launches = {
    {0.5, {"east-north", "south-west"}}, {2.5, {"west-oil"}}, {4.5, {"east-north", "south-west"}}, {6.5, {"west-oil"}}, {8.5, {"east-north", "south-west"}}}},
  {name = "both-east-fronts", launches = {
    {1.0, {"east-north", "east-south", "west-oil"}}, {4.75, {"east-north", "east-south"}}, {8.5, {"east-north", "east-south", "west-oil"}}}},
  {name = "southwest-with-southeast", launches = {
    {0.75, {"south-west", "south-east"}}, {2.5, {"west-oil"}}, {4.5, {"south-west", "south-east"}}, {6.5, {"west-oil"}}, {8.25, {"south-west", "south-east"}}}},
  {name = "east-south-with-southeast", launches = {
    {0.5, {"east-south", "south-east", "west-oil"}}, {4.5, {"east-south", "south-east"}}, {8.5, {"east-south", "south-east", "west-oil"}}}},
  {name = "crossfire-offset", launches = {
    {0.75, {"east-north", "south-east"}}, {3.25, {"east-south", "south-west", "west-oil"}},
    {5.75, {"east-north", "south-east", "west-oil"}}, {8.25, {"east-south", "south-west"}}}},
  {name = "east-south-and-southwest-then-far-east", launches = {
    {1.0, {"east-south", "south-west"}}, {3.0, {"east-north", "west-oil"}},
    {5.0, {"east-south", "south-west"}}, {7.0, {"east-north", "west-oil"}}, {8.5, {"east-south", "south-west"}}}},
}

local function front_named(w, name)
  for _, front in ipairs(w.fronts) do
    if front.name == name then return front end
  end
  error("unknown front " .. name)
end

local function launch(front)
  local s = game.surfaces[1]
  local nests = s.find_entities_filtered{type = "unit-spawner", force = "enemy", position = front.nest, radius = 40}
  if #nests == 0 then return end
  local group = s.create_unit_group{position = front.nest, force = "enemy"}
  local count = 0
  local dusk = front.name ~= "west-oil" and s.daytime >= s.dusk and s.daytime < s.evening
  local function join(name, number)
    for _ = 1, number do
      local nest = nests[count % #nests + 1]
      local pos = s.find_non_colliding_position(name, nest.position, 24, 0.5)
      if pos then
        group.add_member(s.create_entity{name = name, position = pos, force = "enemy"})
        count = count + 1
      end
    end
  end
  for _, c in ipairs(COMPOSITIONS[COMPOSITION_OF[front.name]]) do
    join(c[1], c[2] - ((dusk and c[1] == "big-biter") and 7 or 0))
  end
  if dusk then join("behemoth-biter", 1) end
  group.set_command{type = defines.command.attack_area, destination = front.target, radius = 16, distraction = defines.distraction.by_enemy}
  group.start_moving()
end

local function dispatch()
  local w = storage.fortress_waves
  if not w or not w.queue then return end
  local tick = game.tick
  while w.queue[1] and tick >= w.queue[1].tick do
    local due = table.remove(w.queue, 1)
    for _, name in ipairs(due.fronts) do launch(front_named(w, name)) end
    if due.live then
      local delay = LIVE.cycle[w.live_index][1]
      w.live_index = w.live_index % #LIVE.cycle + 1
      w.queue[#w.queue + 1] = {tick = due.tick + delay * MINUTE, fronts = LIVE.cycle[w.live_index][2], live = true}
    end
  end
end

local function install()
  local w = storage.fortress_waves
  local fronts = {}
  for _, front in ipairs(w.fronts) do
    if front.name ~= "west-oil" then fronts[#fronts + 1] = {name = front.name, nest = front.nest, target = front.target} end
  end
  fronts[#fronts + 1] = {name = "west-oil", nest = {-85, 154}, target = {-21, 163}}
  storage.fortress_waves = {fronts = fronts, live_index = 1, queue = {{tick = game.tick + LIVE.first, fronts = LIVE.cycle[1][2], live = true}}}
end

local function hold(name)
  local w = storage.fortress_waves
  for _, profile in ipairs(HELD_OUT) do
    if profile.name == name then
      w.queue = {}
      for _, entry in ipairs(profile.launches) do
        w.queue[#w.queue + 1] = {tick = math.floor((game.tick + entry[1] * MINUTE) / 60) * 60, fronts = entry[2]}
      end
      return
    end
  end
  error("unknown wave profile " .. name)
end

local function held_out_names()
  local names = {}
  for _, profile in ipairs(HELD_OUT) do names[#names + 1] = profile.name end
  return names
end

return {
  on_nth_tick = {[60] = dispatch},
  add_remote_interface = function()
    remote.add_interface("fortress_waves", {install = install, hold = hold, held_out = held_out_names})
  end,
}
