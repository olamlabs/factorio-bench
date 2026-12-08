local map = require("map")

local economy = {}

economy.loan = 10000
economy.borrow = 5000
economy.prices = {
  ["coal"] = 5,
  ["transport-belt"] = 5,
  ["underground-belt"] = 20,
  ["splitter"] = 25,
  ["burner-inserter"] = 10,
  ["inserter"] = 10,
  ["long-handed-inserter"] = 15,
  ["fast-inserter"] = 20,
  ["wooden-chest"] = 5,
  ["iron-chest"] = 10,
  ["stone-furnace"] = 10,
  ["electric-furnace"] = 70,
  ["offshore-pump"] = 10,
  ["pipe"] = 5,
  ["boiler"] = 15,
  ["steam-engine"] = 50,
  ["small-electric-pole"] = 10,
  ["medium-electric-pole"] = 50,
  ["assembling-machine-1"] = 30,
  ["electric-mining-drill"] = 50,
  ["burner-mining-drill"] = 10,
  ["red-wire"] = 2,
  ["green-wire"] = 2,
  ["arithmetic-combinator"] = 40,
  ["decider-combinator"] = 40
}
economy.idle_types = {
  ["assembling-machine"] = true, ["furnace"] = true, ["mining-drill"] = true, ["inserter"] = true,
  ["boiler"] = true, ["generator"] = true, ["offshore-pump"] = true
}
economy.recipes = {"iron-plate", "copper-plate", "copper-cable", "iron-gear-wheel", "electronic-circuit", "inserter", "automation-science-pack", "fast-inserter"}
economy.kit = {
  {name = "coal", count = 100},
  {name = "transport-belt", count = 150},
  {name = "underground-belt", count = 10},
  {name = "inserter", count = 40},
  {name = "fast-inserter", count = 24},
  {name = "long-handed-inserter", count = 12},
  {name = "stone-furnace", count = 4},
  {name = "electric-furnace", count = 10},
  {name = "offshore-pump", count = 1},
  {name = "pipe", count = 10},
  {name = "boiler", count = 3},
  {name = "steam-engine", count = 6},
  {name = "small-electric-pole", count = 40},
  {name = "assembling-machine-1", count = 10},
  {name = "electric-mining-drill", count = 16},
  {name = "red-wire", count = 80},
  {name = "green-wire", count = 40},
  {name = "arithmetic-combinator", count = 10},
  {name = "decider-combinator", count = 15}
}

function economy.init()
  storage.ts = {debt = economy.loan, purchased = {}}
  local force = game.forces.player
  force.disable_research()
  force.manual_mining_speed_modifier = 1000
  force.disable_all_prototypes()
  for _, recipe in ipairs(economy.recipes) do force.recipes[recipe].enabled = true end
  local market = game.surfaces[1].find_entity("market", map.market)
  for item, price in pairs(economy.prices) do
    market.add_market_item{price = {{name = "coin", count = price}}, offer = {type = "give-item", item = item}}
  end
end

local function fill_grid(grid)
  grid.put{name = "personal-roboport-mk2-equipment"}
  grid.put{name = "battery-mk2-equipment"}
  grid.put{name = "belt-immunity-equipment"}
  for _ = 1, 20 do grid.put{name = "solar-panel-equipment"} end
end

function economy.equip(player)
  local surface = game.surfaces[1]
  local land_cost, land_tiles = 0, 0
  for x = map.owned[1], map.owned[3] do
    for y = map.owned[2], map.owned[4] do
      land_cost = land_cost + map.land_price({x = x + 0.5, y = y + 0.5})
      land_tiles = land_tiles + 1
    end
  end
  local equipment_cost = 0
  for _, item in ipairs(economy.kit) do equipment_cost = equipment_cost + economy.prices[item.name] * item.count end
  if not player.character then player.create_character() end
  player.teleport(map.spawn, surface)
  player.clear_items_inside()
  player.insert{name = "coin", count = economy.loan - land_cost - equipment_cost}
  player.insert{name = "stone-wall", count = land_tiles}
  player.insert{name = "construction-robot", count = 30}
  for _, item in ipairs(economy.kit) do player.insert(item) end
  player.get_inventory(defines.inventory.character_armor).insert{name = "power-armor-mk2", count = 1}
  fill_grid(player.get_inventory(defines.inventory.character_armor)[1].grid)
  player.zoom = 0.63
  for slot, name in ipairs({"electric-mining-drill", "electric-furnace", "inserter", "transport-belt", "small-electric-pole",
      "assembling-machine-1", "coal", "underground-belt", "fast-inserter"}) do
    player.set_quick_bar_slot(slot, name)
  end
end

function economy.coins(player)
  return player.get_item_count("coin")
end

function economy.refund(player)
  local owned = {}
  for _, item in ipairs(economy.kit) do owned[item.name] = item.count end
  for item, count in pairs(storage.ts.purchased) do owned[item] = (owned[item] or 0) + count end
  local total = 0
  for item, price in pairs(economy.prices) do
    total = total + math.min(player.get_item_count(item), owned[item] or 0) * price
  end
  return total
end

function economy.on_purchased(event)
  local offer = event.market.get_market_items()[event.offer_index].offer
  local item = offer.item
  storage.ts.purchased[item] = (storage.ts.purchased[item] or 0) + event.count * (offer.count or 1)
end

function economy.idle(entity)
  if economy.idle_types[entity.type] then entity.active = false end
end

function economy.balance_building(player)
  return economy.coins(player) - storage.ts.debt
end

function economy.pay_land(player, price, position)
  player.create_local_flying_text{text = "-" .. price, position = position, color = {r = 1}, time_to_live = 150}
  local available = economy.coins(player)
  player.remove_item{name = "coin", count = price}
  if available < price then
    storage.ts.debt = storage.ts.debt + economy.borrow
    player.insert{name = "coin", count = economy.borrow - price + available}
    player.print("Borrowed " .. economy.borrow .. " coins to pay for the land")
  end
end

function economy.on_mined(player, entity)
  if entity.name ~= "stone-wall" or storage.sim then return end
  economy.pay_land(player, map.land_price(entity.position), entity.position)
end

function economy.on_built(player, entity)
  economy.idle(entity)
  if entity.name ~= "stone-wall" or storage.sim then return end
  local area = {{entity.position.x - 0.4, entity.position.y - 0.4}, {entity.position.x + 0.4, entity.position.y + 0.4}}
  if #entity.surface.find_entities_filtered{area = area, type = "resource"} ~= 0 then
    entity.destroy()
    player.insert{name = "stone-wall", count = 1}
    player.print("This area is not resellable")
    return
  end
  local price = map.land_price(entity.position)
  player.create_local_flying_text{text = "+" .. price, position = entity.position, color = {g = 1}, time_to_live = 150}
  player.insert{name = "coin", count = price}
end

return economy
