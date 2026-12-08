local boards = {}
for i, board in ipairs(storage.boards) do
  local sources = {}
  for _, source in ipairs(board.sources) do
    local items = {}
    for name in pairs(source.contents) do items[#items + 1] = name end
    table.sort(items)
    sources[#sources + 1] = {name = source.entity.name, position = source.entity.position, items = items}
  end
  local lanes = {}
  for j, lane in ipairs(board.lanes) do
    local machines = {}
    for _, machine in ipairs(lane.machines) do
      machines[#machines + 1] = {name = machine.name, position = machine.position}
    end
    lanes[j] = {item = lane.item, sink = {name = lane.sink.name, position = lane.sink.position}, machines = machines}
  end
  boards[i] = {surface = board.surface.name, sources = sources, lanes = lanes}
end
return helpers.table_to_json({boards = boards})
