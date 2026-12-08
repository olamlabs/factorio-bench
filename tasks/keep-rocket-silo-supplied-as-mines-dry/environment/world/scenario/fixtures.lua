local fixtures = {}
local bounds = {{-156,-104},{132,86}}
local build = {{-60,-34},{72,77}}

function fixtures.prepare(surface)
  surface.request_to_generate_chunks({0,0}, 6)
  surface.force_generate_chunk_requests()
  for _, e in pairs(surface.find_entities()) do e.destroy() end
  local tiles = {}
  for x = -192,191 do
    for y = -192,191 do
      local inside = x >= bounds[1][1] and x < bounds[2][1] and y >= bounds[1][2] and y < bounds[2][2]
      local tile = inside and 'lab-dark-1' or 'out-of-map'
      if x >= -65 and x <= -31 and y >= -23 and y <= 23 then
        if y < -2 or y >= 5 then tile = 'water'
        else tile = 'refined-concrete' end
      elseif x >= 0 and x < 72 and y >= -31 and y < 81 then
        tile = 'lab-dark-2'
      end
      tiles[#tiles+1] = {name=tile,position={x,y}}
    end
  end
  surface.set_tiles(tiles)
  surface.destroy_decoratives{}
  surface.always_day = true
  surface.freeze_daytime = true
  surface.peaceful_mode = true
  game.map_settings.enemy_expansion.enabled = false
  game.map_settings.pollution.enabled = false
end

function fixtures.context(surface)
  local force = game.forces.player
  local fixed, resources = {}, {}
  local function put(name, x, y, direction, spec)
    spec = spec or {}
    local params = {name=name,position={x,y},direction=direction or defines.direction.north,force=force}
    for key, value in pairs(spec) do
      if key ~= 'operable' and key ~= 'rotatable' and key ~= 'dynamic' and key ~= 'configurable' and key ~= 'minable' then
        params[key] = value
      end
    end
    local entity = assert(surface.create_entity(params), ('cannot create %s at %s,%s'):format(name,x,y))
    entity.minable = spec.minable == true
    entity.destructible = false
    entity.rotatable = spec.rotatable == true
    entity.operable = spec.operable == true
    if entity.type == 'resource' then
      resources[#resources+1] = {name=name,position=entity.position,quantity=entity.amount}
    else
      fixed[#fixed+1] = {entity=entity,dynamic=spec.dynamic == true,configurable=spec.configurable == true}
    end
    return entity
  end
  local function label(x,y,text)
    rendering.draw_text{surface=surface,target={x,y},text=text,color={0.84,0.92,1},scale=1.5}
  end
  return {surface=surface,force=force,put=put,label=label,fixed=fixed,resources=resources}
end

local function components(entry, known)
  local e = entry.entity
  local value = {name=e.name, quality=e.quality.name,force=e.force.name, direction=e.direction,
    x=e.position.x,y=e.position.y,minable=e.minable,rotatable=e.rotatable,
    destructible=e.destructible,operable=e.operable}
  if entry.dynamic then value.direction=nil value.x=nil value.y=nil end
  if e.type == 'assembling-machine' then
    local recipe = e.get_recipe()
    value.recipe = recipe and recipe.name or ''
  elseif e.type == 'inserter' then
    value.pickup = e.pickup_position
    value.drop = e.drop_position
    value.filters = {}
    value.use_filters = e.use_filters
    for i = 1, e.filter_slot_count do
      local filter = e.get_filter(i)
      value.filters[i] = filter and filter.name or ''
    end
  elseif e.type == 'container' then
    local inv = e.get_inventory(defines.inventory.chest)
    if inv.supports_bar() then value.bar = inv.get_bar() end
  elseif e.type == 'cargo-wagon' then
    local inv = e.get_inventory(defines.inventory.cargo_wagon)
    value.bar, value.filters = inv.get_bar(), {}
    for i = 1, value.bar-1 do value.filters[i] = inv.get_filter(i) or '' end
  elseif e.type == 'train-stop' then
    value.stop = e.backer_name
  end
  value.copper = {}
  for _, connector in pairs(e.get_wire_connectors(false)) do
    if connector.wire_connector_id == defines.wire_connector_id.pole_copper then
      for _, c in pairs(connector.real_connections) do
        local unit = c.target.owner.unit_number
        if not known or known[unit] then
          value.copper[#value.copper+1] = unit
        end
      end
    end
  end
  table.sort(value.copper)
  if entry.configurable then value.copper = nil end
  return value
end

function fixtures.seal(ctx)
  for _, entry in ipairs(ctx.fixed) do entry.state = helpers.table_to_json(components(entry)) end
end

function fixtures.check(world, kit, ignored_types)
  local known, resources, counts = {}, {}, {}
  for _, entry in ipairs(world.fixed) do
    local e = entry.entity
    if not e.valid then return 'missing protected ' .. entry.state end
    if e.unit_number then known[e.unit_number] = true
    else known[e.name .. ':' .. e.position.x .. ':' .. e.position.y] = true end
  end
  for _, entry in ipairs(world.fixed) do
    if helpers.table_to_json(components(entry, known)) ~= entry.state then
      return 'changed protected ' .. entry.state
    end
  end
  for _, entry in ipairs(world.resources) do
    resources[entry.name .. ':' .. entry.position.x .. ':' .. entry.position.y] = entry.quantity
  end
  local function count(name, n)
    if n > 0 then
      if not kit[name] then return end
      counts[name] = (counts[name] or 0) + n
    end
  end
  for _, e in pairs(game.surfaces[1].find_entities()) do
    local key = e.name .. ':' .. e.position.x .. ':' .. e.position.y
    if e.type == 'resource' then
      if not resources[key] or e.amount > resources[key] then return 'changed resource at ' .. key end
    elseif e.type ~= 'character' and e.type ~= 'entity-ghost' and e.type ~= 'tile-ghost' and
        e.type ~= 'item-entity' and not (ignored_types and ignored_types[e.type]) and
        not known[e.unit_number or key] then
      local item
      for _, candidate in pairs(e.prototype.items_to_place_this or {}) do
        if kit[candidate.name] then item = candidate break end
      end
      if not item or e.quality.name ~= 'normal' or e.force.name ~= 'player' then
        return 'unsupplied entity at ' .. key
      end
      if e.position.x < build[1][1] or e.position.x >= build[2][1] or
          e.position.y < build[1][2] or e.position.y >= build[2][2] then
        return 'construction outside works at ' .. key
      end
      count(item.name,item.count)
    end
  end
  for name, n in pairs(counts) do
    if n > kit[name] then return ('kit exceeds %s: %d > %d'):format(name,n,kit[name]) end
  end
end

return fixtures
