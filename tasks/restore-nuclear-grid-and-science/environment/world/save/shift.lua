local MINUTE = 3600
local RESTOCK = 5 * MINUTE
local PERIOD = 15 * MINUTE
local ROWS = {-718, -736, -754, -772, -790, -808, -826, -844}
local COLUMNS = {100, 118, 136, 154, 172, 190, 208, 226, 244, 262, 280, 298}
local BANK_A_ROWS = 4

local live_cycle = {
  {at = 0, a = true, b = false},
  {at = 3, a = false, b = false},
  {at = 6, a = false, b = true},
  {at = 9, a = false, b = false},
  {at = 12, a = true, b = true},
}

local function seal(entity)
  entity.minable = false
  entity.operable = false
  entity.destructible = false
end

local function build_bank()
  local s, f = game.surfaces[1], game.forces.player
  local main = s.find_entities_filtered{force = f, type = "generator", limit = 1}[1].electric_network_id
  local bank = {a = {}, b = {}}
  for row, by in ipairs(ROWS) do
    for _, bx in ipairs(COLUMNS) do
      local sub = assert(s.create_entity{name = "substation", position = {bx + 9, by + 9}, force = f}, "bank substation did not fit")
      seal(sub)
      assert(sub.electric_network_id == main, "bank substation is off the grid")
      for i = 0, 5 do
        for j = 0, 5 do
          if i < 2 or i > 3 or j < 2 or j > 3 then
            local radar = assert(s.create_entity{name = "radar", position = {bx + 1.5 + i * 3, by + 1.5 + j * 3}, force = f}, "bank radar did not fit")
            seal(radar)
            radar.active = false
            local half = row <= BANK_A_ROWS and bank.a or bank.b
            half[#half + 1] = radar
          end
        end
      end
    end
  end
  return bank
end

local function set_bank(a, b)
  local bank = storage.yard_shift.bank
  for _, radar in ipairs(bank.a) do radar.active = a end
  for _, radar in ipairs(bank.b) do radar.active = b end
end

local function record_stock()
  local s = game.surfaces[1]
  local stock = {chests = {}, tanks = {}}
  for _, chest in pairs(s.find_entities_filtered{name = "passive-provider-chest", area = {{73, -456}, {88, -440}}}) do
    for _, item in pairs(chest.get_inventory(defines.inventory.chest).get_contents()) do
      stock.chests[#stock.chests + 1] = {entity = chest, item = item.name, count = item.count}
    end
  end
  for _, tank in pairs(s.find_entities_filtered{name = "storage-tank", area = {{30, -523}, {75, -400}}}) do
    local fluid = tank.fluidbox[1]
    if fluid then
      stock.tanks[#stock.tanks + 1] = {entity = tank, fluid = fluid.name, amount = 25000}
    end
  end
  return stock
end

local function restock()
  local stock = storage.yard_shift.stock
  for _, row in ipairs(stock.chests) do
    local chest = row.entity
    if chest.valid then
      local missing = row.count - chest.get_item_count(row.item)
      if missing > 0 then chest.insert{name = row.item, count = missing} end
    end
  end
  for _, row in ipairs(stock.tanks) do
    if row.entity.valid then row.entity.insert_fluid{name = row.fluid, amount = row.amount} end
  end
end

local function start()
  storage.yard_shift = {start = game.tick, live = true, bank = build_bank(), stock = record_stock()}
end

local function step()
  local sh = storage.yard_shift
  if not sh then return end
  local elapsed = game.tick - sh.start
  if elapsed % RESTOCK < 60 then restock() end
  if not sh.live then return end
  local phase = elapsed % PERIOD
  for _, window in ipairs(live_cycle) do
    if phase >= window.at * MINUTE and phase - window.at * MINUTE < 60 then set_bank(window.a, window.b) end
  end
end

remote.add_interface("yard_shift", {
  start = start,
  hold = function() storage.yard_shift.live = false set_bank(false, false) end,
  set_bank = set_bank,
  restock = restock,
})

return {on_nth_tick = {[60] = step}}
