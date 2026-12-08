local recipes = {
  ["uranium-processing"] = {3, {{"uranium-ore", 1}}, {{"uranium-238", 4}}},
  ["kovarex-enrichment-process"] = {3, {{"uranium-235", 40}, {"uranium-238", 1}}, {{"uranium-235", 44}}},
  ["nuclear-fuel-reprocessing"] = {2, {{"depleted-uranium-fuel-cell", 1}}, {{"uranium-238", 14}}},
  ["uranium-fuel-cell"] = {3, {{"uranium-235", 1}, {"uranium-238", 3}, {"iron-plate", 1}}, {{"uranium-fuel-cell", 4}}},
  ["nuclear-fuel"] = {4, {{"uranium-235", 1}, {"uranium-238", 2}}, {{"nuclear-fuel", 1}}},
}
local function items(spec)
  local result = {}
  for _, entry in ipairs(spec) do
    result[#result+1] = {type="item", name=entry[1], amount=entry[2]}
  end
  return result
end
for name, spec in pairs(recipes) do
  local recipe = data.raw.recipe[name]
  recipe.energy_required = spec[1]
  recipe.ingredients = items(spec[2])
  recipe.results = items(spec[3])
  recipe.allow_productivity = false
end
data.raw.item["uranium-fuel-cell"].fuel_value = "1.2GJ"
data.raw.reactor["nuclear-reactor"].heat_buffer.specific_heat = "1MJ"
data.raw.boiler["heat-exchanger"].energy_consumption = "40MW"
data.raw.generator["steam-turbine"].fluid_usage_per_tick = 7
data.raw.generator["steam-turbine"].max_power_output = "40MW"

local function meter(name, priority)
  local entity = table.deepcopy(data.raw["electric-energy-interface"]["electric-energy-interface"])
  entity.name = name
  entity.localised_name = {"entity-name."..name}
  entity.minable = nil
  entity.energy_source = {
    type="electric", buffer_capacity="1MJ", usage_priority=priority,
    input_flow_limit="40MW", output_flow_limit="0W",
  }
  entity.energy_production = "0W"
  entity.energy_usage = "0W"
  return entity
end
data:extend{meter("grid-customer", "secondary-input"), meter("grid-witness", "secondary-input")}
