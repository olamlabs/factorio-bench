from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

CONTROL = Path(__file__).resolve().parent / "kovarex-plant-dst-verifier_1.0.0" / "control.lua"

WORLD = r"""
local W = {entities = {}, uid = 0}
local function inventory(contents, size)
  local inv = {contents = contents or {}}
  function inv.get_item_count(name)
    if name then return inv.contents[name] or 0 end
    local total = 0
    for _, c in pairs(inv.contents) do total = total + c end
    return total
  end
  function inv.clear() inv.contents = {} end
  function inv.insert(s) inv.contents[s.name] = (inv.contents[s.name] or 0) + (s.count or 1) return s.count or 1 end
  function inv.remove(s) inv.contents[s.name] = math.max(0, (inv.contents[s.name] or 0) - s.count) return s.count end
  function inv.get_bar() return inv.bar or (size or 48) + 1 end
  function inv.set_bar(b) inv.bar = b end
  return setmetatable(inv, {__len = function() return size or 48 end})
end
local function stack(name, count)
  local s = {valid_for_read = name ~= nil, name = name, count = count}
  function s.clear() s.valid_for_read, s.name, s.count = false, nil, nil end
  return s
end
local surface = {name = "nauvis"}
local function entity(t)
  W.uid = W.uid + 1
  t.unit_number, t.valid, t.surface = W.uid, true, surface
  t.force = {name = t.force or "player"}
  t.position = {x = t.x or 0, y = t.y or 0}
  t.bounding_box = {left_top = {x = t.position.x - 0.4, y = t.position.y - 0.4}, right_bottom = {x = t.position.x + 0.4, y = t.position.y + 0.4}}
  t.prototype = {}
  t.inventories = t.inventories or {}
  t.health, t.max_health = 100, 100
  if t.minable == nil then t.minable, t.destructible = true, true end
  function t.to_be_deconstructed() return false end
  function t.to_be_upgraded() return false end
  function t.get_inventory(i) return t.inventories[i] end
  function t.get_max_inventory_index()
    local m = 0
    for i in pairs(t.inventories) do m = math.max(m, i) end
    return m
  end
  function t.get_recipe() return t.recipe end
  function t.set_recipe(r) t.recipe = r end
  function t.get_module_inventory() return nil end
  function t.clear_items_inside() for _, inv in pairs(t.inventories) do inv.clear() end end
  function t.destroy() t.valid = false end
  if t.lines then
    function t.get_max_transport_line_index() return #t.lines end
    function t.get_transport_line(i) return t.lines[i] end
  end
  W.entities[#W.entities + 1] = t
  return t
end
local function matches(e, f)
  local function any(want, got)
    if want == nil then return true end
    if type(want) == "table" then
      for _, v in ipairs(want) do if v == got then return true end end
      return false
    end
    return want == got
  end
  local force = type(f.force) == "table" and f.force.name or f.force
  return e.valid and any(f.type, e.type) and any(f.name, e.name) and (force == nil or e.force.name == force)
end
function surface.find_entities_filtered(f)
  local out = {}
  for _, e in ipairs(W.entities) do if matches(e, f) then out[#out + 1] = e end end
  return out
end
function surface.find_entity(name, pos)
  for _, e in ipairs(W.entities) do
    if e.valid and e.name == name and e.position.x == (pos[1] or pos.x) and e.position.y == (pos[2] or pos.y) then return e end
  end
end
function surface.get_tile() return {name = "refined-concrete", cancel_deconstruction = function() end} end

local fixtures = {}
for _, f in ipairs(SPEC.fixtures) do
  local e = entity{name = f.name, x = f.position[1], y = f.position[2], minable = false, destructible = false,
    type = f.name == "steel-chest" and "container" or f.name}
  if f.name == "steel-chest" then e.inventories[1] = inventory({}, 48) end
  if f.name == "electric-energy-interface" then e.electric_buffer_size, e.power_production, e.energy = 1e9, 1e9, 0 end
  fixtures[#fixtures + 1] = {name = f.name, position = f.position, id = e.unit_number}
end
local net_a, net_b = {}, {}
local character = entity{name = "character", type = "character", inventories = {
  [1] = inventory{centrifuge = 1, ["logistic-robot"] = 2, ["iron-plate"] = 50},
  [8] = inventory{["construction-robot"] = 3}}}
entity{name = "character-corpse", type = "character-corpse", force = "neutral", inventories = {[1] = inventory{roboport = 1}}}
entity{name = "roboport", type = "roboport", x = 5, logistic_network = net_a,
  inventories = {[1] = inventory{["logistic-robot"] = 10, ["construction-robot"] = 20}, [2] = inventory{["repair-pack"] = 5}}}
entity{name = "logistic-robot", type = "logistic-robot", x = 3, y = 3, logistic_network = net_a,
  inventories = {[1] = inventory{["steel-chest"] = 1}}}
entity{name = "logistic-robot", type = "logistic-robot", x = 3, y = -20, logistic_network = net_b}
entity{name = "construction-robot", type = "construction-robot", x = 4, y = 4, logistic_network = net_a}
entity{name = "transport-belt", type = "transport-belt", x = 1, y = 1, lines = {inventory{["transport-belt"] = 2}, inventory{}}}
entity{name = "bulk-inserter", type = "inserter", x = 2, y = 2, pickup_position = {x = 99, y = 99}, held_stack = stack("bulk-inserter", 1)}
entity{name = "item-on-ground", type = "item-entity", x = 6, y = 6, stack = stack("underground-belt", 4)}
local players = {
  {index = 1, name = "engineer", connected = true, character = character, cursor_stack = stack("transport-belt", 5)},
  {index = 2, name = "away", connected = false, cursor_stack = nil, get_main_inventory = function() return inventory{splitter = 1} end},
}
local stats = {input_counts = {}, get_input_count = function() return 0 end, get_output_count = function() return 0 end}
game = {tick = 5000, surfaces = {surface}, players = players,
  forces = {player = {get_item_production_statistics = function() return stats end}}}
defines = {inventory = {chest = 1, roboport_robot = 1, roboport_material = 2}, events = {on_tick = 0},
  wire_connector_id = {pole_copper = 5}}
prototypes = {recipe = setmetatable({}, {__index = function(_, name)
  return {energy = 1, ingredients = {{name = "uranium-235", amount = 3}}, products = {{name = name, amount = 1}}}
end}), entity = {["electric-energy-interface"] = {electric_energy_source_prototype = {buffer_capacity = 85e6},
  get_max_energy_production = function() return 4e6 / 60 end}}}
local task = {character_id = character.unit_number, fixtures = fixtures}
remote = {call = function(_, fn)
  if fn == "task" then return task end
  if fn == "read" then return {successors = {}} end
end}
local handlers = {}
script = {on_init = function() end, on_event = function(_, fn) handlers.tick = fn end}
package.preload["dst_lib"] = function()
  return {read_input = function() return INPUT end, wire_facts = function() return {} end,
    actor_audit = function() return {valid = true, reasons = {}, seats = {{index = 1, name = "engineer"}}} end,
    write_trace = function(world_id, payload, sha) payload.world_id, payload.source_sha256 = world_id, sha TRACE = payload end}
end
return {W = W, handlers = handlers}
"""


def plain(value):
    if hasattr(value, "items"):
        items = dict(value.items())
        if items and all(isinstance(k, int) for k in items):
            return [plain(items[k]) for k in sorted(items)]
        return {k: plain(v) for k, v in items.items()}
    return value


@unittest.skipUnless(LuaRuntime, "lupa is not installed")
class ControlLuaTests(unittest.TestCase):
    def run_world(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        world = grade.worlds()[0]
        g = lua.globals()
        g.SPEC = lua.table_from(world["spec"], recursive=True)
        g.INPUT = lua.table_from({"world": world, "world_id": world["id"], "ticks": 2, "source_sha256": "ab" * 32}, recursive=True)
        env = lua.execute(WORLD)
        lua.execute(CONTROL.read_text())
        env.handlers.tick()
        env.handlers.tick()
        return plain(g.TRACE), env.W

    def test_pre_reset_scan_counts_every_inventory_and_orphans(self):
        trace, _ = self.run_world()
        site = trace["site"]
        held = {k: v for k, v in site["held"].items() if v}
        self.assertEqual(held, {"centrifuge": 1, "logistic-robot": 12, "construction-robot": 23, "transport-belt": 7, "splitter": 1,
                                "roboport": 1, "bulk-inserter": 1, "underground-belt": 4, "steel-chest": 1})
        self.assertEqual(set(site["held"]), set(grade.HELD_ITEMS))
        self.assertEqual(site["robots"], {"logistic-robot": 2, "construction-robot": 1})
        self.assertEqual(site["orphans"], ["nauvis:3,-20"])

    def test_cold_reset_normalizes_site_supply_from_prototype(self):
        _, w = self.run_world()
        supply = next(e for e in w.entities.values() if e.name == "electric-energy-interface")
        self.assertEqual((supply.electric_buffer_size, supply.power_production, supply.energy), (85e6, 4e6 / 60, 85e6))

    def test_trace_echoes_world_schedule(self):
        trace, _ = self.run_world()
        self.assertEqual(trace["schedule"], {"case": 1, "minutes": 15, "seed": 9137, "catalyst": 160})
        self.assertEqual((trace["world_id"], trace["ticks"], trace["init_tick"], trace["legacy"]), ("1", 2, 5000, False))


if __name__ == "__main__":
    unittest.main()
