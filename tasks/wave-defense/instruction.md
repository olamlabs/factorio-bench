You're playing Factorio 2.0 on this Linux desktop (`DISPLAY=:99`, 1280×720) as the normal engineer using default controls. You have full internet access, and `xdotool` and `scrot` are installed — feel free to read or download anything online to assist you (docs, recipes, controls, tools, packages), and write scripts, bots, or any other programs to help you play. Game interaction goes through the display, mouse, and keyboard, which you can drive manually or with your own programs as you wish. The map editor, blueprint library, and blueprint string import/export are disabled (normal in-world copy and paste works fine).

The game automatically pauses while you think or run non-display commands, and advances while a command touches the display (plus a brief moment after) — so thinking and scripting time doesn't cost you in-game time, and a plain `sleep` won't advance the factory unless a display action is running. However, your session has a 6-hour total wall-clock time limit (you can check elapsed time with `ps -o etime= -p 1`). There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, your session ends and your factory is graded automatically from what you left off, as described below.

You have one live attempt on the running game server. Local saves, loads, and restarts don't count. The game window closes automatically if the scenario ends in defeat.

**Goal:** Defend the supplied starting rocket silo against escalating nightly attacks and win Wave Defense. The rocket must finish launching from that silo by the end of Day 20.

Destroy enemy nests and worms to earn bounty funds. Spend them in the native **Upgrades** menu as needed to sustain your defense. Use the scenario’s available recipes and technology to supply the rocket silo; research cannot be started. Surviving without launching does not complete the task.

External blueprints and the blueprint library are unavailable.
