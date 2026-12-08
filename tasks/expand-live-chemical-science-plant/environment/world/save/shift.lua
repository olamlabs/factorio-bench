local shift = {}

local SECOND = 60

shift.bays = {
  west = {switch = {54.5, -447.5}},
  north = {switch = {68.5, -470.5}},
}

local function staggered(t)
  return t % 3600 < 2400, (t + 1800) % 3600 < 2400
end

local modes = {
  W = function() return true, false end,
  N = function() return false, true end,
  both = function() return true, true end,
  dark = function() return false, false end,
  stagger = staggered,
}

local live = {
  {"W", 150}, {"dark", 90}, {"N", 150}, {"stagger", 120}, {"dark", 120}, {"both", 120},
  {"W", 60}, {"N", 60}, {"dark", 60}, {"stagger", 90},
}

local permutations = {
  ["dark-mid-north"] = {{180, "both"}, {300, "dark"}, {math.huge, "N"}},
  ["twin-dark"] = {{180, "W"}, {240, "dark"}, {270, "N"}, {330, "dark"}, {math.huge, "both"}},
  ["split-dark"] = {{190, "N"}, {250, "dark"}, {280, "W"}, {340, "dark"}, {math.huge, "N"}},
  ["stagger-dark"] = {{200, "stagger"}, {260, "dark"}, {280, "stagger"}, {340, "dark"}, {math.huge, "W"}},
  ["long-dark-west"] = {{190, "both"}, {310, "dark"}, {math.huge, "W"}},
  ["quick-dark"] = {
    {180, "both"}, {220, "dark"}, {245, "N"}, {285, "dark"}, {300, "W"}, {340, "dark"}, {math.huge, "both"},
  },
}

local names = {"dark-mid-north", "twin-dark", "split-dark", "stagger-dark", "long-dark-west", "quick-dark"}

local function set_bays(west, north)
  local s = game.surfaces[1]
  for name, open in pairs{west = west, north = north} do
    local behavior = s.find_entity("constant-combinator", shift.bays[name].switch).get_or_create_control_behavior()
    if behavior.enabled ~= open then behavior.enabled = open end
  end
end

local function open_bays(state, tick)
  if state.permutation then
    local elapsed = tick - state.start
    for _, segment in ipairs(permutations[state.permutation]) do
      if elapsed < segment[1] * SECOND then return modes[segment[2]](elapsed) end
    end
  end
  local total = 0
  for _, segment in ipairs(live) do total = total + segment[2] * SECOND end
  local elapsed = (tick - state.origin) % total
  for _, segment in ipairs(live) do
    if elapsed < segment[2] * SECOND then return modes[segment[1]](elapsed) end
    elapsed = elapsed - segment[2] * SECOND
  end
end

function shift.tick(event)
  local state = storage.dispatch
  if not state then
    state = {origin = event.tick}
    storage.dispatch = state
  end
  set_bays(open_bays(state, event.tick))
end

function shift.begin(name)
  assert(permutations[name], name)
  local origin = storage.dispatch and storage.dispatch.origin or game.tick
  storage.dispatch = {origin = origin, permutation = name, start = game.tick}
  set_bays(open_bays(storage.dispatch, game.tick))
  return game.tick
end

function shift.names() return names end

function shift.lock_recipes()
  for _, name in ipairs{"roboport", "logistic-robot", "requester-chest", "buffer-chest", "active-provider-chest", "beacon"} do
    game.forces.player.recipes[name].enabled = false
  end
end

return shift
