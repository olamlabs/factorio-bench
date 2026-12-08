local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0, visits = {}, seconds = {}, scans = {}, ore_belts = {}}
local s, f, stats

local function inside(p, area)
  return p.x >= area[1][1] and p.x <= area[2][1] and p.y >= area[1][2] and p.y <= area[2][2]
end

local function network(i)
  return s.find_logistic_network_by_position(spec.mines[i].shelf, f)
end

local function mine_at(p)
  for i, site in ipairs(spec.mines) do
    if inside(p, site.area) then return i end
  end
  local net = s.find_logistic_network_by_position(p, f)
  if not net then return nil end
  local closest, distance
  for i, site in ipairs(spec.mines) do
    local d = (p.x - site.shelf[1]) ^ 2 + (p.y - site.shelf[2]) ^ 2
    if net == network(i) and (not distance or d < distance) then closest, distance = i, d end
  end
  return closest
end

local function works()
  local out = {}
  for i, w in ipairs(spec.works) do
    out[i] = w[2] == "input" and stats.get_input_count(w[1]) or stats.get_output_count(w[1])
  end
  return out
end

local function mine_status(i)
  local site, net = spec.mines[i], network(i)
  local stock = {}
  for j, item in ipairs(spec.cargo) do stock[j] = net and net.get_item_count(item) or 0 end
  local radars, health = 0, 0
  for _, radar in ipairs(s.find_entities_filtered{force = f, type = "radar", area = site.area}) do
    if radar.energy > 0 and radar.electric_network_id then
      radars = radars + 1
      health = math.max(health, radar.health)
    end
  end
  return {
    stock = stock,
    radars = radars,
    radar_health = health,
    enemies = s.count_entities_filtered{force = "enemy", type = "unit", area = site.area},
  }
end

local function new_second()
  local d = {}
  for i = 1, #spec.mines do
    d[i] = {}
    for j = 1, #spec.cargo do d[i][j] = 0 end
  end
  return {d = d}
end

local function credit_visit(visit)
  for j = 1, #spec.cargo do
    local net = visit.arrival[j] - visit.last[j]
    if net > 0 then state.sec.d[visit.mine][j] = state.sec.d[visit.mine][j] + net end
  end
end

local function flush_visits()
  for tid, visit in pairs(state.visits) do
    credit_visit(visit)
    state.visits[tid] = nil
  end
end

local function observe_freight()
  local current = {}
  for _, t in ipairs(game.train_manager.get_trains{force = f, surface = s}) do
    if not t.manual_mode and t.station and t.speed == 0 then
      local mine = mine_at(t.station.position)
      if mine then
        local values = {}
        for j, item in ipairs(spec.cargo) do values[j] = t.get_item_count(item) end
        current[t.id] = {mine = mine, values = values}
      end
    end
  end
  for tid, visit in pairs(state.visits) do
    local row = current[tid]
    if not row or row.mine ~= visit.mine then
      credit_visit(visit)
      state.visits[tid] = nil
    end
  end
  for tid, row in pairs(current) do
    local visit = state.visits[tid]
    if visit then
      visit.last = row.values
    else
      state.visits[tid] = {mine = row.mine, arrival = row.values, last = row.values}
    end
  end
end

local cargo_names = {}
for _, item in ipairs(spec.cargo) do cargo_names[item] = true end

local function seed_ore_belts()
  local belts = s.find_entities_filtered{force = f, area = spec.belt_area, type = spec.belt_types}
  local by_id, outs, ins, has_ore = {}, {}, {}, {}
  for _, b in ipairs(belts) do
    by_id[b.unit_number] = b
    outs[b.unit_number], ins[b.unit_number] = {}, {}
    for li = 1, b.get_max_transport_line_index() do
      if b.get_transport_line(li).get_item_count("iron-ore") > 0 then has_ore[b.unit_number] = true end
    end
  end
  local function edge(a, b)
    if not (a and b and by_id[a.unit_number] and by_id[b.unit_number]) then return end
    outs[a.unit_number][#outs[a.unit_number] + 1] = b.unit_number
    ins[b.unit_number][#ins[b.unit_number] + 1] = a.unit_number
  end
  for _, b in ipairs(belts) do
    if b.type == "underground-belt" and b.belt_to_ground_type == "input" and b.neighbours then edge(b, b.neighbours) end
    for _, nxt in pairs(b.belt_neighbours.outputs) do edge(b, nxt) end
  end
  local function belt_at(target, pos)
    if target and by_id[target.unit_number] then return target end
    if not pos then return nil end
    local found = s.find_entities_filtered{force = f, position = pos, type = spec.belt_types, limit = 1}[1]
    return found and by_id[found.unit_number] and found or nil
  end
  local seeds = {}
  for id in pairs(has_ore) do seeds[id] = true end
  for _, arm in ipairs(s.find_entities_filtered{force = f, area = spec.belt_area, type = "inserter"}) do
    local pick_belt = belt_at(arm.pickup_target, arm.pickup_position)
    local drop = arm.drop_target
    if pick_belt and drop and drop.type == "furnace" then
      local rec, prev = drop.get_recipe(), drop.previous_recipe
      local src = drop.get_inventory(defines.inventory.furnace_source)
      if (rec and rec.name == "iron-plate") or (prev and prev.name.name == "iron-plate") or src.get_item_count("iron-ore") > 0 then
        seeds[pick_belt.unit_number] = true
      end
    end
  end
  local function walk(adj)
    local q, seen = {}, {}
    for id in pairs(seeds) do
      seen[id] = true
      q[#q + 1] = id
    end
    local head = 1
    while head <= #q do
      local id = q[head]
      head = head + 1
      local b = by_id[id]
      state.ore_belts[b.position.x .. "," .. b.position.y] = {b.position.x, b.position.y}
      for _, nxt in ipairs(adj[id]) do
        if not seen[nxt] then
          seen[nxt] = true
          q[#q + 1] = nxt
        end
      end
    end
  end
  walk(outs)
  walk(ins)
end

local function scan_belts(rel)
  local rows = {}
  for _, e in ipairs(s.find_entities_filtered{force = f, area = spec.belt_area, type = spec.belt_types}) do
    for li = 1, e.get_max_transport_line_index() do
      for _, c in ipairs(e.get_transport_line(li).get_contents()) do
        if c.name == "iron-ore" then
          state.ore_belts[e.position.x .. "," .. e.position.y] = {e.position.x, e.position.y}
        elseif cargo_names[c.name] then
          rows[#rows + 1] = {e.position.x, e.position.y, e.name, c.name, c.count}
        end
      end
    end
  end
  state.scans[#state.scans + 1] = {t = rel, rows = rows}
end

local function rolling_stock()
  local locos, engine_fuel = 0, 0
  for _, t in ipairs(game.train_manager.get_trains{force = f, surface = s}) do
    for _, dir in pairs(t.locomotives) do
      for _, loco in ipairs(dir) do
        locos = locos + 1
        engine_fuel = engine_fuel + loco.burner.inventory.get_item_count()
      end
    end
  end
  return locos, engine_fuel
end

local function begin()
  s, f = game.surfaces[1], game.forces.player
  stats = f.get_item_production_statistics(s)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions}
  state.world_hook = dst.has_world_hook("start_shift")
  if spec.require_world_hook or state.world_hook then
    state.inspect = dst.world_inspect(true)
    dst.stop_rehearsal(true)
    state.shift = dst.start_shift({}, true)
  else
    state.shift = remote.call("mine_shifts", "start")
  end
  state.base = works()
  state.sec = new_second()
  seed_ore_belts()
end

local function sample(rel)
  local w, base = works(), state.base
  for i = 1, #w do w[i] = w[i] - base[i] end
  local sec = state.sec
  sec.t = rel
  sec.w = w
  sec.m = {}
  for i = 1, #spec.mines do sec.m[i] = mine_status(i) end
  sec.locos, sec.engine_fuel = rolling_stock()
  state.seconds[#state.seconds + 1] = sec
  state.sec = new_second()
end

local function finish(rel)
  local ore_belts = {}
  for _, p in pairs(state.ore_belts) do ore_belts[#ore_belts + 1] = p end
  table.sort(ore_belts, function(a, b) return a[1] < b[1] or (a[1] == b[1] and a[2] < b[2]) end)
  dst.write_trace(input.world_id, {
    schema = "ore-cutover-trace-v1",
    init_tick = state.init_tick,
    ticks = state.n,
    last_rel = rel,
    inspect = state.inspect,
    world_hook = state.world_hook,
    shift = state.shift,
    actor = state.actor,
    seconds = state.seconds,
    belt_scans = state.scans,
    ore_belts = ore_belts,
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then begin() end
  local rel = game.tick - state.shift.started
  assert(rel == n - 1, "shift clock drifted from benchmark tick count")
  observe_freight()
  if n == input.ticks then flush_visits() end
  if (rel + 1) % spec.belt_scan_ticks == 0 then scan_belts(rel) end
  if (rel + 1) % 60 == 0 then sample(rel) end
  if n == input.ticks then finish(rel) end
end)
