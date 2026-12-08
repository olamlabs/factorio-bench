local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, missing = {}}

local function find(name, pos)
  local e = game.surfaces[1].find_entity(name, pos)
  if not e then state.missing[#state.missing + 1] = name .. "@" .. pos[1] .. "," .. pos[2] end
  return e
end

local function counters()
  local stats = game.forces.player.get_item_production_statistics(game.surfaces[1])
  local out = {}
  for i, c in ipairs(spec.counters) do
    local value = c.flow == "produced" and stats.get_input_count(c.item) or stats.get_output_count(c.item)
    out[i] = value - (state.base and state.base[i] or 0)
  end
  return out
end

local function stock(bay)
  local total = 0
  for _, chest in ipairs(bay.chests) do total = total + chest.get_item_count(spec.item) end
  return total
end

local function enabled_loaders(bay)
  local count = 0
  for _, b in ipairs(bay.behaviors) do
    if not (b and b.disabled) then count = count + 1 end
  end
  return count
end

local function loader_facts(e, b)
  local c = b and b.circuit_condition
  return {
    x = e.position.x, y = e.position.y, direction = e.direction,
    minable = e.minable, destructible = e.destructible, rotatable = e.rotatable, operable = e.operable,
    wires = dst.wire_facts(e),
    enable = b and b.circuit_enable_disable or false, read_hand = b and b.circuit_read_hand_contents or false,
    condition = c and {c.first_signal and c.first_signal.name or "", c.comparator or "", c.second_signal and c.second_signal.name or "", c.constant or 0} or {},
  }
end

local function export_actions()
  local out = {}
  for _, name in ipairs(spec.export_actions or {}) do
    local action = assert(defines.input_action[name], "unknown input action " .. name)
    local allowed = {}
    for _, group in pairs(game.permissions.groups) do
      if group.allows_action(action) then allowed[#allowed + 1] = group.name end
    end
    out[name] = allowed
  end
  return out
end

local function switch_facts(e, behavior)
  local signals = {}
  for _, section in pairs(behavior.sections) do
    for _, f in pairs(section.filters) do
      signals[#signals + 1] = {f.value and f.value.name or "", f.min or 0}
    end
  end
  return {x = e.position.x, y = e.position.y, wires = dst.wire_facts(e), signals = signals}
end

local function schedule_problem()
  local dispatch = remote.interfaces.dispatch
  if not (dispatch and dispatch.begin) then return "world has no remote dispatch.begin hook" end
  if dispatch.permutations then
    for _, name in pairs(remote.call("dispatch", "permutations")) do
      if name == spec.permutation then return nil end
    end
    return "world dispatch has no permutation " .. spec.permutation
  end
  return nil
end

local function collect_bays()
  local bays, fixtures = {}, {}
  for _, b in ipairs(spec.bays) do
    local switch = find("constant-combinator", b.switch)
    local bay = {name = b.name, chests = {}, behaviors = {}}
    local loaders, chests = {}, {}
    for _, p in ipairs(b.loaders) do
      local e = find("bulk-inserter", p)
      if e then
        local behavior = e.get_control_behavior()
        bay.behaviors[#bay.behaviors + 1] = behavior or false
        loaders[#loaders + 1] = loader_facts(e, behavior)
      end
    end
    for _, p in ipairs(b.chests) do
      local chest = find(spec.chest, p)
      if chest then
        bay.chests[#bay.chests + 1] = chest
        local inv = chest.get_inventory(defines.inventory.chest)
        chests[#chests + 1] = {
          x = chest.position.x, y = chest.position.y, wires = dst.wire_facts(chest),
          bar = inv and inv.get_bar() or 0,
          minable = chest.minable, destructible = chest.destructible, operable = chest.operable, rotatable = chest.rotatable,
        }
      end
    end
    if switch then
      bay.behavior = switch.get_or_create_control_behavior()
      fixtures[b.name] = {switch = switch_facts(switch, bay.behavior), loaders = loaders, chests = chests}
    end
    bays[#bays + 1] = bay
  end
  return bays, fixtures
end

local function begin()
  state.actor = dst.actor_audit{expected_seats = spec.expected_seats, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.export_actions = export_actions()
  state.recipes = {}
  for _, name in ipairs(spec.locked_recipes) do state.recipes[name] = game.forces.player.recipes[name].enabled end
  state.edges, state.gates, state.deliveries, state.seconds = {}, {}, {}, {}
  state.problem = schedule_problem()
  if state.problem then return end
  state.bays, state.fixtures = collect_bays()
  if #state.missing > 0 then
    state.problem = "missing bay fixtures: " .. table.concat(state.missing, " ")
    return
  end
  state.begin_tick = remote.call("dispatch", "begin", spec.permutation)
  for _, bay in ipairs(state.bays) do
    bay.open = bay.behavior.enabled
    bay.enabled = enabled_loaders(bay)
    bay.stock = stock(bay)
    state.edges[#state.edges + 1] = {0, bay.name, bay.open}
    state.gates[#state.gates + 1] = {0, bay.name, bay.enabled}
    state.fixtures[bay.name].stock = bay.stock
  end
  state.base = counters()
end

local function step(r)
  for _, bay in ipairs(state.bays) do
    local open = bay.behavior.enabled
    if open ~= bay.open then
      bay.open = open
      state.edges[#state.edges + 1] = {r, bay.name, open}
    end
    local enabled = enabled_loaders(bay)
    if enabled ~= bay.enabled then
      bay.enabled = enabled
      state.gates[#state.gates + 1] = {r, bay.name, enabled}
    end
    local now = stock(bay)
    if now ~= bay.stock then
      state.deliveries[#state.deliveries + 1] = {r, bay.name, now - bay.stock}
      bay.stock = now
    end
  end
  if r % 60 == 0 then
    local sec = {r = r, counters = counters(), stock = {}, open = {}}
    for _, bay in ipairs(state.bays) do
      sec.stock[bay.name] = bay.stock
      sec.open[bay.name] = bay.open
    end
    state.seconds[#state.seconds + 1] = sec
  end
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  state.n = state.n + 1
  if state.n == 1 then
    begin()
    return
  end
  local r = state.begin_tick and game.tick - state.begin_tick or state.n - 1
  if not state.problem then step(r) end
  if state.n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = "chemical-science-trace-v1",
      init_tick = state.init_tick,
      begin_tick = state.begin_tick,
      last_r = r,
      permutation = spec.permutation,
      incompatible = state.problem,
      actor = state.actor,
      export_actions = state.export_actions,
      recipes = state.recipes,
      fixtures = state.fixtures,
      counter_names = spec.counters,
      edges = state.edges,
      gates = state.gates,
      deliveries = state.deliveries,
      rollups_1hz = state.seconds,
    }, input.source_sha256)
  end
end)
