local mod_gui = require("mod-gui")
require("util")

local gui = {}

local function frame_flow(player) return mod_gui.get_frame_flow(player) end
local function button_flow(player) return mod_gui.get_button_flow(player) end

local function destroy(parent, name)
  if parent[name] then parent[name].destroy() end
end

function gui.build_mode(player)
  destroy(button_flow(player), "tightspot_reload")
  destroy(frame_flow(player), "tightspot_progress_frame")
  if not button_flow(player).tightspot_start then
    button_flow(player).add{type = "button", name = "tightspot_start", caption = {"start"}, style = mod_gui.button_style}
  end
end

function gui.run_mode(player, speed)
  destroy(button_flow(player), "tightspot_start")
  if not button_flow(player).tightspot_reload then
    button_flow(player).add{type = "button", name = "tightspot_reload", caption = {"reload"}, style = mod_gui.button_style}
  end
  destroy(frame_flow(player), "tightspot_progress_frame")
  local frame = frame_flow(player).add{type = "frame", name = "tightspot_progress_frame", style = mod_gui.frame_style,
    caption = {"progress"}, direction = "vertical"}
  local inner = frame.add{type = "frame", direction = "vertical", style = "inside_shallow_frame"}
  inner.style.padding = 4
  local table = inner.add{type = "table", column_count = 1, style = "bordered_table"}
  storage.progress_bar = table.add{type = "progressbar", style = "electric_satisfaction_statistics_progressbar"}
  storage.progress_bar.style.horizontally_stretchable = true
  storage.speed_label = table.add{type = "label", caption = {"", {"speed"}, {"colon"}, " ", speed}}
  local controls = table.add{type = "flow"}
  controls.add{type = "button", caption = "+", name = "tightspot_faster"}
  controls.add{type = "button", caption = "-", name = "tightspot_slower"}
end

function gui.init(player)
  local frame = frame_flow(player).add{type = "frame", name = "tightspot_frame", style = mod_gui.frame_style,
    caption = {"tight-spot"}, direction = "vertical"}
  local inner = frame.add{type = "frame", style = "inside_shallow_frame", direction = "vertical"}
  inner.style.padding = 4
  local table = inner.add{type = "table", column_count = 1, style = "bordered_table"}
  local flow = table.add{type = "flow", direction = "vertical"}
  flow.add{type = "label", caption = {"money"}, style = "caption_label"}
  local money = flow.add{type = "table", column_count = 2}
  money.add{type = "label", caption = {"", {"balance"}, {"colon"}}}
  storage.balance_label = money.add{type = "label", caption = "0"}
  local demand = table.add{type = "flow", direction = "vertical"}
  demand.add{type = "label", caption = {"demand"}, style = "caption_label"}
  for _, item in ipairs({"iron-gear-wheel", "electronic-circuit", "inserter", "automation-science-pack", "fast-inserter"}) do
    local row = demand.add{type = "flow"}
    row.add{type = "sprite", sprite = "item/" .. item, style = "small_text_image"}
    row.add{type = "label", caption = prototypes.item[item].localised_name}
  end
  gui.build_mode(player)
end

function gui.balance(value)
  storage.balance_label.caption = util.format_number(value)
end

function gui.progress(fraction, speed)
  storage.progress_bar.value = fraction
  storage.progress_bar.caption = {"", {"time"}, {"colon"}, " ", util.formattime(math.floor(fraction * 36000))}
  storage.speed_label.caption = {"", {"speed"}, {"colon"}, " ", speed}
end

return gui
