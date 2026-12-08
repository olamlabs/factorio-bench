local dst = require("dst_lib")
local input = dst.read_input()
local world = input.world
local state

local function listed(names, wanted)
  for _, name in pairs(names or {}) do
    if name == wanted then return true end
  end
  return false
end

local function fixture(surface, name, position)
  local entity = surface.find_entity(name, position)
  assert(entity, "missing " .. name .. " on " .. surface.name)
  return entity
end

local function sealed(name)
  local found = game.surfaces[1].find_entities_filtered{name = name}
  local out = {}
  for _, entity in pairs(found) do
    if not entity.minable then out[#out + 1] = entity end
  end
  assert(#out == 1, "expected one fixture " .. name .. ", found " .. #out)
  return out[1].position
end

local function denied_allowed()
  local out = {}
  for _, group in pairs(game.permissions.groups) do
    for _, name in ipairs(world.denied_actions) do
      local action = assert(defines.input_action[name], "unknown input action " .. name)
      if group.allows_action(action) then out[#out + 1] = group.name .. ":" .. name end
    end
  end
  return out
end

local function board_signals(board)
  local out = {}
  local section = board.get_control_behavior().get_section(1)
  for _, slot in pairs(section.filters) do
    out[slot.value.name] = slot.min
  end
  return out
end

local function sample()
  local result = remote.call("tightspot", "result")
  local samples = state.trace.samples
  samples[#samples + 1] = {
    offset = game.tick - state.start_tick,
    income = result.income,
    sold = result.sold,
    board = board_signals(state.board),
    dock = state.dock.get_inventory(defines.inventory.chest).get_contents(),
  }
end

local function start()
  assert(remote.call("tightspot", "start", world.schedule), "tightspot.start refused " .. world.schedule)
  local sim = assert(game.surfaces.sim, "tightspot.start made no sim surface")
  local trace = state.trace
  state.board = fixture(sim, "constant-combinator", trace.fixtures.board)
  state.dock = fixture(sim, "wooden-chest", trace.fixtures.dock)
  state.start_tick = game.tick
  trace.start_tick = game.tick
  trace.started = true
  trace.start_result = remote.call("tightspot", "result")
  sample()
end

local function finish()
  state.done = true
  state.trace.result = remote.call("tightspot", "result")
  dst.write_trace(input.world_id, state.trace, input.source_sha256)
end

script.on_init(function()
  local audit = remote.call("tightspot", "audit")
  local schedules = remote.call("tightspot", "schedules")
  local runnable = audit.original_character == true and listed(schedules, world.schedule)
  if runnable then remote.call("tightspot", "reset") end
  state = {
    init_tick = game.tick,
    runnable = runnable,
    trace = {
      schedule = world.schedule,
      init_tick = game.tick,
      started = false,
      handoff = {
        world_audit = audit,
        actor_audit = dst.actor_audit{expected_seats = 1, permission_group = "Default"},
        denied_allowed = denied_allowed(),
        schedules = schedules,
      },
      samples = {},
    },
  }
  if runnable then
    state.trace.fixtures = {
      board = sealed("constant-combinator"),
      dock = sealed("wooden-chest"),
    }
  end
end)

script.on_event(defines.events.on_tick, function(event)
  if state.done then return end
  local offset = event.tick - state.init_tick
  if not state.runnable then
    if offset >= world.start_offset then finish() end
    return
  end
  if not state.start_tick then
    if offset >= world.start_offset then start() end
    return
  end
  local shift = event.tick - state.start_tick
  if shift > 1 and shift % world.pickup_ticks == 1 then sample() end
  if shift >= world.shift_ticks + 1 then
    finish()
  elseif offset >= input.ticks then
    dst.write_incomplete_trace(input.world_id, "tick budget exhausted before the shift finished", state.trace, input.source_sha256)
    state.done = true
  end
end)
