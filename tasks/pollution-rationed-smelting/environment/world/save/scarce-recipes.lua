local function keep_recipes_unavailable(event)
  local force = event.research.force
  if force ~= game.forces.player or not storage.smoke_scarce_recipes then return end
  for _, name in ipairs(storage.smoke_scarce_recipes) do
    force.recipes[name].enabled = false
  end
end

return {events = {[defines.events.on_research_finished] = keep_recipes_unavailable}}
