local dst = require("dst_lib")
local input = dst.read_input()
local spec = input.world.spec
local state = {n = 0}

local function counters(surface, force)
  local items = force.get_item_production_statistics(surface)
  local kills = force.get_kill_count_statistics(surface)
  local out = {produced = {}, consumed = {}, losses = {}, kills = 0}
  for _, name in ipairs(spec.produced) do out.produced[name] = items.get_input_count(name) end
  for _, name in ipairs(spec.consumed) do out.consumed[name] = items.get_output_count(name) end
  for name, count in pairs(kills.output_counts) do
    local proto = prototypes.entity[name]
    local kind = proto and proto.type or name
    out.losses[kind] = (out.losses[kind] or 0) + count
  end
  for _, count in pairs(kills.input_counts) do out.kills = out.kills + count end
  return out
end

local function proximity(surface, force)
  local hits, closest = {}, nil
  for _, unit in pairs(surface.find_entities_filtered{force = "enemy", type = "unit"}) do
    local pos = unit.position
    if surface.count_entities_filtered{force = force, type = spec.production_types, position = pos,
        radius = spec.proximity_radius, limit = 1} > 0 then
      hits[#hits + 1] = unit.unit_number
    end
    for _, machine in pairs(surface.find_entities_filtered{force = force, type = spec.production_types,
        position = pos, radius = spec.approach_radius}) do
      local box = machine.bounding_box
      local dx = math.max(box.left_top.x - pos.x, 0, pos.x - box.right_bottom.x)
      local dy = math.max(box.left_top.y - pos.y, 0, pos.y - box.right_bottom.y)
      local d = math.sqrt(dx * dx + dy * dy)
      if closest == nil or d < closest then closest = d end
    end
  end
  table.sort(hits)
  return hits, closest
end

local function apron(surface)
  local ids = {}
  for _, unit in pairs(surface.find_entities_filtered{force = "enemy", type = "unit", area = spec.apron}) do
    ids[#ids + 1] = unit.unit_number
  end
  table.sort(ids)
  return ids
end

local function repair_service(surface, force)
  local damaged, supplied, stock = 0, 0, {}
  for _, asset in pairs(surface.find_entities_filtered{force = force, type = spec.defense_types}) do
    if asset.get_health_ratio() < 1 and surface.count_entities_filtered{force = "enemy", type = "unit",
        position = asset.position, radius = spec.service_radius, limit = 1} > 0 then
      damaged = damaged + 1
      for _, network in pairs(surface.find_logistic_networks_by_construction_area(asset.position, force)) do
        local id = network.network_id
        if stock[id] == nil then
          stock[id] = false
          if network.all_construction_robots > 0 then
            stock[id] = network.get_item_count("repair-pack") > 0
            for _, cell in pairs(network.cells) do
              if stock[id] then break end
              local port = cell.owner
              if port.type == "roboport" then
                stock[id] = port.get_inventory(defines.inventory.roboport_material).get_item_count("repair-pack") > 0
              end
            end
          end
        end
        if stock[id] then
          supplied = supplied + 1
          break
        end
      end
    end
  end
  return damaged, supplied
end

local function begin()
  local hooked = dst.has_world_hook("stop_rehearsal")
  if spec.require_world_hook or hooked then
    dst.stop_rehearsal(true)
    dst.start_shift({}, true)
  end
  state.world_hook = hooked
  state.inspect = dst.world_inspect(false)
  state.actor = dst.actor_audit{expected_seats = 1, permission_group = spec.permission_group,
    denied_actions = spec.denied_actions}
  state.approach, state.defense, state.proximity_samples = {}, {}, 0
end

local function sample(elapsed)
  local surface, force = game.surfaces[1], game.forces.player
  local hits, closest = proximity(surface, force)
  state.proximity_samples = state.proximity_samples + 1
  if closest ~= nil or #hits > 0 then
    state.approach[#state.approach + 1] = {elapsed = elapsed, closest = closest, hits = hits}
  end
  if elapsed % spec.defense_every == 0 then
    local damaged, supplied = repair_service(surface, force)
    state.defense[#state.defense + 1] = {elapsed = elapsed, tick = game.tick, counters = counters(surface, force),
      apron = apron(surface), damaged = damaged, supplied = supplied}
  end
end

script.on_init(function()
  state.init_tick = game.tick
end)

script.on_event(defines.events.on_tick, function()
  local n = state.n + 1
  state.n = n
  if n == 1 then
    state.first_tick = game.tick
    begin()
  end
  local elapsed = n - 1
  if elapsed % spec.proximity_every == 0 then sample(elapsed) end
  if n == input.ticks then
    dst.write_trace(input.world_id, {
      schema = spec.schema,
      init_tick = state.init_tick,
      first_tick = state.first_tick,
      ticks = n,
      world_hook = state.world_hook,
      inspect = state.inspect,
      actor = state.actor,
      proximity_samples = state.proximity_samples,
      approach = state.approach,
      defense = state.defense,
    }, input.source_sha256)
  end
end)
