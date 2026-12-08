local config = require("config")
local undergrounds = { "express-underground-belt", "fast-underground-belt", "underground-belt" }
local allowed = { ["transport-belt"] = true, ["fast-transport-belt"] = true, ["express-transport-belt"] = true, ["underground-belt"] = true, ["fast-underground-belt"] = true, ["express-underground-belt"] = true }
local trials = {
  { "iron-plate", "copper-plate", "coal" },
  { "iron-gear-wheel", "steel-plate", "electronic-circuit" },
  { "stone-brick", "plastic-bar", "sulfur" }
}
local warmup = 2700
local measure = 1200
local supplies = { ["transport-belt"] = 48, ["fast-transport-belt"] = 48, ["express-transport-belt"] = 48, ["underground-belt"] = 32, ["fast-underground-belt"] = 32, ["express-underground-belt"] = 32, ["construction-robot"] = 80 }
local denied = { "import_blueprint_string","export_blueprint","alternative_copy","select_blueprint_entities","alt_select_blueprint_entities","open_item", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record", "delete_blueprint_library", "add_permission_group", "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "cheat", "craft" }
local permitted = { "copy", "activate_paste", "setup_blueprint", "setup_single_blueprint_record" }

local function prepare_player(player)
  player.admin = false
  player.cheat_mode = false
  local group = game.permissions.get_group("weave-character") or game.permissions.create_group("weave-character")
  for _, existing in pairs(game.permissions.groups) do
    for _, action in ipairs(denied) do existing.set_allows_action(defines.input_action[action], false) end
    for _, action in ipairs(permitted) do existing.set_allows_action(defines.input_action[action], true) end
  end
  player.permission_group = group
  if player.index ~= 1 then player.set_controller({ type = defines.controllers.spectator }) return end
  if storage.character then return end
  player.teleport({ 33, 3.5 }, game.surfaces[1])
  if not player.character then player.create_character() end
  player.clear_items_inside()
  local armor = player.get_inventory(defines.inventory.character_armor)
  armor[1].set_stack({ name = "power-armor-mk2", count = 1 })
  for _, equipment in ipairs({ { "fission-reactor-equipment", 0, 0 }, { "fission-reactor-equipment", 4, 0 }, { "personal-roboport-mk2-equipment", 0, 4 }, { "personal-roboport-mk2-equipment", 2, 4 }, { "personal-roboport-mk2-equipment", 4, 4 }, { "personal-roboport-mk2-equipment", 6, 4 }, { "battery-mk2-equipment", 8, 0 }, { "battery-mk2-equipment", 9, 0 } }) do
    local placed = armor[1].grid.put({ name = equipment[1], position = { equipment[2], equipment[3] } })
    placed.energy = placed.max_energy
  end
  for name, count in pairs(supplies) do assert(player.insert({ name = name, count = count }) == count) end
  for index, name in ipairs({ "transport-belt", "fast-transport-belt", "express-transport-belt", "underground-belt", "fast-underground-belt", "express-underground-belt" }) do player.set_quick_bar_slot(index, name) end
  player.set_active_quick_bar_page(1, 1)
  player.set_active_quick_bar_page(2, 2)
  player.character.allow_dispatching_robots = true
  player.zoom = 0.5
  storage.character = player.character
  storage.character_unit = player.character.unit_number
end

local function endpoint(index, output)
  return { (output and config.span + 4 - index or index - 3) + 0.5, 0.5 }
end

local function pad(index, output)
  local entity = game.surfaces[1].find_entity(undergrounds[index], endpoint(index, output))
  if entity and entity.belt_to_ground_type == (output and "output" or "input") then return entity end
end

local function signature()
  local entries = {}
  for _, entity in pairs(game.surfaces[1].find_entities()) do
    if allowed[entity.name] then
      entries[#entries + 1] = entity.name .. ":" .. entity.position.x .. ":" .. entity.position.y .. ":" .. entity.direction .. ":" .. (entity.type == "underground-belt" and entity.belt_to_ground_type or "belt")
    end
  end
  table.sort(entries)
  return table.concat(entries, "|")
end

local function legal(allow_logged_off, ignored_types)
  local player = game.players[1]
  local character = player and player.character
  local logged_off = allow_logged_off and storage.probe.initial_legal and player and not player.connected and not character
  local position = player and player.position
  local ignored = ignored_types or (storage.probe and storage.probe.ignored_types)
  local counts = {}
  local main_inv = player and player.get_main_inventory()
  local trash_inv = player and player.get_inventory(defines.inventory.character_trash)
  for name in pairs(supplies) do
    counts[name] = (main_inv and main_inv.get_item_count(name) or 0) + (trash_inv and trash_inv.get_item_count(name) or 0)
    if player and player.cursor_stack and player.cursor_stack.valid_for_read and player.cursor_stack.name == name then counts[name] = counts[name] + player.cursor_stack.count end
  end
  for _, surface in pairs(game.surfaces) do if surface.index ~= 1 then return false end end
  for _, anchor in pairs(storage.anchors) do
    if not anchor.entity.valid or anchor.entity.name ~= "stone-wall" or anchor.entity.position.x ~= anchor.x or anchor.entity.position.y ~= anchor.y or anchor.entity.force ~= game.forces.player or anchor.entity.health ~= anchor.health then return false end
  end
  for _, tile in pairs(storage.tiles) do
    if game.surfaces[1].get_tile(tile.x, tile.y).name ~= tile.name then return false end
  end
  for _, entity in pairs(game.surfaces[1].find_entities()) do
    local anchor = false
    for _, fixed in pairs(storage.anchors) do if entity == fixed.entity then anchor = true end end
    if character and entity == character then
      if entity.force ~= game.forces.player then return false end
    elseif entity.name == "item-on-ground" and entity.type == "item-entity" then
      local stack = entity.stack
      if stack.valid_for_read and counts[stack.name] then counts[stack.name] = counts[stack.name] + stack.count end
    elseif entity.type == "construction-robot" then
      local cell = character and character.logistic_cell
      local owned = logged_off and storage.probe.robot_units[entity.unit_number] or cell and entity.logistic_network == cell.logistic_network
      if entity.name ~= "construction-robot" or entity.force ~= game.forces.player or not owned then return false end
      if not position or (entity.position.x - position.x)^2 + (entity.position.y - position.y)^2 > 41^2 then return false end
      counts["construction-robot"] = counts["construction-robot"] + 1
      for name in pairs(supplies) do counts[name] = counts[name] + entity.get_inventory(defines.inventory.robot_cargo).get_item_count(name) end
    elseif not anchor and not (ignored and ignored[entity.type]) and not ((entity.type == "entity-ghost" or entity.type == "tile-ghost" or (entity.name == "deconstructible-tile-proxy" and entity.type == "deconstructible-tile-proxy")) and entity.force == game.forces.player) then
      if not allowed[entity.name] or entity.force ~= game.forces.player or entity.direction ~= defines.direction.east then return false end
      if entity.position.y ~= 0.5 or entity.position.x < -1.5 or entity.position.x > config.span + 3.5 then return false end
      counts[entity.name] = counts[entity.name] + 1
      local control = entity.get_control_behavior()
      if control and (control.circuit_enable_disable or control.connect_to_logistic_network) then return false end
      for index = 1, 3 do
        for _, output in ipairs({ false, true }) do
          if entity.position.x == endpoint(index, output)[1] and entity ~= pad(index, output) then return false end
        end
      end
    end
  end
  for name, limit in pairs(supplies) do if counts[name] > limit then return false end end
  return true
end

local function connected(index)
  local source = pad(index, false)
  local target = pad(index, true)
  if not source or not target then return false end
  local pending = { source }
  local seen = {}
  while #pending > 0 do
    local entity = table.remove(pending)
    if entity == target then return true end
    if not seen[entity.unit_number] and (entity.type ~= "underground-belt" or entity.name == undergrounds[index]) then
      seen[entity.unit_number] = true
      for _, next_entity in pairs(entity.belt_neighbours.outputs) do pending[#pending + 1] = next_entity end
      if entity.type == "underground-belt" and entity.belt_to_ground_type == "input" and entity.neighbours then pending[#pending + 1] = entity.neighbours end
    end
  end
  return false
end

local function clear()
  for _, entity in pairs(game.surfaces[1].find_entities()) do if allowed[entity.name] then entity.clear_items_inside() end end
end

local function finish()
  local streams = 0
  for index = 1, 3 do if storage.probe.passed[index] and connected(index) then streams = streams + 1 end end
  local pieces = game.surfaces[1].count_entities_filtered({ type = "underground-belt" })
  local reward = 0
  if storage.probe.initial_legal and legal(true) and storage.probe.signature == signature() then
    if streams == 2 then reward = 0.25 end
    if streams == 3 then reward = pieces <= config.top_budget and 1 or pieces <= config.mid_budget and 0.75 or 0.5 end
  end
  storage.probe.active = false
  storage.probe.complete = true
  storage.probe.result = { reward = reward, streams = streams, underground_pieces = pieces, top_budget = config.top_budget, mid_budget = config.mid_budget, phases = storage.probe.records, submission = storage.probe.signature }
  local player = game.players[1]
  storage.probe.result.runtime = { mods = script.active_mods, controller = player and player.controller_type, admin = player and player.admin, cheat_mode = player and player.cheat_mode, ghosts = game.surfaces[1].count_entities_filtered({ type = "entity-ghost" }), robots = game.surfaces[1].count_entities_filtered({ type = "construction-robot" }), inventory = player and player.get_main_inventory() and player.get_main_inventory().get_contents() or {}, initial_legal = storage.probe.initial_legal, agent_final = storage.probe.agent_final, logged_off = player and not player.connected }
  helpers.write_file("weave-probes.json", helpers.table_to_json(storage.probe.result))
  game.tick_paused = true
end

script.on_init(function()
  local surface = game.surfaces[1]
  surface.map_gen_settings = { width = 192, height = 96, water = 0, cliff_settings = { cliff_elevation_0 = 1024, cliff_elevation_interval = 0 }, autoplace_settings = { entity = { treat_missing_as_default = false, settings = {} }, decorative = { treat_missing_as_default = false, settings = {} } } }
  surface.request_to_generate_chunks({ 0, 0 }, 5)
  surface.force_generate_chunk_requests()
  for _, entity in pairs(surface.find_entities()) do entity.destroy() end
  surface.always_day = true
  surface.freeze_daytime = true
  surface.peaceful_mode = true
  local tiles = {}
  for x = -96, 95 do
    for y = -48, 47 do
      local row = y == 0 and ((x >= -2 and x <= config.span + 3) or x == -4 or x == config.span + 5)
      local platform = x >= 30 and x <= 35 and y >= 2 and y <= 5
      tiles[#tiles + 1] = { name = (row or platform) and "refined-concrete" or "deepwater", position = { x, y } }
    end
  end
  surface.set_tiles(tiles)
  storage.tiles = {}
  for x = -96, 95 do
    for y = -48, 47 do storage.tiles[#storage.tiles + 1] = { x = x, y = y, name = surface.get_tile(x, y).name } end
  end
  storage.anchors = {}
  for _, x in ipairs({ -4, config.span + 5 }) do
    local entity = surface.create_entity({ name = "stone-wall", position = { x + 0.5, 0.5 }, force = "player" })
    entity.minable = false
    entity.destructible = false
    storage.anchors[#storage.anchors + 1] = { entity = entity, x = entity.position.x, y = entity.position.y, health = entity.health }
  end
  rendering.draw_rectangle({ surface = surface, left_top = { 1, 0 }, right_bottom = { config.span + 1, 1 }, color = { 0.2, 0.9, 1 }, width = 2 })
  rendering.draw_text({ text = config.span .. "-tile weave", surface = surface, target = { (config.span + 2) / 2, -6 }, color = { 1, 1, 1 }, alignment = "center", scale = 2 })
  for index, label in ipairs({ "BLUE", "RED", "YELLOW" }) do
    local source = endpoint(index, false)
    local target = endpoint(index, true)
    rendering.draw_text({ text = label .. " IN", surface = surface, target = { source[1], -1 - index * 1.5 }, color = { 1, 0.8, 0.2 }, alignment = "center", scale = 0.9 })
    rendering.draw_text({ text = label .. " OUT", surface = surface, target = { target[1], 2 + index * 1.5 }, color = { 0.3, 1, 0.6 }, alignment = "center", scale = 0.9 })
  end
  storage.probe = { active = false, complete = false }
  game.forces.player.research_all_technologies()
end)

script.on_event(defines.events.on_player_created, function(event)
  prepare_player(game.get_player(event.player_index))
end)

script.on_event(defines.events.on_player_joined_game, function(event)
  if event.player_index ~= 1 then return end
  local player = game.get_player(event.player_index)
  local character = player.character
  if player.physical_controller_type == defines.controllers.character and character and character.valid and character.unit_number == storage.character_unit then
    storage.character = character
  end
end)

script.on_event(defines.events.on_tick, function(event)
  local probe = storage.probe
  local active = probe.active
  if not active then return end
  if active then probe.age = probe.age + 1 end
  local phase = active and probe.phase or 1
  local age = active and probe.age or event.tick
  local items = trials[phase]
  for index = 1, 3 do
    if age % 16 == (index * 3 + phase) % 16 then
      local input = pad(index, false)
      if input then input.get_transport_line(active and 1 + phase % 2 or 1).insert_at_back({ name = items[index], count = 1 }) end
    end
    local output = pad(index, true)
    if output then
      for lane = 1, 2 do
        local line = output.get_transport_line(lane)
        for _, content in pairs(line.get_contents()) do
          local count = line.remove_item({ name = content.name, quality = content.quality, count = content.count })
          if active and age > warmup then
            if content.name == items[index] then probe.counts[index] = probe.counts[index] + count else probe.wrong[index] = true end
          end
        end
      end
    end
  end
  if active and age >= warmup + measure then
    probe.records[#probe.records + 1] = { phase = phase, counts = probe.counts, wrong = probe.wrong }
    for index = 1, 3 do probe.passed[index] = probe.passed[index] and probe.counts[index] >= 60 and not probe.wrong[index] end
    if phase == #trials then
      finish()
    else
      probe.phase = phase + 1
      probe.age = 0
      probe.counts = { 0, 0, 0 }
      probe.wrong = { false, false, false }
      clear()
    end
  end
end)

remote.add_interface("belt_weave", {
  prepare_player = function(index) prepare_player(game.get_player(index)) return "normal-character-ready" end,
  begin = function(ignored_types)
    clear()
    local player = game.players[1]
    local submitted_controller = player and player.controller_type
    if player and submitted_controller == defines.controllers.remote then player.exit_remote_view() end
    local character = player and player.character
    local permissions = {}
    if player and player.permission_group then
      for _, action in ipairs(denied) do permissions[action] = player.permission_group.allows_action(defines.input_action[action]) end
      for _, action in ipairs(permitted) do permissions[action] = player.permission_group.allows_action(defines.input_action[action]) end
    end
    local robot_units = {}
    for _, robot in pairs(game.surfaces[1].find_entities_filtered({ type = "construction-robot" })) do robot_units[robot.unit_number] = true end
    local agent_final = player and { submitted_controller = submitted_controller, controller = player.controller_type, admin = player.admin, cheat_mode = player.cheat_mode, character = character and character.unit_number, position = player.position, construction_radius = character and character.logistic_cell and character.logistic_cell.construction_radius, robot_limit = character and character.logistic_network and character.logistic_network.robot_limit, permissions = permissions }
    storage.probe = { active = true, complete = false, phase = 1, age = 0, counts = { 0, 0, 0 }, wrong = { false, false, false }, passed = { true, true, true }, records = {}, signature = signature(), ignored_types = ignored_types or {}, initial_legal = legal(false, ignored_types), robot_units = robot_units, agent_final = agent_final }
    local surface = game.surfaces[1]
    for _, entity in pairs(surface.find_entities_filtered({ name = "deconstructible-tile-proxy", type = "deconstructible-tile-proxy", force = game.forces.player })) do
      surface.get_tile(entity.position).cancel_deconstruction(entity.force)
    end
    return "running"
  end,
  status = function() return storage.probe.complete and "done" or tostring(storage.probe.phase) .. ":" .. tostring(storage.probe.age) end,
  score = function()
    if not storage.probe.complete or not storage.probe.initial_legal or not legal(true) or storage.probe.signature ~= signature() then return 0 end
    return storage.probe.result.reward
  end
})
