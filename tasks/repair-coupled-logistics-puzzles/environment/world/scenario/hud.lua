local BOARDS=require("boards")
local hud={}

function hud.refresh()
  local st=storage.br
  for _,p in pairs(game.players) do
    local frame=p.gui.top.gauntlet
    if frame then frame.destroy() end
    frame=p.gui.top.add{type="frame",name="gauntlet",direction="vertical",caption="Logistics puzzles"}
    for k,stage in ipairs(BOARDS.stages) do
      local run=st.run[k]
      local case=run and run.case
      frame.add{type="label",caption=k..". "..stage.name..(case and case.label and (" | "..case.label) or "")}
      for j,output in ipairs(st.world[k].outputs) do
        frame.add{type="label",caption="   "..j..". [item="..output.item.."] "..(output.enabled and "open" or "blocked").." | arrived "..run.own[j].." | foreign "..run.foreign[j]}
      end
    end
  end
end

return hud
