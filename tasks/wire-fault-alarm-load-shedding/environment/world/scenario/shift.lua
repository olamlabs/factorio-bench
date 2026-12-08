
local world = require('world')
local profiles = require('profiles')

local shift = {}

local NOMINAL = {power = 100, ammo = 25, gears = 100}
local DEFAULT_HOLD = 60
local TAIL = 400
local SETTLE = 1500
local HOLD_STABLE = 3
local DEFAULT_K = 150
local DEPART = 1
local ACK_WIDTH = 20
local ACK_AT = 600

local function charge(f) return math.floor(f.bank.energy / 50000 + 0.5) end
local function heartbeat(f) return f.north.get_stopped_train() and 1 or 0 end

local function drive_power(f, target)
  local now = charge(f)
  if now == target then
    f.charge_switch.power_switch_state = false
    f.load_switch.power_switch_state = false
    return true
  end
  f.charge_switch.power_switch_state = now < target
  f.load_switch.power_switch_state = now > target
  return false
end

local CHESTS = {
  ammo = {chest = 'ammo', item = 'firearm-magazine', fine_in = 'ammo_in', fine_out = 'ammo_out', gate_in = 'ammo_gate_in', gate_out = 'ammo_gate_out'},
  gears = {chest = 'output', item = 'iron-gear-wheel', fine_in = 'gear_fine_in', fine_out = 'gear_fine_out',
    gate_in = 'gear_fine_gate_in', gate_out = 'gear_fine_gate_out',
    coarse_in = {'gear_in1', 'gear_in2'}, coarse_out = {'gear_out1', 'gear_out2'}, coarse_gate_in = 'gear_gate_in', coarse_gate_out = 'gear_gate_out'}
}
local COARSE = 8

local function held(inserter)
  local stack = inserter.held_stack
  return stack.valid_for_read and stack.count or 0
end

local function drive_chest(f, lane, target)
  local c = CHESTS[lane]
  local count = f[c.chest].get_item_count(c.item)
  local hand = held(f[c.fine_in])
  local transit, outgoing = 0, 0
  for _, key in ipairs(c.coarse_in or {}) do transit = transit + f[key].get_item_count() end
  for _, key in ipairs(c.coarse_out or {}) do outgoing = outgoing + f[key].get_item_count() end
  local pending = count + transit + hand
  world.set_gate(f[c.gate_in], pending < target)
  world.set_gate(f[c.gate_out], count > target)
  if c.coarse_in then
    world.set_gate(f[c.coarse_gate_in], target - pending >= COARSE)
    world.set_gate(f[c.coarse_gate_out], count - target >= COARSE)
  end
  return count == target and transit == 0 and hand == 0 and outgoing == 0
end

local function state_ack(f) return world.ack_on(f.ack_source) end

local function drive_train(f, t, elapsed, steps)
  local tick = game.tick
  local beat = heartbeat(f)
  local rose = beat > 0 and (t.beat or 0) <= 0
  local fell = (t.beat or 0) > 0 and beat <= 0
  t.beat = beat
  if t.holding == 'dwell' then
    if not t.released and tick >= t.release_at then
      world.set_hold(f.hold_source, false)
      t.released = tick
    end
    if t.released and fell then
      t.holding = false
      t.index = t.index + 1
    end
    return
  end
  if t.holding == 'gap' then
    if not t.released and tick >= t.release_at then
      f.north.trains_limit = nil
      t.released = tick
    end
    if t.released and beat > 0 then
      t.k = tick - t.released
      t.holding = false
      t.index = t.index + 1
    end
    return
  end
  local step = steps[t.index]
  if not step or elapsed < (step.at or 0) then return end
  if step.dwell and rose then
    world.set_hold(f.hold_source, true)
    t.holding = 'dwell'
    t.released = nil
    t.release_at = tick + step.dwell - DEPART
  elseif step.gap and fell then
    f.north.trains_limit = 0
    t.holding = 'gap'
    t.released = nil
    t.release_at = tick + step.gap - (t.k or DEFAULT_K)
  end
end

local function reset_lanes(f, s)
  local ready = true
  ready = drive_power(f, NOMINAL.power) and ready
  ready = drive_chest(f, 'ammo', NOMINAL.ammo) and ready
  ready = drive_chest(f, 'gears', NOMINAL.gears) and ready
  return ready
end

function shift.reset_fast()
  local f = storage.live
  f.charge_switch.power_switch_state = false
  f.load_switch.power_switch_state = false
  f.bank.energy = NOMINAL.power * 50000
  for _, g in ipairs{'ammo_gate_in', 'ammo_gate_out', 'gear_gate_in', 'gear_gate_out', 'gear_fine_gate_in', 'gear_fine_gate_out'} do
    world.set_gate(f[g], false)
  end
  for _, ins in ipairs{'ammo_in', 'ammo_out', 'gear_fine_in', 'gear_fine_out'} do
    if f[ins].held_stack.valid_for_read then f[ins].held_stack.clear() end
  end
  for _, ldr in ipairs{'gear_in1', 'gear_in2', 'gear_out1', 'gear_out2'} do
    for i = 1, f[ldr].get_max_transport_line_index() do f[ldr].get_transport_line(i).clear() end
  end
  f.ammo.clear_items_inside()
  f.ammo.insert{name = 'firearm-magazine', count = NOMINAL.ammo}
  f.output.clear_items_inside()
  f.output.insert{name = 'iron-gear-wheel', count = NOMINAL.gears}
  f.north.trains_limit = nil
  world.set_hold(f.hold_source, false)
  world.set_ack(f.ack_source, false)
  return {ok = true}
end

function shift.start(name, loop, fast_reset)
  assert(profiles[name], 'unknown profile ' .. tostring(name))
  local f = storage.live
  if fast_reset then
    shift.reset_fast()
    storage.shift = {name = name, loop = loop, phase = 'settle', since = game.tick, train = {index = 1}, lanes = {}}
  else
    f.north.trains_limit = nil
    world.set_hold(f.hold_source, false)
    world.set_ack(f.ack_source, false)
    storage.shift = {name = name, loop = loop, phase = 'reset', since = game.tick, train = {index = 1}, lanes = {}}
  end
end

function shift.tick(event_id)
  if storage.rehearsal_stopped then return end
  local f = storage.live
  local s = storage.shift
  if not s then return shift.start('drill', true) end
  local tick = game.tick
  if s.phase == 'reset' then
    local ready = reset_lanes(f, s)
    s.stable = ready and (s.stable or 0) + 1 or 0
    if s.stable >= HOLD_STABLE then
      s.phase = 'settle'
      s.since = tick
    end
  elseif s.phase == 'settle' then
    reset_lanes(f, s)
    local waited = tick - s.since
    local pulse = waited >= ACK_AT and waited < ACK_AT + ACK_WIDTH
    if pulse ~= state_ack(f) then world.set_ack(f.ack_source, pulse) end
    local beat = heartbeat(f)
    local rose = beat > 0 and (s.beat or 0) <= 0
    s.beat = beat
    if tick - s.since >= SETTLE and rose then
      s.phase = 'run'
      s.armed = tick
      s.train = {index = 1, k = s.train.k}
      for lane in pairs(NOMINAL) do s.lanes[lane] = {index = 1, rest_until = 0} end
    end
  elseif s.phase == 'run' then
    local profile = profiles[s.name]
    local elapsed = tick - s.armed
    local idle = true
    for lane in pairs(NOMINAL) do
      local state = s.lanes[lane]
      local steps = profile[lane] or {}
      local step = steps[state.index]
      if step and not state.active and elapsed >= math.max(step.at or 0, state.rest_until) then
        state.active = step.to
        state.stable = 0
      end
      local aim = state.active or state.rest or NOMINAL[lane]
      local reached
      if lane == 'power' then reached = drive_power(f, aim) else reached = drive_chest(f, lane, aim) end
      if state.active then
        state.stable = reached and state.stable + 1 or 0
        if state.stable >= HOLD_STABLE then
          state.rest = state.active
          state.rest_until = elapsed + (step.hold or DEFAULT_HOLD)
          state.active = nil
          state.index = state.index + 1
        end
      end
      if state.active or steps[state.index] or elapsed < state.rest_until then idle = false end
    end
    drive_train(f, s.train, elapsed, profile.train or {})
    if s.train.holding or (profile.train or {})[s.train.index] then idle = false end
    local pulse, last = false, 0
    for _, step in ipairs(profile.ack or {}) do
      pulse = pulse or (elapsed >= step.at and elapsed < step.at + ACK_WIDTH)
      last = math.max(last, step.at + ACK_WIDTH)
    end
    if pulse ~= state_ack(f) then world.set_ack(f.ack_source, pulse) end
    if elapsed < last then idle = false end
    s.idle_since = idle and (s.idle_since or tick) or nil
    local finished = idle and tick - s.idle_since >= (profile.tail or TAIL)
    script.raise_event(event_id, {profile = s.name, elapsed = elapsed, finished = finished})
    if finished then
      s.phase = 'done'
      if s.loop then shift.start(s.name, true) end
    end
  end
end

return shift
