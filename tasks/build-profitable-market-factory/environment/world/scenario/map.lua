local map = {}

map.spawn = {x = 0.5, y = 1.5}
map.center = {x = 0, y = 0}
map.window = 64
map.land = {
  {-17, -14, 22, 7},
  {-8, 8, 12, 19}
}
map.cuts = {}
map.owned = {-1, 0, 1, 2}
map.water = {{-4, 5, 1, 7}}
map.patches = {
  {name = "iron-ore", box = {-17, -11, -3, -7}, amount = 1500},
  {name = "copper-ore", box = {-17, 2, -3, 6}, amount = 1500},
  {name = "coal", box = {-8, 9, -4, 17}, amount = 3000}
}
map.market = {x = 21.5, y = 5.5}
map.dock = {x = 22.5, y = -9.5}
map.board = {x = 22.5, y = -11.5}
map.dock_slots = 4

local function inside(box, x, y)
  return x >= box[1] and x <= box[3] and y >= box[2] and y <= box[4]
end

local function in_any(boxes, x, y)
  for _, box in ipairs(boxes) do
    if inside(box, x, y) then return true end
  end
  return false
end

function map.is_land(x, y)
  return in_any(map.land, x, y) and not in_any(map.cuts, x, y)
end

function map.is_water(x, y)
  return in_any(map.water, x, y)
end

function map.is_ore(x, y)
  for _, patch in ipairs(map.patches) do
    if inside(patch.box, x, y) then return true end
  end
  return false
end

function map.is_owned(x, y)
  return x >= map.owned[1] and x <= map.owned[3] and y >= map.owned[2] and y <= map.owned[4]
end

function map.land_price(position)
  local d = math.abs(position.x - map.center.x) + math.abs(position.y - map.center.y)
  return math.max(1, math.floor(d / 4 + d * d / 160))
end

function map.build()
  local surface = game.surfaces[1]
  local settings = surface.map_gen_settings
  settings.no_enemies_mode = true
  surface.map_gen_settings = settings
  surface.request_to_generate_chunks({0, 0}, 4)
  surface.force_generate_chunk_requests()
  for _, entity in pairs(surface.find_entities()) do
    if entity.type ~= "character" then entity.destroy() end
  end
  surface.destroy_decoratives{}
  local tiles = {}
  for x = -map.window, map.window - 1 do
    for y = -map.window, map.window - 1 do
      local name = "out-of-map"
      if map.is_water(x, y) then
        name = "water"
      elseif map.is_land(x, y) then
        name = "grass-1"
      end
      tiles[#tiles + 1] = {name = name, position = {x, y}}
    end
  end
  surface.set_tiles(tiles, true)
  for _, patch in ipairs(map.patches) do
    for x = patch.box[1], patch.box[3] do
      for y = patch.box[2], patch.box[4] do
        assert(surface.create_entity{name = patch.name, position = {x + 0.5, y + 0.5}, amount = patch.amount})
      end
    end
  end
  local market = assert(surface.create_entity{name = "market", position = map.market, force = "player"})
  local dock = assert(surface.create_entity{name = "wooden-chest", position = map.dock, force = "player"})
  dock.get_inventory(defines.inventory.chest).set_bar(map.dock_slots + 1)
  local board = assert(surface.create_entity{name = "constant-combinator", position = map.board, force = "player"})
  storage.fixtures = {}
  board.operable = false
  for _, entity in ipairs({market, dock, board}) do
    entity.minable = false
    entity.rotatable = false
    entity.destructible = false
    storage.fixtures[#storage.fixtures + 1] = {name = entity.name, position = entity.position, operable = entity.operable}
  end
  surface.always_day = true
end

function map.cover_land()
  local surface = game.surfaces[1]
  local keep = {}
  for _, fixture in ipairs(storage.fixtures) do
    local box = prototypes.entity[fixture.name].collision_box
    for x = math.floor(fixture.position.x + box.left_top.x), math.floor(fixture.position.x + box.right_bottom.x) do
      for y = math.floor(fixture.position.y + box.left_top.y), math.floor(fixture.position.y + box.right_bottom.y) do
        keep[x .. ":" .. y] = true
      end
    end
  end
  for x = -map.window, map.window - 1 do
    for y = -map.window, map.window - 1 do
      if map.is_land(x, y) and not map.is_water(x, y) and not map.is_ore(x, y) and not map.is_owned(x, y) and
          not keep[x .. ":" .. y] then
        assert(surface.create_entity{name = "stone-wall", position = {x + 0.5, y + 0.5}, force = "player"})
      end
    end
  end
  for _, resource in pairs(surface.find_entities_filtered{type = "resource"}) do resource.minable = false end
end

function map.reset_resources(surface)
  local amounts = {}
  for _, patch in ipairs(map.patches) do amounts[patch.name] = patch.amount end
  for _, resource in pairs(surface.find_entities_filtered{type = "resource"}) do
    resource.amount = amounts[resource.name]
  end
end

return map
