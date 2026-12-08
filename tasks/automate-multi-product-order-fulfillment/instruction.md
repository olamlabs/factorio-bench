You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Commission the circuit controller and four-panel alarm board for this logistics plant.

Use the supplied kit only: no manual item transfers, modules, or added production/transport. Preserve prebuilt hardware, logistics/transport settings, timetable, and power wiring. Configure circuits on assemblers, chests, accumulator, and stops; extend signals/power from the eastern control grid without bridging the production power switch. Leave the original engineer connected. Blueprint string import and the blueprint library are unavailable; you can still copy builds in this world.

Use **Set recipe** to cover these recipes across the three assemblers: `iron-gear-wheel`, `electronic-circuit`, `wooden-chest`, `inserter`, `transport-belt`, and `assembling-machine-1`.

- Four isolated steel manifests between plant and eastern pad encode bills as product counts and IDs as `iron-stick` counts. Slots are reused, not priority-ranked. The fifth chest below records the last accepted ID in iron sticks. These are read-only data, not supplies.
- Fulfill every complete bill in ascending ID order. The receiver takes products from the central requester, product-output chests, and ingredient-return chests, then advances the receipt.
- Choose final-good recipes only when their ingredients are available in the central requester; replenish intermediate gears and circuits as needed. Only the oldest open bill counts as demand. Whenever you make more of a product and at the end of the shift, its outstanding stock cannot exceed the amount that bill requests plus the reserve allowance: 36 each for iron gears and electronic circuits, and 12 each for the other four products. Count everything produced minus what was consumed or delivered, including items that haven't reached a chest. If no bill is open, only the reserve allowances apply. A bill still open at the end of the shift counts as unfinished service, even if you made some of its products.
- Make no final goods the oldest open bill doesn't request. The only exception is up to 8 more of each final good requested by the just-accepted bill, for up to 300 game ticks after acceptance and still within the stock caps.

Give each alarm its own panel, showing the exact text/item icon when active, otherwise blank with no icon. Update each alarm within **5 game ticks** after its physical condition changes (within **4 game ticks** after the shuttle train arrives to clear `TRAIN STALLED`, which must remain clear up to 1,800 ticks without a train):

| Physical condition | Text | Item icon |
| --- | --- | --- |
| Production-grid accumulator `A < 20` | `LOW POWER` | Accumulator |
| `North wood`: time since last positive stopped-train signal `T` exceeds 1800 game ticks | `TRAIN STALLED` | Locomotive |
| Southern shuttle unloading passive-provider chest has zero wood | `WOOD EMPTY` | Wood |
| Three red product-output chests together hold 7200 coal | `OUTPUT FULL` | Coal |

**Restart demo** resets buffers, recipes, orders, supplies, and faults, preserving your circuits without replenishing your kit. Leave the controller to fulfill every bill and run the alarms unattended through fresh starts with empty product and intermediate buffers, cleared recipes, overlapping orders, temporary faults, and recovery.
