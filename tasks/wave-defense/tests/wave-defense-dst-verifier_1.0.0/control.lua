local dst = require("dst_lib")
local input = dst.read_input()

script.on_init(function()
  dst.write_trace(input.world_id, remote.call("dst_terminal", "observe"), input.source_sha256)
end)
