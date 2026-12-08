You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

Weave three independent eastbound streams across the cyan-outlined, one-tile-wide, 64-tile strip using as few underground endpoints as possible. Count all endpoints, including pad and unused pieces, but not surface belts.

Build only on tile row y=0, x=−2 through 67 (central strip x=1–64). Centres are `(x+0.5,0.5)`. Connect matching underground input/output pads:

| Stream/tier | Input x | Output x |
| --- | --- | --- |
| Blue/express | −2 | 67 |
| Red/fast | −1 | 66 |
| Yellow/normal | 0 | 65 |

Use each route's matching underground tier and any supplied surface-belt tier. Only east-facing belts and undergrounds are allowed, without circuit control. Use supplied materials and personal robots; keep your engineer on the central platform, walls and terrain intact, and no unfinished ghosts.

Crafting, external blueprints and the blueprint library are unavailable.

Inputs supply 3.75 items/s each. After belt contents are cleared, deliver all three streams concurrently without mixing.
