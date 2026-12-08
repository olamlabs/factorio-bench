local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}

local function chest(position)
  local found = assert(game.surfaces[1].find_entity("steel-chest", position), "missing fixture chest")
  return found.get_inventory(defines.inventory.chest)
end

local function recipes()
  local out = {}
  for _, name in ipairs(spec.recipes) do
    local proto = assert(prototypes.recipe[name], "missing recipe " .. name)
    local row = {ingredients = {}, products = {}, energy = proto.energy}
    for _, i in pairs(proto.ingredients) do row.ingredients[i.name] = (row.ingredients[i.name] or 0) + i.amount end
    for _, p in pairs(proto.products) do row.products[p.name] = (row.products[p.name] or 0) + (p.amount or 0) end
    out[name] = row
  end
  return out
end

local function lineage(task)
  if not task then return nil end
  local edges = (remote.call("fuel-plant-audit", "read") or {}).successors or {}
  local uid = task.character_id
  while uid and edges[uid] do uid = edges[uid].uid end
  return uid
end

local function site(task)
  local surface = game.surfaces[1]
  local player = game.players[1]
  local character = player and player.character
  local out = {
    actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group, denied_actions = spec.denied_actions},
    character = character and character.valid and character.unit_number or nil,
    expected_character = lineage(task),
    controller = player and player.controller_type,
    copper_id = defines.wire_connector_id.pole_copper,
    fixtures = {}, entities = {}, tiles = {interior = {}, border = {}},
    robots = {["logistic-robot"] = 0, ["construction-robot"] = 0},
    orphans = {}, held = {},
  }
  for _, name in ipairs(spec.held_items) do out.held[name] = 0 end
  local function count(source)
    if source then for name, n in pairs(out.held) do out.held[name] = n + source.get_item_count(name) end end
  end
  local function stack(s)
    if s and s.valid_for_read and out.held[s.name] then out.held[s.name] = out.held[s.name] + s.count end
  end
  for _, p in pairs(game.players) do
    stack(p.cursor_stack)
    if not (p.character and p.character.valid) then count(p.get_main_inventory()) end
  end
  for _, s in pairs(game.surfaces) do
    for _, e in pairs(s.find_entities_filtered{}) do
      for i = 1, e.get_max_inventory_index() do count(e.get_inventory(i)) end
      if e.type == "inserter" then stack(e.held_stack) end
      if e.type == "item-entity" then stack(e.stack) end
      if e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" then
        for i = 1, e.get_max_transport_line_index() do count(e.get_transport_line(i)) end
      end
    end
  end
  local fixed = {}
  for _, f in ipairs(task and task.fixtures or spec.fixtures) do
    local e = surface.find_entity(f.name, f.position)
    local row = {name = f.name, x = f.position[1] or f.position.x, y = f.position[2] or f.position.y, found = e ~= nil}
    if e then
      fixed[e.unit_number] = true
      if f.id then row.same_id = e.unit_number == f.id end
      row.minable, row.destructible = e.minable, e.destructible
      row.deconstruct = e.to_be_deconstructed()
      row.health, row.max_health = e.health, e.max_health
      row.force = e.force.name
      row.network = e.electric_network_id
      row.wires = dst.wire_facts(e)
      if e.type == "container" then
        local inv = e.get_inventory(defines.inventory.chest)
        row.bar, row.slots = inv.get_bar(), #inv
        row.live_bar = remote.call("fuel-plant-audit", "dispatch_bar", e.unit_number)
      end
    end
    out.fixtures[#out.fixtures + 1] = row
  end
  local pad = spec.pad
  for x = pad[1] - 1, pad[3] do
    for y = pad[2] - 1, pad[4] do
      local zone = (x < pad[1] or x == pad[3] or y < pad[2] or y == pad[4]) and out.tiles.border or out.tiles.interior
      local name = surface.get_tile(x, y).name
      zone[name] = (zone[name] or 0) + 1
    end
  end
  local function record(e)
    if fixed[e.unit_number] then return end
    if e.type == "logistic-robot" or e.type == "construction-robot" then
      out.robots[e.type] = out.robots[e.type] + 1
      if e.type == "logistic-robot" then
        local homed = false
        for _, port in pairs(e.surface.find_entities_filtered{type = "roboport", force = "player"}) do
          homed = homed or port.logistic_network == e.logistic_network
        end
        if not homed then out.orphans[#out.orphans + 1] = e.surface.name .. ":" .. e.position.x .. "," .. e.position.y end
      end
      return
    end
    local box = e.bounding_box
    local row = {name = e.name, type = e.type, force = e.force.name, surface = e.surface.name, quality = e.quality and e.quality.name,
      box = {box.left_top.x, box.left_top.y, box.right_bottom.x, box.right_bottom.y}}
    if e.type == "electric-pole" or e.prototype.electric_energy_source_prototype then row.network = e.electric_network_id or false end
    if e.type == "assembling-machine" or e.type == "furnace" then
      local recipe = e.get_recipe()
      row.recipe = recipe and recipe.name or false
      local modules = e.get_module_inventory()
      row.modules = modules and modules.get_item_count() or 0
    end
    out.entities[#out.entities + 1] = row
  end
  for _, s in pairs(game.surfaces) do
    for _, e in pairs(s.find_entities_filtered{force = "player"}) do record(e) end
  end
  for _, e in pairs(surface.find_entities_filtered{area = {{pad[1], pad[2]}, {pad[3], pad[4]}}}) do
    if e.force.name ~= "player" then record(e) end
  end
  return out
end

local function dock(robot)
  local best, distance
  for _, port in pairs(robot.surface.find_entities_filtered{type = "roboport", force = robot.force}) do
    local d = (port.position.x - robot.position.x) ^ 2 + (port.position.y - robot.position.y) ^ 2
    local same = port.logistic_network == robot.logistic_network
    if not best or (same and not best.same) or (same == best.same and d < distance) then
      best, distance = {port = port, same = same}, d
    end
  end
  if not best then return end
  local inserted = best.port.get_inventory(defines.inventory.roboport_robot).insert{name = robot.name, count = 1}
  assert(inserted == 1, "roboport refused robot")
  robot.destroy()
end

local function cold_reset()
  local supply = game.surfaces[1].find_entity("electric-energy-interface", spec.source)
  if supply then
    local proto = prototypes.entity["electric-energy-interface"]
    supply.electric_buffer_size = proto.electric_energy_source_prototype.buffer_capacity
    supply.power_production = proto.get_max_energy_production()
  end
  for _, s in pairs(game.surfaces) do
    for _, e in pairs(s.find_entities_filtered{type = {"entity-ghost", "tile-ghost", "item-entity", "item-request-proxy", "character"}}) do e.destroy() end
    for _, e in pairs(s.find_entities_filtered{name = "deconstructible-tile-proxy"}) do s.get_tile(e.position).cancel_deconstruction(e.force) end
    for _, e in pairs(s.find_entities_filtered{type = {"logistic-robot", "construction-robot"}}) do dock(e) end
    for _, e in pairs(s.find_entities_filtered{force = "player"}) do
      if e.to_be_deconstructed() then e.cancel_deconstruction(e.force) end
      if e.to_be_upgraded() then e.cancel_upgrade(e.force) end
      local recipe, quality
      if e.type == "assembling-machine" then
        recipe, quality = e.get_recipe()
        if recipe then e.set_recipe(nil) end
      end
      if e.type == "roboport" then
        e.get_inventory(defines.inventory.roboport_material).clear()
      else
        e.clear_items_inside()
      end
      if e.type == "inserter" then e.held_stack.clear() end
      if e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" then
        for i = 1, e.get_max_transport_line_index() do e.get_transport_line(i).clear() end
      end
      if recipe then
        e.set_recipe(recipe, quality)
        e.crafting_progress = 0
        e.bonus_progress = 0
      end
      if e.electric_buffer_size then e.energy = e.electric_buffer_size end
    end
  end
end

local function production()
  return game.forces.player.get_item_production_statistics(game.surfaces[1])
end

local function begin()
  state.init_tick = state.init_tick or game.tick
  state.start_tick = game.tick
  local task = remote.call("fuel-plant-audit", "task")
  state.legacy = task == nil
  state.recipes = recipes()
  state.site = site(task)
  remote.call("fuel-plant-audit", "stop_rehearsal")
  cold_reset()
  local surface = game.surfaces[1]
  state.feeds = {}
  for item, pos in pairs(spec.feeds) do state.feeds[item] = chest(pos) end
  state.dispatch = {}
  for i, item in ipairs(spec.products) do
    local inv = chest(spec.dispatch[item])
    state.dispatch[i] = {item = item, inv = inv, owner = inv.entity_owner, last = 0, delivered = 0, foreign = 0}
  end
  state.hands = {}
  for _, e in pairs(surface.find_entities_filtered{type = "inserter", force = "player"}) do
    local target = surface.find_entity("steel-chest", e.pickup_position)
    for _, d in ipairs(state.dispatch) do
      if target == d.owner then state.hands[#state.hands + 1] = {entity = e, item = d.item, held = false} end
    end
  end
  state.machines = {}
  for _, e in pairs(surface.find_entities_filtered{type = {"assembling-machine", "furnace"}, force = "player"}) do
    local recipe = e.get_recipe()
    state.machines[#state.machines + 1] = {entity = e, recipe = recipe and recipe.name or false}
  end
  local stats = production()
  state.base = {}
  for _, item in ipairs(spec.counted) do state.base[item] = stats.get_input_count(item) end
  state.base_inputs = stats.input_counts
  state.u235_base_out = stats.get_output_count("uranium-235")
  state.commit = state.recipes[spec.enrichment].ingredients["uranium-235"]
  state.events = {withdrawals = {}, contamination = {}, holds = {}, recipes = {}}
  state.minutes, state.rollups, state.u_min = {}, {}, nil
end

local function sample(n)
  local events = state.events
  for _, d in ipairs(state.dispatch) do
    local count = d.inv.get_item_count(d.item)
    if count > d.last then d.delivered = d.delivered + count - d.last end
    if count < d.last then events.withdrawals[#events.withdrawals + 1] = {n, d.item, d.last - count} end
    d.last = count
    local foreign = d.inv.get_item_count() - count
    if foreign ~= d.foreign then
      events.contamination[#events.contamination + 1] = {n, d.item, foreign}
      d.foreign = foreign
    end
  end
  for _, h in ipairs(state.hands) do
    local held = h.entity.held_stack.valid_for_read
    if held and not h.held then events.holds[#events.holds + 1] = {n, h.item, h.entity.held_stack.name} end
    h.held = held
  end
  local committed = 0
  for _, m in ipairs(state.machines) do
    local e = m.entity
    local recipe = e.get_recipe()
    local name = recipe and recipe.name or false
    if name ~= m.recipe then
      events.recipes[#events.recipes + 1] = {n, e.name, name}
      m.recipe = name
    end
    if name == spec.enrichment and e.is_crafting() then committed = committed + state.commit end
  end
  local stats = production()
  local u = spec.seed + stats.get_input_count("uranium-235") - state.base["uranium-235"]
    - (stats.get_output_count("uranium-235") - state.u235_base_out) + committed
  if state.u_min == nil or u < state.u_min then state.u_min = u end
end

local function flush()
  local stats = production()
  local p = {}
  for i, item in ipairs(spec.counted) do p[i] = stats.get_input_count(item) - state.base[item] end
  state.rollups[#state.rollups + 1] = {d = {state.dispatch[1].delivered, state.dispatch[2].delivered}, p = p, u = state.u_min}
  state.u_min = nil
end

local function step(minute)
  local plan = spec.plan[minute + 1]
  local row = {inserted = {}}
  for _, d in ipairs(state.dispatch) do
    if d.inv.get_bar() ~= 1 and d.last > 0 then
      d.inv.remove{name = d.item, count = d.last}
      d.last = d.inv.get_item_count(d.item)
    end
  end
  if minute == 0 then
    row.seed = state.feeds["uranium-235"].insert{name = "uranium-235", count = spec.seed}
  end
  for _, s in ipairs(plan.supply) do
    local item, count = s[1], s[2]
    row.inserted[item] = count > 0 and state.feeds[item].insert{name = item, count = count} or 0
  end
  for _, d in ipairs(state.dispatch) do
    if plan.close == d.item then d.inv.set_bar(1) end
    if plan.open == d.item then d.inv.set_bar() end
  end
  state.minutes[minute + 1] = row
end

local function finish(n)
  local inputs = production().input_counts
  local produced = {}
  for item, count in pairs(inputs) do
    local delta = count - (state.base_inputs[item] or 0)
    if delta ~= 0 then produced[item] = delta end
  end
  dst.write_trace(input.world_id, {
    schema = "kovarex-plant-trace-v1",
    init_tick = state.init_tick,
    start_tick = state.start_tick,
    ticks = n,
    legacy = state.legacy,
    recipes = state.recipes,
    site = state.site,
    minutes = state.minutes,
    rollups = state.rollups,
    events = state.events,
    produced = produced,
    schedule = {case = spec.case, minutes = spec.minutes, seed = spec.case_seed, catalyst = spec.seed},
  }, input.source_sha256)
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    begin()
    return
  end
  sample(n)
  local offset = n - 2
  if offset % 3600 == 0 and offset < 3600 * spec.minutes then step(offset / 3600) end
  if offset % 60 == 0 then flush() end
  if n == input.ticks then finish(n) end
end)
