-- Canonical Factorio 2.0.77 DST verifier Lua helpers (pure observation, zero thresholds).
local dst = {}

function dst.read_input()
  local decoded = assert(helpers.json_to_table(require("input")), "missing dst input.lua payload")
  return decoded
end

-- Uniform FactorioBench scenario contract (`remote.add_interface("dst_world", ...)`).
function dst.has_world_hook(method)
  return remote.interfaces.dst_world ~= nil and remote.interfaces.dst_world[method] ~= nil
end

function dst.world_inspect(required)
  if dst.has_world_hook("inspect") then
    return remote.call("dst_world", "inspect")
  end
  if required then
    error("missing required remote.interfaces.dst_world.inspect hook")
  end
  return nil
end

-- Disarm live rehearsal timers/withdrawals loudly (never swallow errors).
function dst.stop_rehearsal(required)
  if dst.has_world_hook("stop_rehearsal") then
    local ok = remote.call("dst_world", "stop_rehearsal")
    assert(ok ~= false, "dst_world.stop_rehearsal returned false")
    return true
  end
  if required then
    error("missing required remote.interfaces.dst_world.stop_rehearsal hook")
  end
  return false
end

function dst.reset_shift(opts, required)
  if dst.has_world_hook("reset_shift") then
    local res = remote.call("dst_world", "reset_shift", opts or {})
    if type(res) == "table" and res.ok == false then
      error("dst_world.reset_shift failed: " .. tostring(res.reason))
    end
    return res
  end
  if required then
    error("missing required remote.interfaces.dst_world.reset_shift hook")
  end
  return nil
end

function dst.start_shift(opts, required)
  if dst.has_world_hook("start_shift") then
    local res = remote.call("dst_world", "start_shift", opts or {})
    if type(res) == "table" and res.ok == false then
      error("dst_world.start_shift failed: " .. tostring(res.reason))
    end
    return res
  end
  if required then
    error("missing required remote.interfaces.dst_world.start_shift hook")
  end
  return nil
end

-- Cancel deconstructible-tile-proxy ghosts left behind by stray clicks without touching real builds.
function dst.clear_tile_proxies(surfaces)
  local list = surfaces or game.surfaces
  for _, surface in pairs(list) do
    for _, entity in pairs(surface.find_entities_filtered{
      name = "deconstructible-tile-proxy",
      type = "deconstructible-tile-proxy",
      force = game.forces.player,
    }) do
      surface.get_tile(entity.position).cancel_deconstruction(entity.force)
    end
  end
end

-- Respawn-, disconnect-, Remote-View-, and multi-seat-safe actor & all-group permission audit.
function dst.actor_audit(opts)
  opts = opts or {}
  local expected_seats = opts.expected_seats or 1
  local group_name = opts.permission_group
  local denied = opts.denied_actions or {}
  local allow_spectator = opts.allow_spectator == true
  local reasons = {}

  local function fail(msg)
    reasons[#reasons + 1] = msg
  end

  if #game.players ~= expected_seats then
    fail("expected " .. tostring(expected_seats) .. " player(s), found " .. tostring(#game.players))
  end

  -- Validate every denied action name loudly and check ALL permission groups.
  for _, name in ipairs(denied) do
    local action = assert(defines.input_action[name], "unknown defines.input_action: " .. tostring(name))
    for gname, group in pairs(game.permissions.groups) do
      if group.allows_action(action) then
        fail("permission group '" .. tostring(group.name or gname) .. "' allows denied action: " .. name)
      end
    end
  end

  local seats = {}
  for idx = 1, expected_seats do
    local p = game.players[idx]
    if not p then
      fail("missing player index " .. tostring(idx))
    else
      if p.controller_type == defines.controllers.remote then
        p.exit_remote_view()
      end
      if p.admin then fail("player " .. idx .. " is admin") end
      if p.cheat_mode then fail("player " .. idx .. " has cheat_mode") end

      local char = p.character
      local respawning = p.controller_type == defines.controllers.ghost
        and char == nil and (p.ticks_to_respawn or 0) > 0
      local ordinary = p.controller_type == defines.controllers.character
        and (not p.connected or (char ~= nil and char.valid))
      local spectator = allow_spectator and p.controller_type == defines.controllers.spectator

      if not (ordinary or respawning or spectator) then
        fail("player " .. idx .. " invalid controller " .. tostring(p.controller_type))
      end

      if not p.permission_group then
        fail("player " .. idx .. " permission_group missing")
      elseif group_name and p.permission_group.name ~= group_name then
        fail("player " .. idx .. " permission_group is " .. tostring(p.permission_group.name))
      end

      seats[#seats + 1] = {
        index = p.index,
        name = p.name,
        connected = p.connected,
        controller_type = p.controller_type,
        respawning = respawning,
        permission_group = p.permission_group and p.permission_group.name or nil,
      }
    end
  end

  return {
    valid = (#reasons == 0),
    reasons = reasons,
    seats = seats,
    player_count = #game.players,
    connected_count = #game.connected_players,
  }
end

-- Check sealed sentinel loads / required customer fixtures, including main-grid network ID and joule satisfaction.
function dst.sentinel_loads_powered(loads, required_network_id)
  local unpowered = 0
  local disconnected = 0
  for _, e in ipairs(loads or {}) do
    if not e or not e.valid then
      unpowered = unpowered + 1
    else
      if required_network_id ~= nil and e.electric_network_id ~= required_network_id then
        disconnected = disconnected + 1
        unpowered = unpowered + 1
      elseif e.active ~= false then
        local st = e.status
        local buf = e.electric_buffer_size or 0
        local partial_brownout = (e.type == "electric-energy-interface" and buf > 0 and e.energy < (buf - 1))
        if e.energy == 0
          or partial_brownout
          or st == defines.entity_status.no_power
          or st == defines.entity_status.low_power then
          unpowered = unpowered + 1
        end
      end
    end
  end
  return (unpowered == 0), unpowered, disconnected
end

-- Canonical real wire connections on an entity (for Factorio 2.0 scaffold/wire seals).
function dst.wire_facts(entity)
  local out = {}
  if not entity or not entity.valid then return out end
  for id, connector in pairs(entity.get_wire_connectors(false)) do
    for _, c in pairs(connector.real_connections) do
      local o = c.target.owner
      out[#out + 1] = {id, o.name, o.position.x, o.position.y, c.target.wire_connector_id}
    end
  end
  return out
end

-- Tick-exact 1 Hz rollup helper (tracks min, max, sum, count; flushes compact dicts).
function dst.new_rollup()
  local r = { count = 0, sum = 0, min = nil, max = nil }
  function r:add(v)
    self.count = self.count + 1
    self.sum = self.sum + v
    if self.min == nil or v < self.min then self.min = v end
    if self.max == nil or v > self.max then self.max = v end
  end
  function r:flush()
    local out = { count = self.count, sum = self.sum, min = self.min, max = self.max }
    self.count, self.sum, self.min, self.max = 0, 0, nil, nil
    return out
  end
  return r
end

-- Write the canonical trace file once at end-of-world with explicit completed=true sentinel.
function dst.write_trace(world_id, payload, source_sha256)
  payload.completed = true
  payload.world_id = world_id
  payload.engine = script.active_mods.base
  payload.end_tick = game.tick
  if source_sha256 ~= nil then
    payload.source_sha256 = source_sha256
  end
  helpers.write_file("trace-" .. tostring(world_id) .. ".json", helpers.table_to_json(payload))
end

-- Write an explicit incomplete trace (e.g. tick budget exhausted) so runner distinguishes timeouts from crashes.
function dst.write_incomplete_trace(world_id, reason, payload, source_sha256)
  payload = payload or {}
  payload.completed = false
  payload.incomplete_reason = tostring(reason)
  payload.world_id = world_id
  payload.engine = script.active_mods.base
  payload.end_tick = game.tick
  if source_sha256 ~= nil then
    payload.source_sha256 = source_sha256
  end
  helpers.write_file("trace-" .. tostring(world_id) .. ".json", helpers.table_to_json(payload))
end

return dst
