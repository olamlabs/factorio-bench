You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

**Goal:** Automate the prebuilt nuclear station so it carries the factory's changing electrical load with zero blackouts, using as few fuel cells as you can: never burn fuel the load doesn't need.

The station has one 40 MW reactor, heat pipes, four heat exchangers, eight steam turbines and four steam storage tanks. Factory demand ranges from 0 to 46 MW. It changes suddenly, with long quiet periods and spikes above the reactor's 40 MW rating that can last up to ten minutes.

Use supplied control parts to place fuel inserters connecting the fresh-fuel chest west of the reactor, the reactor, and the spent-fuel chest east of it. The reactor already reports its fuel and temperature to circuit wires; tanks can report steam.

Power your controls only from the southwest solar supply. Its grid must stay electrically separate from the turbine grid: any copper connection between them, including one a newly placed pole makes automatically, invalidates the run. Equipment powered from the turbine grid loses power whenever the station does.

Keep all supplied plant infrastructure intact. Do not craft, add generation or storage, or hand-stock, drain, or bypass the plant. Fuel must travel through your inserters from the fresh chest through the reactor to the spent chest. Picking up fuel, including by mining an inserter that is holding a cell, invalidates the run. External blueprints and the blueprint library are unavailable.

Every cell the reactor starts counts as used, including one still burning when a run ends; heat and steam left in the plant are not refunded.

Leave the station running on its own; it needs to hold up without you babysitting it. It then runs unattended through three independent load traces, each covering two shifts of quiet periods and sudden spikes. Each run starts with an empty steam bank and fresh fuel, keeping your controller settings and wires. The reactor, heat pipes and exchangers start at 800°C in trace 1 and 500°C in traces 2 and 3. The sequences below give seconds at each demand in MW, in order from startup; the offshore pump is interrupted only during the marked phase and resumes afterward.

| Trace | Load sequence (seconds × MW) |
| --- | --- |
| 1 | 120 × 0, 300 × 12, 600 × 46, 600 × 1, 300 × 30, 480 × 0.5, 90 × 46 (pump off), 330 × 46 |
| 2 | 120 × 0, 900 × 2, 240 × 44, 300 × 20, 540 × 46, 600 × 1, 90 × 46 (pump off), 270 × 46 |
| 3 | 120 × 0, 420 × 8, 480 × 46, 900 × 0, 180 × 40, 90 × 46 (pump off), 510 × 46 |

In each trace the last spike starts with a 90-second interruption of the offshore pump; the trace ends at the end of that spike. The plant must deliver all the energy the load requests in every run, including during spikes, with zero blackout ticks: a loaded tick counts as a blackout if the plant supplies less than 99% of demand.
