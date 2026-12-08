data.raw["furnace"]["electric-furnace"].crafting_speed = 1.4
for _, name in ipairs({"inserter-capacity-bonus-6", "inserter-capacity-bonus-7"}) do
  for _, effect in ipairs(data.raw["technology"][name].effects) do
    if effect.type == "bulk-inserter-capacity-bonus" then effect.modifier = 0 end
  end
end
