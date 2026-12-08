local shift = {}

local MINUTE = 3600
local SWING = 24
local GOODS = {"piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel"}

shift.sites = {
  {name = "Quarry", x = 161, base = 54, extra = 27},
  {name = "Relay", x = 233, base = 43, extra = 22},
  {name = "Breakwater", x = 329, base = 76, extra = 38},
  {name = "Magazine Exchange"},
}

local bank_a = {72, -375}
local bank_b = {{86.5, -362.5}, {87.5, -362.5}, {88.5, -362.5}, {89.5, -362.5}, {90.5, -362.5}}
local depot_fuel = {{82.5, -362.5}, {92.5, -362.5}, {96.5, -362.5}, {104.5, -362.5}, {54.5, -368.5}}

shift.rosters = {
  live = {
    length = 24,
    closed = {{site = 1, from = 2, to = 5}, {site = 2, from = 7, to = 10}, {site = 3, from = 12, to = 15},
              {site = 1, from = 17, to = 19}},
    bank_a = {{from = 4, to = 10}},
    bank_b = {{from = 14, to = 20}},
    fuel = {{from = 20, to = 23}},
    surge = {{site = 4, from = 8, to = 13}, {site = 1, from = 16, to = 20}},
    patrols = {{at = 10, name = "medium-biter", count = 8}, {at = 20, name = "medium-biter", count = 8}},
  },
  ["quarry-relay"] = {
    length = 15,
    closed = {{site = 1, from = 4, to = 9}, {site = 2, from = 4, to = 9}},
    patrols = {{at = 6, name = "medium-biter", count = 24}},
  },
  ["quarry-breakwater"] = {
    length = 15,
    closed = {{site = 1, from = 5, to = 10}, {site = 3, from = 5, to = 10}},
    patrols = {{at = 3, name = "medium-biter", count = 24}, {at = 8, name = "big-biter", count = 24, spitters = 6}},
  },
  ["relay-breakwater"] = {
    length = 15,
    closed = {{site = 2, from = 4, to = 8}, {site = 3, from = 4, to = 8}},
    patrols = {{at = 9, name = "big-biter", count = 30, spitters = 8}},
  },
  ["staggered-reopen"] = {
    length = 15,
    closed = {{site = 1, from = 4, to = 10}, {site = 2, from = 4, to = 7}},
    surge = {{site = 4, from = 5, to = 9}},
    patrols = {{at = 11, name = "medium-biter", count = 30}},
  },
  ["bank-a-outage"] = {
    length = 15,
    closed = {{site = 3, from = 7, to = 10}},
    bank_a = {{from = 3, to = 12}},
    patrols = {{at = 5, name = "medium-biter", count = 24}},
  },
  ["bank-b-outage"] = {
    length = 15,
    closed = {{site = 2, from = 6, to = 9}},
    bank_b = {{from = 3, to = 12}},
    patrols = {{at = 10, name = "medium-biter", count = 30}},
  },
  ["exchange-surge-assault"] = {
    length = 15,
    closed = {{site = 1, from = 8, to = 11}},
    surge = {{site = 4, from = 4, to = 12}},
    patrols = {{at = 5, name = "big-biter", count = 40, spitters = 8}, {at = 10, name = "big-biter", count = 60, spitters = 12}},
  },
  ["reversed-low-fuel"] = {
    length = 15,
    closed = {{site = 3, from = 3, to = 6}, {site = 2, from = 6, to = 9}, {site = 1, from = 9, to = 12}},
    fuel = {{from = 0, to = 15}},
    surge = {{site = 4, from = 9, to = 14}},
    patrols = {{at = 4, name = "medium-biter", count = 24}},
  },
}

shift.names = {"quarry-relay", "quarry-breakwater", "relay-breakwater", "staggered-reopen", "bank-a-outage",
               "bank-b-outage", "exchange-surge-assault", "reversed-low-fuel"}

local function within(windows, t)
  for _, window in ipairs(windows or {}) do
    if t >= window.from * MINUTE and t < window.to * MINUTE then return true end
  end
  return false
end

local function bay_pieces(surface, id)
  local site = shift.sites[id]
  local area = id == 4 and {{104, -313}, {119, -307}} or {{site.x - 14, -363}, {site.x - 7, -360}}
  local sinks, surge = {}, nil
  for _, arm in ipairs(surface.find_entities_filtered{type = "inserter", area = area}) do
    if not arm.operable then sinks[#sinks + 1] = arm end
  end
  local magazine
  if id == 4 then
    for _, arm in ipairs(surface.find_entities_filtered{type = "inserter", position = {116.5, -310.5}, radius = 0.4}) do
      if not arm.operable then surge = arm end
    end
  else
    magazine = surface.find_entities_filtered{type = "inserter", position = {site.x - 11.5, -361.5}, radius = 0.4}[1]
  end
  local pump = id ~= 4 and surface.find_entity("pump", {site.x - 5.5, -352}) or nil
  local stop = id ~= 4 and surface.find_entity("train-stop", {site.x, -363}) or nil
  return {sinks = sinks, surge = surge, magazine = magazine, pump = pump, stop = stop}
end

local function state()
  storage.crossdock_state = storage.crossdock_state or
    {closed = {}, surge = {}, stops = {}, bank_a = false, bank_b = false, fuel = false, sections = {}}
  return storage.crossdock_state
end

local function set_bay(surface, id)
  local st = state()
  local pieces = bay_pieces(surface, id)
  local open = not st.closed[id]
  for _, arm in ipairs(pieces.sinks) do
    arm.active = open and (not pieces.surge or arm.unit_number ~= pieces.surge.unit_number or st.surge[id] == true)
  end
  if pieces.magazine then
    local behavior = pieces.magazine.get_control_behavior()
    local condition = behavior.circuit_condition
    local site = shift.sites[id]
    condition.constant = (site.base + (st.surge[id] and site.extra or 0) - 1) * SWING + 12
    behavior.circuit_condition = condition
  end
  if pieces.pump then pieces.pump.active = open end
end

local function set_closed(surface, id, closed)
  local st = state()
  if (st.closed[id] or false) == closed then return end
  st.closed[id] = closed
  local stop = bay_pieces(surface, id).stop
  if stop then
    if closed then
      local entry = {limit = stop.trains_limit}
      local behavior = stop.get_control_behavior()
      if behavior and behavior.set_trains_limit then
        entry.signal = behavior.trains_limit_signal
        behavior.set_trains_limit = false
      end
      st.stops[id] = entry
      stop.trains_limit = 0
    else
      local entry = st.stops[id]
      stop.trains_limit = entry and entry.limit or 1
      if entry and entry.signal then
        local behavior = stop.get_or_create_control_behavior()
        behavior.trains_limit_signal = entry.signal
        behavior.set_trains_limit = true
      end
      st.stops[id] = nil
    end
  end
  set_bay(surface, id)
  game.print(shift.sites[id].name .. (closed and ": the receiving stop is closed for servicing." or ": the receiving stop is open again."))
end

local function set_surge(surface, id, surging)
  local st = state()
  if (st.surge[id] or false) == surging then return end
  st.surge[id] = surging
  set_bay(surface, id)
  game.print(shift.sites[id].name .. (surging and ": crews are drawing magazines at the surge rate." or ": crews are back to the normal draw."))
end

local function sections_of(surface, positions)
  local sections = {}
  for _, p in ipairs(positions) do
    local chest = surface.find_entity("requester-chest", p)
    if chest then
      for _, section in pairs(chest.get_logistic_sections().sections) do sections[#sections + 1] = section end
    end
  end
  return sections
end

local function set_logistics(surface, key, positions, isolated)
  local st = state()
  if (st[key] or false) == isolated then return end
  st[key] = isolated
  if isolated then
    st.sections[key] = {}
    for _, section in ipairs(sections_of(surface, positions)) do
      st.sections[key][#st.sections[key] + 1] = {section = section, active = section.active}
      section.active = false
    end
  else
    for _, entry in ipairs(st.sections[key] or {}) do
      if entry.section.valid then entry.section.active = entry.active end
    end
    st.sections[key] = nil
  end
end

local function set_bank_a(surface, isolated)
  local st = state()
  if (st.bank_a or false) == isolated then return end
  st.bank_a = isolated
  local switch = surface.find_entity("power-switch", bank_a)
  if not switch then return end
  if isolated then
    st.bank_a_before = switch.power_switch_state
    switch.power_switch_state = false
    game.print("Cross-dock: Bank A has been isolated.")
  else
    switch.power_switch_state = st.bank_a_before ~= false
    game.print("Cross-dock: Bank A is reconnected.")
  end
end

local function patrol(surface, wave)
  game.print("Breakwater: a biter patrol is landing on the south shore.")
  for i = 1, wave.count + (wave.spitters or 0) do
    local name = i <= wave.count and wave.name or "medium-spitter"
    local x = 314 + (i - 1) % 16
    local y = -333 + math.floor((i - 1) / 16) * 2
    local position = surface.find_non_colliding_position(name, {x, y}, 4, 0.5)
    if position then
      local unit = surface.create_entity{name = name, position = position, force = "enemy"}
      if unit then
        unit.commandable.set_command{
          type = defines.command.attack_area, destination = {321, -355}, radius = 12,
          distraction = defines.distraction.by_anything,
        }
      end
    end
  end
end

local function apply(run, t)
  local surface = game.surfaces[1]
  local roster = shift.rosters[run.roster]
  for id = 1, 3 do
    local closed = false
    for _, window in ipairs(roster.closed or {}) do
      if window.site == id and t >= window.from * MINUTE and t < window.to * MINUTE then closed = true end
    end
    set_closed(surface, id, closed)
  end
  for id = 1, 4 do
    local surging = false
    for _, window in ipairs(roster.surge or {}) do
      if window.site == id and t >= window.from * MINUTE and t < window.to * MINUTE then surging = true end
    end
    set_surge(surface, id, surging)
  end
  set_bank_a(surface, within(roster.bank_a, t))
  set_logistics(surface, "bank_b", bank_b, within(roster.bank_b, t))
  set_logistics(surface, "fuel", depot_fuel, within(roster.fuel, t))
  for i, wave in ipairs(roster.patrols or {}) do
    if t >= wave.at * MINUTE and not run.fired[i] then
      run.fired[i] = true
      patrol(surface, wave)
    end
  end
end

local function release()
  local surface = game.surfaces[1]
  for id = 1, 3 do set_closed(surface, id, false) end
  for id = 1, 4 do set_surge(surface, id, false) end
  set_bank_a(surface, false)
  set_logistics(surface, "bank_b", bank_b, false)
  set_logistics(surface, "fuel", depot_fuel, false)
end

function shift.start(name)
  local roster = assert(shift.rosters[name], name)
  release()
  storage.crossdock = {roster = name, epoch = game.tick, fired = {}}
  apply(storage.crossdock, 0)
  return roster.length * MINUTE
end

function shift.status()
  local run, st = storage.crossdock, state()
  local closed, surge = {}, {}
  for id = 1, 3 do closed[id] = st.closed[id] or false end
  for id = 1, 4 do surge[id] = st.surge[id] or false end
  return {
    running = run ~= nil and run.roster ~= "live", roster = run and run.roster,
    elapsed = run and game.tick - run.epoch or 0,
    length = run and shift.rosters[run.roster].length * MINUTE or 0,
    closed = closed, surge = surge, bank_a = st.bank_a or false, bank_b = st.bank_b or false, fuel = st.fuel or false,
  }
end

function shift.held_out() return shift.names end

function shift.tick(event)
  local run = storage.crossdock
  if not run then
    if not storage.crossdock_start then return end
    run = {roster = "live", epoch = storage.crossdock_start, fired = {}}
    storage.crossdock = run
  end
  local roster = shift.rosters[run.roster]
  local length = roster.length * MINUTE
  local t = event.tick - run.epoch
  if t >= length then
    if run.roster ~= "live" then
      release()
      storage.crossdock = nil
      game.print("Cross-dock: the crews have finished the shift.")
      return
    end
    run.epoch, run.fired = run.epoch + length, {}
    t = event.tick - run.epoch
  end
  apply(run, t)
end

return shift
