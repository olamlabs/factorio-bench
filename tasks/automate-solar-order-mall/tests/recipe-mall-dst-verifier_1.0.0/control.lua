local dst = require('dst_lib')
local input = dst.read_input()
local world = input.world

local PRODUCTS = {'inserter', 'transport-belt', 'assembling-machine-1'}
local INTERMEDIATES = {'iron-gear-wheel', 'electronic-circuit'}
local RAWS = {'iron-plate', 'copper-cable'}
local MACHINES = {{-2.5, -2.5}, {5.5, -2.5}, {1.5, 1.5}}
local ACTIONS = {
  'import_blueprint_string', 'export_blueprint', 'alternative_copy', 'select_blueprint_entities',
  'alt_select_blueprint_entities', 'open_item', 'import_blueprint', 'import_blueprints_filtered',
  'open_blueprint_library_gui', 'open_blueprint_record', 'grab_blueprint_record', 'drop_blueprint_record',
  'delete_blueprint_record', 'delete_blueprint_library', 'reassign_blueprint', 'copy_opened_blueprint',
  'copy_large_opened_blueprint', 'cycle_blueprint_book_forwards', 'cycle_blueprint_book_backwards',
  'add_permission_group', 'delete_permission_group', 'edit_permission_group', 'import_permissions_string',
  'admin_action', 'toggle_map_editor', 'map_editor_action', 'craft', 'cheat', 'stack_transfer', 'stack_split',
  'inventory_transfer', 'inventory_split', 'fast_entity_transfer', 'fast_entity_split', 'drop_item',
}
local SKIP_TYPES = {['character'] = true, ['character-corpse'] = true, ['entity-ghost'] = true, ['tile-ghost'] = true,
  ['item-entity'] = true, ['deconstructible-tile-proxy'] = true}
local AMBIENT_TYPES = {['smoke-with-trigger'] = true, ['particle-source'] = true, ['explosion'] = true,
  ['corpse'] = true, ['character-corpse'] = true, ['item-entity'] = true, ['entity-ghost'] = true,
  ['tile-ghost'] = true, ['deconstructible-tile-proxy'] = true, ['character'] = true}

local function surface() return game.surfaces[1] end
local function fixed(e) return e.valid and e.force.name == 'player' and not e.minable end

local function add(counts, name, n) if n > 0 then counts[name] = (counts[name] or 0) + n end end

local function add_inventory(counts, inventory)
  if not inventory then return end
  for _, v in pairs(inventory.get_contents()) do add(counts, v.name, v.count) end
end

local function circuit_networks(e)
  local out = {}
  for id, connector in pairs(e.get_wire_connectors(false)) do
    if id == defines.wire_connector_id.circuit_red then out.red = connector.network_id end
    if id == defines.wire_connector_id.circuit_green then out.green = connector.network_id end
  end
  return out
end

local function fixture_facts(e)
  local f = {name = e.name, type = e.type, x = e.position.x, y = e.position.y, direction = e.direction,
    operable = e.operable, destructible = e.destructible, rotatable = e.rotatable, wires = dst.wire_facts(e),
    networks = circuit_networks(e)}
  if e.type == 'inserter' then
    f.use_filters = e.use_filters
    f.filter_mode = e.inserter_filter_mode
    f.stack = e.inserter_stack_size_override
    f.filters = {}
    for i = 1, e.filter_slot_count do
      local filter = e.get_filter(i)
      if filter then f.filters[#f.filters + 1] = type(filter) == 'string' and filter or filter.name end
    end
    local cb = e.get_control_behavior()
    f.control = cb and {enable_disable = cb.circuit_enable_disable, logistic = cb.connect_to_logistic_network,
      read_hand = cb.circuit_read_hand_contents, set_filters = cb.circuit_set_filters,
      set_stack = cb.circuit_set_stack_size} or {}
  elseif e.type == 'infinity-container' then
    f.remove_unfiltered = e.remove_unfiltered_items
    f.infinity_filters = {}
    for _, filter in ipairs(e.infinity_container_filters) do
      f.infinity_filters[#f.infinity_filters + 1] = {name = filter.name, count = filter.count, mode = filter.mode}
    end
  elseif e.type == 'container' then
    local inv = e.get_inventory(defines.inventory.chest)
    f.bar_limited = inv.get_bar() ~= #inv + 1
    local cb = e.get_control_behavior()
    f.read_contents = cb ~= nil and cb.read_contents
  elseif e.type == 'assembling-machine' then
    f.modules = e.get_module_inventory().get_item_count()
  elseif e.type == 'constant-combinator' then
    local cb = e.get_control_behavior()
    f.enabled = cb ~= nil and cb.enabled
  end
  return f
end

local function inspect()
  local scaffold, built, others, held = {}, {}, {}, {}
  local ghosts = 0
  for _, s in pairs(game.surfaces) do
    for _, e in pairs(s.find_entities()) do
      if e.type == 'entity-ghost' or e.type == 'tile-ghost' then ghosts = ghosts + 1 end
      if e.force.name == 'player' and not SKIP_TYPES[e.type] then
        if e.minable then add(built, e.name, 1) else scaffold[#scaffold + 1] = fixture_facts(e) end
      elseif e.force.name ~= 'player' and not AMBIENT_TYPES[e.type] then
        local key = e.force.name .. '/' .. e.name .. '/' .. tostring(#(e.prototype.items_to_place_this or {}) > 0)
        add(others, key, 1)
      end
      if e.type == 'item-entity' and e.stack.valid_for_read then add(held, e.stack.name, e.stack.count) end
      if e.type == 'character-corpse' then add_inventory(held, e.get_inventory(defines.inventory.character_corpse)) end
      if e.type == 'character' then
        add_inventory(held, e.get_inventory(defines.inventory.character_main))
        add_inventory(held, e.get_inventory(defines.inventory.character_trash))
      end
    end
  end
  local players = {}
  for _, p in pairs(game.players) do
    local c = p.character
    if not c then
      add_inventory(held, p.get_main_inventory())
      add_inventory(held, p.get_inventory(defines.inventory.character_trash))
    end
    if p.cursor_stack and p.cursor_stack.valid_for_read then add(held, p.cursor_stack.name, p.cursor_stack.count) end
    players[#players + 1] = {index = p.index, connected = p.connected, controller = p.controller_type,
      admin = p.admin, cheat_mode = p.cheat_mode, character = c ~= nil, surface = p.surface.index,
      permission_group = p.permission_group and p.permission_group.name}
  end
  local allowed = {}
  for _, name in ipairs(ACTIONS) do
    for _, group in pairs(game.permissions.groups) do
      if group.allows_action(defines.input_action[name]) then allowed[#allowed + 1] = name break end
    end
  end
  return {
    kind = 'inspect', tick = game.tick, loaded_tick = storage.loaded_tick,
    mall_interface = remote.interfaces.mall ~= nil and remote.interfaces.mall.start_stream ~= nil,
    actor = dst.actor_audit{expected_seats = 1}, players = players, allowed_actions = allowed,
    scaffold = scaffold, built = built, others = others, held = held, ghosts = ghosts,
    wire_ids = {red = defines.wire_connector_id.circuit_red, green = defines.wire_connector_id.circuit_green,
      copper = defines.wire_connector_id.pole_copper},
    controllers = {character = defines.controllers.character, ghost = defines.controllers.ghost},
  }
end

local function edge(list, t, value)
  local last = list[#list]
  if not last or last[2] ~= value then list[#list + 1] = {t, value} end
end

local function resolve()
  local s = surface()
  local f = {machines = {}, inserters = {}, inventories = {}, bank = {}}
  for i, pos in ipairs(MACHINES) do
    f.machines[i] = assert(s.find_entity('assembling-machine-3', pos), 'mall assembler missing')
  end
  for _, e in pairs(s.find_entities_filtered{force = 'player'}) do
    if fixed(e) then
      if e.type == 'inserter' then f.inserters[#f.inserters + 1] = e end
      if e.type == 'container' or e.type == 'infinity-container' or e.type == 'assembling-machine' then
        f.inventories[#f.inventories + 1] = e
      end
      if e.type == 'accumulator' then f.bank[#f.bank + 1] = e end
    end
  end
  f.powered = {table.unpack(f.machines)}
  for _, e in ipairs(f.inserters) do f.powered[#f.powered + 1] = e end
  return f
end

local function reserves(f)
  local s = surface()
  local totals = {}
  for _, item in ipairs(INTERMEDIATES) do totals[item] = 0 end
  local function count(e) for _, item in ipairs(INTERMEDIATES) do totals[item] = totals[item] + e.get_item_count(item) end end
  for _, e in ipairs(f.inventories) do count(e) end
  for _, e in pairs(s.find_entities_filtered{type = {'character', 'character-corpse'}}) do count(e) end
  for _, p in pairs(game.players) do
    if not p.character then
      for _, inv in ipairs{p.get_main_inventory(), p.get_inventory(defines.inventory.character_trash)} do
        for _, item in ipairs(INTERMEDIATES) do totals[item] = totals[item] + inv.get_item_count(item) end
      end
    end
    local cs = p.cursor_stack
    if cs and cs.valid_for_read and totals[cs.name] then totals[cs.name] = totals[cs.name] + cs.count end
  end
  for _, e in ipairs(f.inserters) do
    local h = e.held_stack
    if h.valid_for_read and totals[h.name] then totals[h.name] = totals[h.name] + h.count end
  end
  for _, e in pairs(s.find_entities_filtered{type = 'item-entity'}) do
    if e.stack.valid_for_read and totals[e.stack.name] then totals[e.stack.name] = totals[e.stack.name] + e.stack.count end
  end
  return totals
end

local function stats() return game.forces.player.get_item_production_statistics(surface()) end

local function start_segment(index)
  local st = stats()
  local seg = {segment = index, head = {}, resetting = {}, accepted = {}, made = {}, machines = {{}, {}, {}},
    low_power = {}, reserve_max = {}, bank_min = {}, ticks = 0, ended = false}
  local base = {inputs = {}, made = {}, raws = {}}
  for name, n in pairs(st.input_counts) do base.inputs[name] = n end
  for _, item in ipairs(PRODUCTS) do seg.made[item] = {} base.made[item] = st.get_input_count(item) end
  for _, item in ipairs(RAWS) do base.raws[item] = st.get_output_count(item) end
  for _, item in ipairs(INTERMEDIATES) do seg.reserve_max[item] = {} end
  storage.seg, storage.base = seg, base
  storage.bucket = {reserve = {}, bank = nil}
  storage.segments[#storage.segments + 1] = seg
end

local function flush_bucket()
  local seg, b = storage.seg, storage.bucket
  if b.bank == nil then return end
  for _, item in ipairs(INTERMEDIATES) do local list = seg.reserve_max[item] list[#list + 1] = b.reserve[item] end
  seg.bank_min[#seg.bank_min + 1] = b.bank
  storage.bucket = {reserve = {}, bank = nil}
end

local function close_segment(ended)
  local seg, base, st = storage.seg, storage.base, stats()
  flush_bucket()
  seg.ended = ended
  seg.produced, seg.consumed, seg.production = {}, {}, {}
  for _, item in ipairs(PRODUCTS) do seg.produced[item] = st.get_input_count(item) - base.made[item] end
  for _, item in ipairs(RAWS) do seg.consumed[item] = st.get_output_count(item) - base.raws[item] end
  for name, n in pairs(st.input_counts) do
    local delta = n - (base.inputs[name] or 0)
    if delta > 0 then seg.production[name] = delta end
  end
end

local function payload(case_ended)
  return {kind = 'case', case = world.case.name, window = world.window, case_ended = case_ended,
    start_tick = storage.start_tick, loaded_tick = storage.loaded_tick, segments = storage.segments}
end

local function record(e)
  if storage.written then return end
  local f, t = storage.f, e.elapsed
  if t == 1 then start_segment(e.segment) end
  local seg, base, st = storage.seg, storage.base, stats()
  seg.ticks = t
  edge(seg.head, t, e.head and e.head.id or 0)
  edge(seg.resetting, t, e.resetting == true)
  if e.accepted then
    seg.accepted[#seg.accepted + 1] = {id = e.accepted.id, item = e.accepted.item, count = e.accepted.count, tick = e.accepted.tick}
  end
  for _, item in ipairs(PRODUCTS) do edge(seg.made[item], t, st.get_input_count(item) - base.made[item]) end
  for i, m in ipairs(f.machines) do
    local recipe = m.crafting_progress > 0 and m.get_recipe() or nil
    edge(seg.machines[i], t, recipe and recipe.name or '')
  end
  local low = false
  for _, m in ipairs(f.powered) do
    if m.status == defines.entity_status.low_power or m.status == defines.entity_status.no_power then low = true end
  end
  local bank = 0
  for _, a in ipairs(f.bank) do bank = bank + a.energy end
  edge(seg.low_power, t, low)
  local b = storage.bucket
  for item, n in pairs(reserves(f)) do b.reserve[item] = math.max(b.reserve[item] or 0, n) end
  b.bank = b.bank and math.min(b.bank, bank) or bank
  if t % 60 == 0 then flush_bucket() end
  storage.case_ticks = storage.case_ticks + 1
  if e.segment_end then
    close_segment(true)
    if e.case_end then
      dst.write_trace(world.id, payload(true), input.source_sha256)
      storage.written = true
    end
  elseif storage.case_ticks >= world.window then
    close_segment(false)
    dst.write_trace(world.id, payload(false), input.source_sha256)
    storage.written = true
  end
end

local function begin()
  storage.started = true
  storage.start_tick = game.tick
  if world.kind == 'inspect' then
    dst.write_trace(world.id, inspect(), input.source_sha256)
    storage.written = true
    return
  end
  storage.f = resolve()
  storage.segments = {}
  storage.case_ticks = 0
  script.on_event(remote.call('mall', 'shift_event'), record)
  remote.call('mall', 'start_stream', world.case)
end

script.on_init(function() storage.loaded_tick = game.tick end)
script.on_event(defines.events.on_tick, function()
  if not storage.started then begin() end
end)
