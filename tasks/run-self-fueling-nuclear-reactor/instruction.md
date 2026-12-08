You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

## Bring the breeder works online

Commission both yards so the plant can run on its own after you hand it over. Send freshly made uranium fuel cells and nuclear fuel to their separate dispatch chests. Keep enough U-235 in the north yard to sustain enrichment, return the reactor's spent cells to the north reprocessor, and keep the whole plant and the outside customer powered from the south reactor's steam turbine.

- **North yard:** The ore mill turns raw uranium ore into U-238. The breeder starts with one charge of U-235 and must reuse its own catalyst; no further U-235 arrives. The reprocessor turns spent cells into U-238. The U-238 exchange chest accepts both streams. The surplus outlet can read the catalyst hopper on its circuit wire. Inspect the recipes and equipment in-game; several recipes differ from vanilla.
- **South yard:** Use the cell press and nuclear fuel centrifuge for the two products. The cell buffer is upstream of the dispatch chest; the reactor needs some of the cells you make. The steam tank provides the opening charge, not a permanent source of power. The water inlet, exchanger and turbine form the existing thermal loop. The customer meter is a real load on that loop, not another power source.
- **Crossing:** The striped corridor carries material and power between the yards. Build on the paved site (tiles x=-15 through 15, y=-15 through 21). Keep machinery in the yards, with only transport, power distribution and their controls in the crossing. The full footprint of every new entity must fit. Don't alter the paving or the protected fixtures.

## The unattended shift

Live play uses up the opening catalyst, iron, and steam reserve, so don't worry if they run dry while you test — at handoff, the plant resets cleanly to that opening state with only your build, recipes, connections, and settings carried over. Both dispatch chests are outputs only.

Order sizes and the customer's draw change without notice, and raw ore stops during the drought. Deliver at least these orders to the separate dispatch chests. Keep both chests free of other items.

| Shift conditions | Uranium fuel cells | Nuclear fuel |
| --- | ---: | ---: |
| Startup ramp | 9 | 2 |
| Customer power surge | 36 | 6 |
| Ore drought | 17 | 4 |
| Steady operation | 46 | 10 |

Keep at least **40 U-235** in the north yard throughout the shift, including catalyst committed to enrichment. Complete reprocessing of at least **two** of the reactor's spent cells during the drought. A spent cell counts when its reprocessing craft finishes, even if the craft started in the previous phase. End each phase with no more than **two** spent cells whose reprocessing has not finished.

Use at least **12 U-238** from reprocessing during the drought. Recycled U-238 can come from an earlier phase; it counts as used when a recipe takes it as an ingredient, even if that recipe finishes in the next phase. The two sources are accounted for across the whole plant: use before the drought counts against recycled stock first, and during the drought only use beyond available ore-derived stock counts toward the 12.

Keep both yards and the external customer on turbine power without brownouts. The reactor can use up to **9½ cell-equivalents** over the whole shift, counting the fraction used from any cell still burning at the end.

Use the finite construction kit. Handcrafting, research, blueprint-string import, the blueprint library, Lua console commands and the map editor are unavailable. Ordinary in-world copy and paste are allowed.
