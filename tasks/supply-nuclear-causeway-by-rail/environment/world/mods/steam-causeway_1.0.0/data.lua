local load = table.deepcopy(data.raw["electric-energy-interface"]["electric-energy-interface"])
load.name = "causeway-workshops"
load.localised_name = {"", "Workshops"}
load.minable = nil
load.energy_source = {
  type = "electric",
  buffer_capacity = "2MJ",
  usage_priority = "secondary-input",
  input_flow_limit = "120MW",
  output_flow_limit = "0W",
}
load.energy_production = "0W"
load.energy_usage = "0W"
data:extend{load}
