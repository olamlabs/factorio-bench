local M = {}


local N, E, S, W = 0, 4, 8, 12

function M.setup(surface, origin, board, team, opts)
  opts = opts or {source = false, sink = false}
  local ox, oy = origin.x or origin[1], origin.y or origin[2]
  local cell = {fixed = {}, movable = {}, assemblers = {}, sources = {}, origin = origin}
  local function create(name, x, y, direction, extra, movable)
    local spec = {name = name, position = {ox + x, oy + y}, force = movable and team or board}
    if direction then spec.direction = direction end
    for key, value in pairs(extra or {}) do spec[key] = value end
    local entity = surface.create_entity(spec)
    assert(entity and entity.valid, name .. ' failed at ' .. x .. ',' .. y)
    for index, prior in ipairs(cell.fixed) do
      assert(prior.valid, 'fixed entity ' .. index .. ' destroyed by ' .. name .. ' at ' .. x .. ',' .. y)
    end
    entity.destructible = false
    if not movable then
      entity.minable_flag = false
      entity.rotatable = false
      entity.operable = false
    end
    local list = movable and cell.movable or cell.fixed
    list[#list + 1] = entity
    return entity
  end
  local function belt(x, y, direction, movable)
    return create('transport-belt', x, y, direction, nil, movable)
  end
  local function east(x1, x2, y)
    for x = x1, x2 do belt(x + 0.5, y + 0.5, E) end
  end
  local function south(x, y1, y2)
    for y = y1, y2 do belt(x + 0.5, y + 0.5, S) end
  end
  local function underground(x1, x2, y)
    create('underground-belt', x1 + 0.5, y + 0.5, E, {type = 'input'})
    create('underground-belt', x2 + 0.5, y + 0.5, E, {type = 'output'})
  end
  local function inserter(x, y, item, dx, dy)
    local direction = dx > 0 and E or dx < 0 and W or dy > 0 and S or N
    local entity = create('bulk-inserter', x, y, direction)
    if (entity.drop_position.x - ox - x) * dx + (entity.drop_position.y - oy - y) * dy < 0 then
      entity.direction = (direction + 8) % 16
    end
    assert(math.abs(entity.drop_position.x - (ox + x + dx)) < 0.4,
      'inserter drop x: ' .. entity.drop_position.x .. ' expected ' .. (ox + x + dx))
    assert(math.abs(entity.drop_position.y - (oy + y + dy)) < 0.4,
      'inserter drop y: ' .. entity.drop_position.y .. ' expected ' .. (oy + y + dy))
    entity.inserter_stack_size_override = 4
    entity.inserter_filter_mode = 'whitelist'
    entity.set_filter(1, item)
    return entity
  end
  board.recipes['copper-cable'].enabled = true
  board.recipes['electronic-circuit'].enabled = true
  board.bulk_inserter_capacity_bonus = 3
  local function assembler(name, x, y, recipe)
    local entity = create(name, x, y)
    assert(entity.set_recipe(recipe) ~= false)
    cell.assemblers[#cell.assemblers + 1] = entity
    return entity
  end

  south(3, 2, 4)
  local splitter = create('splitter', 4, 5.5, S, nil, true)
  cell.sorter = splitter
  belt(3.5, 6.5, S)
  east(3, 5, 7)
  south(6, 7, 17)
  east(4, 30, 6)
  south(31, 6, 33)

  for _,y in ipairs({9.5, 15.5}) do
    assembler('assembling-machine-3', 9.5, y, 'copper-cable')
    inserter(7.5, y, 'copper-plate', 1, 0)
    inserter(11.5, y, 'copper-cable', 1, 0)
    belt(12.5, y, S)
    belt(12.5, y + 1, S)
    east(12, 18, y + 1.5)
  end

  south(25, 10, 33)
  for _,y in ipairs({20.5, 26.5, 32.5}) do
    assembler('assembling-machine-1', 28.5, y, 'electronic-circuit')
    inserter(26.5, y - 1, 'copper-cable', 1, 0)
    inserter(26.5, y, 'copper-cable', 1, 0)
    inserter(30.5, y, 'iron-plate', -1, 0)
    inserter(28.5, y + 2, 'electronic-circuit', 0, 1)
    local row = y + 2.5
    east(28, 29, row)
    underground(30, 33, row)
    east(34, 37, row)
  end
  south(38, 23, 33)
  belt(38.5, 35.5, N)
  east(38, 41, 34)

  for _,y in ipairs({11.5, 17.5}) do
    for x = 19, 24 do belt(x + 0.5, y, E, true) end
  end

  if opts.power ~= false then
    local power = create('electric-energy-interface', 18.5, -5.5)
    power.electric_buffer_size = 1000000000
    power.power_production = 10000000
    power.energy = 1000000000
    create('substation', 18.5, -2.5)
    create('substation', 18.5, 2.5)
    create('substation', 4.5, 11.5)
    create('substation', 33.5, 0.5)
    create('substation', 34.5, 17.5)
    create('substation', 34.5, 32.5)
  end

  if opts.source ~= false then
    for _,x in ipairs({2.5, 3.5}) do
      local chest = create('steel-chest', x, -5.5)
      local loader = create('loader', x, -4, S, {type = 'output'})
      belt(x, -2.5, S)
      belt(x, -1.5, S)
      belt(x, -0.5, S)
      cell.sources[#cell.sources + 1] = {chest = chest, loader = loader,
        item = x == 2.5 and 'copper-plate' or 'iron-plate'}
    end
  end

  if opts.sink ~= false then
    create('loader', 43, 34.5, E, {type = 'input'})
    cell.sink = create('steel-chest', 44.5, 34.5)
  end

  belt(2.5, 0.5, S)
  belt(3.5, 0.5, S)
  create('splitter', 3, 1.5, S)
  create('stone-wall', 2.5, 2.5)
  return cell
end

return M
