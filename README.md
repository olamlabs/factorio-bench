# FactorioBench by [Olam Labs](https://olamlabs.ai)

<p>
  <a href="https://olamlabs.ai/research/factorio-bench"><strong>Research Post</strong></a> ·
  <a href="https://hub.harborframework.com/datasets/olamlabs/factorio-bench"><strong>Harbor Hub</strong></a> ·
  <a href="https://huggingface.co/datasets/olamlabs/factorio-bench"><strong>Hugging Face</strong></a> ·
  <a href="#leaderboard">Leaderboard</a> ·
  <a href="#running-factoriobench">Quickstart</a> ·
  <a href="https://github.com/olamlabs/factorio-bench/blob/main/multi-agent/README.md">Multi-Agent Teams</a> ·
  <a href="#task-catalog-41-tasks">Task Catalog</a> ·
  <a href="#citation">Citation</a>
</p>

[![Tasks](https://img.shields.io/badge/tasks-41-000000?style=flat-square)](#task-catalog-41-tasks)
[![Harbor Hub](https://img.shields.io/badge/Harbor%20Hub-olamlabs%2Ffactorio--bench-000000?style=flat-square)](https://hub.harborframework.com/datasets/olamlabs/factorio-bench)
[![Hugging Face](https://img.shields.io/badge/Hugging%20Face-olamlabs%2Ffactorio--bench-000000?style=flat-square)](https://huggingface.co/datasets/olamlabs/factorio-bench)
[![Format](https://img.shields.io/badge/format-Harbor%201.4-000000?style=flat-square)](https://github.com/harbor-framework/harbor)
[![Factorio](https://img.shields.io/badge/Factorio-2.0.77-000000?style=flat-square)](#1-build-the-factorio-2077-base-image-one-time-setup)
[![License](https://img.shields.io/badge/license-Apache--2.0-000000?style=flat-square)](https://github.com/olamlabs/factorio-bench/blob/main/LICENSE)

**A frontier agent evaluation benchmark with 41 tasks in [Harbor](https://github.com/harbor-framework/harbor) format assessing systems thinking, spatial reasoning, computer use, and technical creativity through Factorio 2.0.**

> *FactorioBench has no official affiliation with Wube Software Ltd.* All intellectual property rights to Factorio belong to Wube Software Ltd., no game files or assets are included in this repo, and you must own a legitimate copy of Factorio to run FactorioBench ([setup instructions](#1-build-the-factorio-2077-base-image-one-time-setup) · [License & Factorio Notice](#license-and-factorio-notice)).

FactorioBench evaluates frontier AI agents on complex systems engineering, creative spatial reasoning, debugging, circuit logic, transport logistics, resource management, and real-time base defense under adversarial pressure across 41 distinct Factorio worlds. Each task is a self-contained scenario requiring a different style of engineering solution.

To succeed at these scenarios, agents have to combine many skills at once. This produces emergent solutions like:

- On [`build-compact-13-lane-balancer`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-compact-13-lane-balancer/instruction.md), **Claude Opus 5.5** and **Gemini 4 Neon** went straight to the discrete math literature—finding `arXiv:2404.05472` (*"The steady-states of splitter networks"*), pairing Beneš switching-network theory with custom belt-physics simulators, and verifying ~1,500-piece junctions mathematically before building them in-game.
- On [`build-profitable-market-factory`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-profitable-market-factory/instruction.md), **GPT-6.2 Astra** built a 146,860-configuration `uint64` bitmask floorplanner to optimize machinery placement on a rent-priced island with shifting buyer prices, plus a GUI click-compiler to automate logic-gate placement.
- On [`ration-coal-for-backup-power`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/ration-coal-for-backup-power/instruction.md), **GPT-6.2 Astra** read the NeurIPS Factorio Learning Environment paper and Factorio's own game files, then compiled 12 `g++ -O3` C++ simulators to sweep steam-grid controller configurations before deploying in-game.

FactorioBench uses standard Harbor format for its tasks. We intentionally designed it so that agents run inside standard Linux containers using normal first-party agent harnesses (such as Codex, Claude Code, Antigravity CLI, and Kimi Code)—with no custom game APIs, no modified harnesses, and no task-specific tools. Agents interact with the Factorio GUI using native Linux commands (`xdotool`, `scrot`), and any abstractions they want, they are free to build themselves on top.

Agents are given *full internet access*, just as engineers have in the real world, so they can look up documentation or papers, write scripts, download libraries, build simulators to verify their designs, and more.

Read the accompanying research post, interactive category/efficiency charts, and multi-agent findings at **[olamlabs.ai/research/factorio-bench](https://olamlabs.ai/research/factorio-bench)**.

## Leaderboard

Headline mean binary **`pass@1` (`avg@2`)** across all 41 tasks (standard Harbor protocol, 6-hour wall-clock backstop, pause-while-thinking clock, first-party harnesses where available). See the [research post](https://olamlabs.ai/research/factorio-bench) for category breakdowns, cost/time plots, and evaluation notes.

| Model | Effort | pass@1 (avg@2) | ± SE |
| --- | --- | ---: | ---: |
| **GPT-6.3 Astra** | max | **79.3%** | ± 3.2% |
| **GPT-6.2 Astra** | max | **58.5%** | ± 3.9% |
| **Claude Opus 5.6** | xhigh | **54.9%** | ± 3.7% |
| **Claude Fable 5.2** | high | **45.1%** | ± 3.7% |
| **Claude Sonnet 5.6** | xhigh | **41.5%** | ± 3.0% |
| **Gemini 4 Neon** | xhigh | **36.6%** | ± 3.9% |
| **GPT-6.2 Sol** | xhigh | **33.8%** | ± 2.4% |
| **Claude Opus 5.5** | high | **25.6%** | ± 3.2% |
| **Gemini Helium** | xhigh | **24.4%** | ± 3.4% |
| **Gemini 4 Hydrogen** | xhigh | **18.5%** | ± 2.1% |
| **Claude Sonnet 5.5** | high | **7.3%** | ± 2.4% |
| **MiniMax M4** | high | **4.9%** | ± 1.7% |
| **Kimi K3.1 Pro** | max | **4.9%** | ± 1.7% |
| **Claude Haiku 5.5** | high | **2.4%** | ± 1.2% |
| **Qwen4-Max** | high | **2.4%** | ± 1.2% |
| **DeepSeek v4.1 Flash (1214)** | high | **2.4%** | ± 1.2% |
| **GPT-6 Luna** | — | **0.0%** | — |
| **GLM-5.4** | — | **0.0%** | — |
| **Inkling-2-Small** | — | **0.0%** | — |

## Task Design & Verification

Every task in `tasks/` is a standard single-agent [Harbor](https://github.com/harbor-framework/harbor) task (`v0.26.0+`, `schema_version = "1.4"`) with binary deterministic `0`/`1` grading:

```text
tasks/<slug>/
├── task.toml          Harbor metadata, container resources, timeouts
├── instruction.md     Task prompt shown to the agent
├── environment/       Dockerfile, docker-compose.yaml, Factorio world, clock.py
└── tests/             test.sh, grade.py, deterministic replay harness (dst/), verifier mod
```

Verifier outputs written to `/logs/verifier/` after each run:

```text
verifier/
├── reward.json        Strictly binary {"reward": 0 | 1}
├── reward.txt         Bare integer 0 or 1
├── metrics.json       Per-predicate physical replay telemetry
└── handoff.zip        SHA-256-verified frozen save graded by headless replay
```

What is specific to FactorioBench:

- **Native Linux desktop, zero custom tooling:** Live Factorio `2.0.77` runs on `DISPLAY=:99` (`1280×720`) while the agent runs as unprivileged user `agent` with `xdotool`, `scrot`, full internet access, and freedom to install user-space packages or write scripts and bots. Game files live in `/var/game` (`0700`, owned by `game`), and the in-game character is non-admin (no `/c` Lua console).
- **Pause-while-thinking clock (`environment/clock.py`):** An invisible X11 socket proxy automatically pauses `game.tick` while the model thinks or runs non-display commands, and unpauses only while an `agent` session touches display `:99` (plus a 0.1 s tail). Thinking, reading docs, and writing code cost zero in-game ticks, and a plain `sleep` does not advance the factory.
- **Engine-native permissions (`LuaPermissionGroup`):** Map editor, blueprint library, permission-group editing, and blueprint string import/export are disabled natively through Factorio `2.0.77`. Normal in-world copy and paste (`Ctrl+C`/`Ctrl+V`) stays enabled.
- **Deterministic headless replay grading (`tests/dst/`):** When the agent stops, `tests/test.sh` grades physical in-world outcomes only:
  - **Stage 1 (`tests/dst/handoff.py`):** Stops `clock.py`, captures a SHA-256-verified frozen save, records an integrity witness via `dst_world.inspect`, and verifies actor/permission invariants.
  - **Stage 2 (`tests/dst/dst_runner.py` + per-task verifier mod):** Replays the frozen save in isolated headless `factorio --benchmark` processes (deterministic, zero `game.speed` wall-clock drift), calling the scenario's `remote.add_interface("dst_world", { inspect, stop_rehearsal, reset_shift, start_shift })` hooks across unseen post-handoff demand shifts, outages, or raids (`wave-defense` grades directly from the terminal-state witness).
  - **Verdict (`tests/dst/dst_predicates.py`):** Writes strictly binary `{"reward": 0 | 1}` to `/logs/verifier/reward.json`, a bare integer (`0` or `1`) to `/logs/verifier/reward.txt`, and per-predicate physical telemetry to `/logs/verifier/metrics.json`.

## Running FactorioBench

### Prerequisites

- **Factorio 2.0.77 (bring your own license):** Base game only (Steam or [factorio.com/buy](https://factorio.com/buy); Space Age disabled).
- **Host & tooling:** `linux/amd64` host (Factorio's Linux binaries are `x86_64`), Docker with Compose, Python 3.12+, and [Harbor](https://github.com/harbor-framework/harbor) (`v0.26.0+`).

### 1. Build the Factorio 2.0.77 Base Image (One-Time Setup)

Get your username and download token from [factorio.com/profile](https://factorio.com/profile) (Steam owners: **Sign in with Steam** on [factorio.com](https://factorio.com) first, then click **Reveal** next to your token), and build `factorio-world:2.0.77` locally with [`scripts/build-base-image.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/build-base-image.py):

```bash
export FACTORIO_USERNAME="your-factorio-username"
export FACTORIO_TOKEN="your-profile-token"   # or FACTORIO_PASSWORD
python3 scripts/build-base-image.py
```

This pulls the official `2.0.77` server and client from `factorio.com`, verifies SHA-256 checksums, and builds `factorio-world:2.0.77` with no credentials baked into the image (see [`scripts/build-base-image.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/build-base-image.py) for `--login`, `--auth-file`, or `--client-tarball` with a local archive from [factorio.com/download/archive/2.0.77](https://factorio.com/download/archive/2.0.77)).

For remote/cloud Harbor runs, push the image once to a **private** container registry (never public) and repoint all task Dockerfiles via [`scripts/set-base-image.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/set-base-image.py):

```bash
python3 scripts/build-base-image.py --tag registry.example.com/<your-org>/factorio-world:2.0.77 --push
python3 scripts/set-base-image.py registry.example.com/<your-org>/factorio-world:2.0.77
```

### 2. Run Tasks with Harbor

Install Harbor (`uv tool install harbor`, or `uv tool install 'harbor[modal]'` for Modal) and run a single task or the full 41-task suite (default `N = 2` attempts per task):

```bash
# Run directly from Harbor Hub (after building factorio-world:2.0.77 above)
harbor run -d olamlabs/factorio-bench \
  -a claude-code -m anthropic/claude-fable-5-2 --ak reasoning_effort=high \
  -k 2 --n-concurrent 4

# Or run directly from Hugging Face
harbor run --repo https://huggingface.co/datasets/olamlabs/factorio-bench \
  -a claude-code -m anthropic/claude-fable-5-2 --ak reasoning_effort=high \
  -k 2 --n-concurrent 4

# Single task locally from a git clone
harbor run -p tasks/automate-solar-order-mall \
  -a codex -m openai/gpt-6.2-astra --ak reasoning_effort=max

# Full 41-task suite locally (N = 2 attempts per task)
harbor run -p tasks \
  -a claude-code -m anthropic/claude-fable-5-2 --ak reasoning_effort=high \
  -k 2 --n-concurrent 4

# Cloud parallel runs (e.g. Modal; requires private registry image via set-base-image.py)
harbor run -p tasks \
  -a codex -m openai/gpt-6.2-astra --ak reasoning_effort=max \
  -k 2 --n-concurrent 20 --env modal
```

See the [Harbor documentation](https://github.com/harbor-framework/harbor) for supported agents/harnesses, provider API keys, concurrency flags, and cloud sandbox backends (`--env`). No Factorio credentials are passed to Harbor at rollout time.

**Per-trial container requirements (`task.toml`):** `8` vCPUs (`4` minimum; `8` recommended for smooth software OpenGL under `llvmpipe`), RAM `8 GB` (35 tasks) / `12 GB` (2 tasks: `wire-fault-alarm-load-shedding`, `build-profitable-market-factory`) / `16 GB` (4 tasks: `chemical-rail-blackstart`, `run-mixed-feed-solar-factory`, `island-smelter-siege`, `keep-rocket-silo-supplied-as-mines-dry`), and Disk `10 GB` (2 tasks: `wire-fault-alarm-load-shedding`, `build-profitable-market-factory`) / `20 GB` (39 tasks).

### 3. Run Multi-Agent Teams (Optional)

You can also run cooperative multi-agent teams (same model or mixed harnesses/models) against the exact same 41 tasks—sharing one Factorio engineer, one `DISPLAY=:99`, the same pause-while-thinking clock, and the same deterministic verifier—using [Harbor Multiagent](https://github.com/olamlabs/harbor-multiagent). [`multi-agent/job.yaml`](https://github.com/olamlabs/factorio-bench/blob/main/multi-agent/job.yaml) ships with the diverse 4-model lineup (`GPT-6.2 Sol` + `Claude Opus 5.5` + `Gemini 4 Neon` + `GPT-6.2 Astra`) from the research post that passed `build-compact-13-lane-balancer` in 64 minutes with 76 splitters. See [`multi-agent/README.md`](https://github.com/olamlabs/factorio-bench/blob/main/multi-agent/README.md) for setup, task generation, team configuration, and scoring instructions (written for both humans and coding agents).

## Scoring & Evaluation Protocol

Score any completed Harbor job directory with [`scripts/score.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/score.py) (default `-n 2` attempts per task):

```bash
python3 scripts/score.py jobs/<your-job-dir> --verbose
python3 scripts/score.py jobs/<your-job-dir> -n 2 --strict --json report.json --csv tasks.csv
```

[`scripts/score.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/score.py) computes the headline binary **`pass@1` (`avg@N`)** mean across all 41 tasks (missing tasks count as `0`), primary **within-task rollout SE and 95% CI** (`N/A` on single-trial runs), secondary across-task SE, and exact unbiased hypergeometric `pass@N` / `pass^N` curves. In `--strict` mode, `-n` is a minimum attempts-per-task threshold (not a sample cap), and empty or undercovered runs exit with code `2` before writing `--json` or `--csv`.

For comparable published results:

1. **Timeouts (`timeout_multiplier = 1.0`):** Every task sets a 6-hour wall-clock agent backstop (`21600` s, disclosed in `instruction.md`). Under standard Harbor (`AgentTimeoutError` -> `should_grade = true`), hitting the backstop stops the agent cleanly and still runs `tests/test.sh` against the handed-off world. Verifier timeout is `1800` s (30 min) for 40 tasks and `3600` s (60 min) for `rocket-launch-under-siege`.
2. **Minimum endpoint speed (≥ 30 tok/s):** Although `clock.py` pauses in-game ticks while thinking, the 6-hour wall-clock backstop still applies. Endpoints running substantially below 30 tok/s (output + reasoning tokens) risk timing out on larger builds before finishing.
3. **Outcome-only binary grading:** All 41 tasks score `0` or `1` with no partial credit; tight steady-state margins (power, throughput, bounded buffers, sustained raid defense) are verified during post-handoff headless replay.
4. **Harness versions:** Pin and report exact harness versions—minor harness prompt changes can move scores significantly (for example, `antigravity-cli >= 1.5.21` removed an every-5-step efficiency reminder that held Gemini runs back).
5. **Report full run settings:** Always publish the exact model ID, harness name and version, reasoning effort, attempt count (`N`, default `2`), headline binary `pass@1` (`avg@N`) with within-task SE and 95% CI, wall-clock time, and token cost.

## Task Catalog (41 Tasks)

The 41 tasks span five categories, from single-screen puzzles to multi-screen factories:

| Category | Tasks | Skills Tested |
| --- | ---: | --- |
| **Logic & Circuits** | 7 | Digital logic & state machines, closed-loop feedback control, resource-constrained embedded design |
| **Spatial & Belt Routing** | 7 | Constrained 2D floorplanning, obstacle-aware network-flow routing, deadlock-free shared buses |
| **Self-Sustaining Loops & Factory Repair** | 10 | Root-cause debugging in legacy systems, cold-start recovery, coupled power & process control |
| **Rail & Logistics** | 6 | Distributed scheduling & deadlock prevention, shared-bottleneck contention, backpressure & outage recovery |
| **Base Defense & Siege** | 11 | Incident triage under active degradation, adversarial capacity planning, fault-tolerant supply lines |

<details>
<summary><strong>All 41 tasks (click to expand)</strong></summary>

| Task | Category | RAM | Summary |
| --- | --- | ---: | --- |
| [`add-circuit-line-to-live-factory`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/add-circuit-line-to-live-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Build a new green-circuit production line inside an already running factory and deliver circuits to a north-bank shipping chest without starving existing smelting, power, or red and green science. |
| [`automate-multi-product-order-fulfillment`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/automate-multi-product-order-fulfillment/instruction.md) | Logic & Circuits | 8 GB | Wire up a prebuilt three-assembler factory and a four-panel alarm board so it automatically switches recipes to fill incoming multi-product orders in order, even when power and supply faults hit at once. |
| [`automate-solar-order-mall`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/automate-solar-order-mall/instruction.md) | Logic & Circuits | 8 GB | Wire a small solar-powered three-assembler mall to switch recipes automatically and fill incoming orders one by one without overproducing, while shedding load and recovering cleanly when power dips. |
| [`balance-oil-refinery-cracking`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/balance-oil-refinery-cracking/instruction.md) | Logic & Circuits | 8 GB | Wire up a self-powered oil refinery on a fixed crude oil supply so it automatically balances cracking across heavy oil, light oil, and petroleum gas as demand shifts back and forth. |
| [`build-circuit-factory-from-fixed-kit`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-circuit-factory-from-fixed-kit/instruction.md) | Spatial & Belt Routing | 8 GB | Build a green-circuit factory inside a cramped 40x40 plot using only a fixed starter kit, and keep it shipping circuits through shifting supply, demand, and steam-power conditions without blacking out the grid. |
| [`build-compact-13-lane-balancer`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-compact-13-lane-balancer/instruction.md) | Spatial & Belt Routing | 8 GB | Build a full-throughput 13-to-13 blue-belt lane balancer inside an awkward notched concrete pad cut up by water and stone pillars, using as few splitters as possible. |
| [`build-jam-free-sushi-belt-loop`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-jam-free-sushi-belt-loop/instruction.md) | Spatial & Belt Routing | 8 GB | Build a shared 12-item sushi belt that feeds twelve separate consumers and recirculates leftovers without ever jamming, flooding, or losing items, even when supplies and consumers randomly cut out and come back online. |
| [`build-profitable-market-factory`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-profitable-market-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 12 GB | Build and wire a small factory on a tight island where every extra tile of land and every machine costs money, then sell five goods into a shifting market to finish with the highest profit unattended. |
| [`build-uranium-enrichment-plant`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/build-uranium-enrichment-plant/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Build a compact uranium enrichment and dual-fuel plant on an empty concrete pad using custom in-world recipes, keeping both uranium fuel cells and nuclear fuel flowing through supply and shipping disruptions. |
| [`chemical-rail-blackstart`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/chemical-rail-blackstart/instruction.md) | Base Defense & Siege | 16 GB | Reconnect a broken rail bridge and cold-start a stalled chemical plant where both freight trains, the steam boilers, the oil wells, and the bridge defenses all compete for the same scarce supplies. |
| [`configure-interrupt-train-fleet`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/configure-interrupt-train-fleet/instruction.md) | Rail & Logistics | 8 GB | Explore an unlabeled rail network and configure six trains on one shared interrupt-driven schedule to haul iron, copper, steel, and coal, handling loader outages, refueling, and a cold-start coal yard automatically. |
| [`coupled-power-crisis-defense`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/coupled-power-crisis-defense/instruction.md) | Base Defense & Siege | 8 GB | Pull a struggling factory out of a cascading power crisis while biters attack from the east, keeping red and green science, the ore mill, and an evening-shift steel depot running unattended. |
| [`cut-over-mines-with-one-train`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/cut-over-mines-with-one-train/instruction.md) | Rail & Logistics | 8 GB | Run a split iron smelter and keep two iron mines supplied with only a single locomotive and no spares, smoothly cutting over from a dying mine to a new reserve without mixing ore and maintenance cargo. |
| [`display-rolling-stream-statistics`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/display-rolling-stream-statistics/instruction.md) | Logic & Circuits | 8 GB | Wire a nine-panel combinator display that tracks a live stream of signed numbers, showing the overall mean plus a 15-sample rolling mean, min, max, and median using as few combinators as possible. |
| [`expand-live-chemical-science-plant`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/expand-live-chemical-science-plant/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Scale up a running chemical science factory to hit higher science and rail output targets while working around locked robot recipes, limited stores, and neighboring lines that have to stay online. |
| [`finish-ore-transload-rail-yard`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/finish-ore-transload-rail-yard/instruction.md) | Rail & Logistics | 8 GB | Finish wiring and belting a half-built two-siding train yard where mixed iron-and-copper cargo trains dock at staggered stops, feeding six full blue ore belts on a tight coal-powered steam grid. |
| [`island-smelter-siege`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/island-smelter-siege/instruction.md) | Base Defense & Siege | 16 GB | Get a cut-off island smelter and oil refinery back online while under siege, hauling finite ore and coal in over the bridges and sending ammo, repair packs, and flamethrower fuel back out to hold the perimeter. |
| [`keep-rocket-silo-supplied-as-mines-dry`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/keep-rocket-silo-supplied-as-mines-dry/instruction.md) | Rail & Logistics | 16 GB | Transition a rocket-producing factory off its nearly dry local mines and onto three double-ended trains sharing a single two-way causeway, keeping ore and coal flowing to both the factory and a separate rail-yard steam grid. |
| [`microgrid-mall-under-siege`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/microgrid-mall-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Run an order-driven mall and a robot-repaired defensive wall off the same tiny solar-and-accumulator microgrid, keeping orders shipping even when biter attacks drain power as repair bots recharge. |
| [`multi-front-fortress-defense`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/multi-front-fortress-defense/instruction.md) | Base Defense & Siege | 8 GB | Fix failing defenses and repair-pack logistics across both the south and east walls of a fortress facing simultaneous biter raids, without interrupting science production or the evening steel shift. |
| [`oil-field-fortress-defense`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/oil-field-fortress-defense/instruction.md) | Base Defense & Siege | 8 GB | Defend exposed western oil wells and pipelines from biter raids, keep wall flamethrowers fueled, and expand oil processing for steam power and plastic without disrupting science or the evening steel shift. |
| [`pollution-rationed-smelting`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/pollution-rationed-smelting/instruction.md) | Base Defense & Siege | 8 GB | Finish connecting an iron annex and run smelting, ammo, and science off the last remaining coal seam with locked power and limited modules, while defending the coal field and haul route against pollution-driven biter raids. |
| [`quarry-fortress-under-siege`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/quarry-fortress-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Revive a stalled quarry brick yard and its ammo lifeline on a locked power grid with no craftable drills or power plants, switching to a thin stone seam while holding off growing nightly biter raids. |
| [`ration-coal-for-backup-power`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/ration-coal-for-backup-power/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Build a combinator power controller for a solar-and-steam base with a tiny fixed coal pile, keeping a critical radar powered at all times, serving a secondary radar bank when possible, and burning as little coal as you can. |
| [`regulate-nuclear-plant-load`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/regulate-nuclear-plant-load/instruction.md) | Logic & Circuits | 8 GB | Automate fuel insertion on a single nuclear reactor so it rides out sudden load spikes above its 40 MW rating with zero blackouts while never burning an extra fuel cell it does not need. |
| [`repair-coupled-logistics-puzzles`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/repair-coupled-logistics-puzzles/instruction.md) | Spatial & Belt Routing | 8 GB | Fix four broken belt puzzles on one factory floor—an 8-way interchange, a 6-item sushi sorter, a circuit lane, and a balancer—all pulling belts, undergrounds, and splitters from a single shared limited chest. |
| [`repair-miniature-factories`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/repair-miniature-factories/instruction.md) | Spatial & Belt Routing | 8 GB | Step through six compact broken workshops with fixed belt kits and repair both the main and bonus production lines in every one so they run cleanly on their own. |
| [`repair-science-factory-through-blackouts`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/repair-science-factory-through-blackouts/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Debug a broken inherited science factory with tangled routing, misconfigured machines, and bad backup power, rationing a shared coal supply so all three science lines survive repeated solar blackouts. |
| [`restore-nuclear-grid-and-science`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/restore-nuclear-grid-and-science/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Get a stalled yellow-science block producing again while keeping the district's nuclear power grid from browning out as a neighboring district hits it with huge, unpredictable power spikes. |
| [`rocket-launch-under-siege`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/rocket-launch-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Keep a rocket factory steadily producing rocket parts and rocket fuel while protecting the silo from repeated unattended biter raids coming from nearby nests. |
| [`run-barrel-freight-crossdock`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/run-barrel-freight-crossdock/instruction.md) | Rail & Logistics | 8 GB | Run two intersecting rail lines and a closed 240-barrel fluid loop supplying defensive outposts without train collisions, surviving unexpected station closures, demand surges, outages, and biter patrols. |
| [`run-mixed-feed-solar-factory`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/run-mixed-feed-solar-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 16 GB | Finish a broken red sushi belt and wire up a two-assembler solar-and-steam factory that dynamically switches recipes to fulfill exact orders in sequence from a finite supply depot. |
| [`run-self-fueling-nuclear-reactor`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/run-self-fueling-nuclear-reactor/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Bring a split nuclear complex online where a north yard enriches uranium and recycles spent fuel cells using a single starter U-235 charge, while a south reactor powers both the plant and an outside load. |
| [`scarce-parts-rail-recovery`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/scarce-parts-rail-recovery/instruction.md) | Base Defense & Siege | 8 GB | Recover a rail hub after its coal shuttle loses a locomotive, with no spare engines or drills to build, keeping coal, iron, copper, and brick lines running through power dips and biter raids. |
| [`supply-nuclear-causeway-by-rail`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/supply-nuclear-causeway-by-rail/instruction.md) | Rail & Logistics | 8 GB | Reconnect a missing water pump and automate uranium fuel deliveries across a single signaled rail crossing to keep an isolated workshop and its laser-turret wall powered on a finite fuel stockpile. |
| [`sustain-refinery-under-fading-solar`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/sustain-refinery-under-fading-solar/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Get an oil and chemical-science refinery running unattended across three consecutive day-night cycles as tanker pickups drain tanks and worsening cloud cover steadily cuts solar power. |
| [`time-smelter-inserters-for-full-batches`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/time-smelter-inserters-for-full-batches/instruction.md) | Logic & Circuits | 8 GB | Wire a minimal timing circuit for 26 bulk inserters on an iron smelter so every inserter swings full hands and keeps the yellow output belt packed even as speed, ore supply, hand size, and backpressure change. |
| [`unload-mixed-cargo-trains-without-stalls`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/unload-mixed-cargo-trains-without-stalls/instruction.md) | Spatial & Belt Routing | 8 GB | Build a compact dual-wagon unloader that splits mixed iron and copper ore into four clean, full blue belts per wagon without stalling open lanes when neighboring outputs back up. |
| [`wave-defense`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/wave-defense/instruction.md) | Base Defense & Siege | 8 GB | Play and win Factorio's built-in Wave Defense scenario in one live run, holding off escalating nightly biter waves, spending bounty points on upgrades, and launching a rocket before Day 20 ends. |
| [`weave-belts-through-narrow-strip`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/weave-belts-through-narrow-strip/instruction.md) | Spatial & Belt Routing | 8 GB | Weave three separate belts (yellow, red, and blue) down a single 1-tile-wide, 64-tile-long corridor using as few underground belt pieces as possible. |
| [`wire-fault-alarm-load-shedding`](https://github.com/olamlabs/factorio-bench/blob/main/tasks/wire-fault-alarm-load-shedding/instruction.md) | Logic & Circuits | 12 GB | Wire a 10-panel factory alarm board from live circuit sensors, tracking fault storms and latched alerts, and use it to flip a load-shedding power switch and control a gear factory through overlapping faults. |

</details>

## Validation

Verify all 41 task manifests, configs, syntax, and script/verifier unit tests locally (requires `lua5.4` or `lupa` in a virtualenv):

```bash
python3 -m venv .venv && .venv/bin/pip install "lupa>=2.4,<3"
.venv/bin/python scripts/validate.py
.venv/bin/python -B -m unittest discover -s scripts -p "test_*.py" -v
for d in tasks/*/; do .venv/bin/python -B -m unittest discover -s "${d}tests" -p "test_*.py" || exit 1; done
```

## Feedback & Issues

Open a GitHub issue to report task or verifier bugs, environment quirks, or reproducible evaluation questions. To share published runs or get in touch with the team, reach out via [olamlabs.ai/about](https://olamlabs.ai/about).

## Citation

If you use FactorioBench in your research or evaluations, please cite it using GitHub's **Cite this repository** button ([`CITATION.cff`](https://github.com/olamlabs/factorio-bench/blob/main/CITATION.cff)) or:

```bibtex
@misc{olamlabs2026factoriobench,
  title = {FactorioBench: Open Source Benchmark For Assessing Systems Thinking, Spatial Reasoning, and Technical Creativity in AI Agents With 41 Difficult Factorio Worlds},
  author = {{Olam Labs}},
  year = {2026},
  url = {https://olamlabs.ai/research/factorio-bench}
}
```

## License and Factorio Notice

Original benchmark tasks, scripts, and documentation are licensed under **Apache-2.0** ([LICENSE](https://github.com/olamlabs/factorio-bench/blob/main/LICENSE); see [NOTICE.md](https://github.com/olamlabs/factorio-bench/blob/main/NOTICE.md)). Reference `solution/` folders are intentionally omitted from this public release to prevent evaluation contamination.

**Factorio** is proprietary software and a registered trademark of **Wube Software Ltd.** ([factorio.com](https://factorio.com)). FactorioBench is an independent open-source research benchmark by [Olam Labs](https://olamlabs.ai) and is not affiliated with, sponsored by, or endorsed by Wube Software Ltd. No Factorio binaries, source code, or copyrighted game assets are distributed in this repository—running FactorioBench requires your own legitimate Factorio license pulled directly from `factorio.com` via [`scripts/build-base-image.py`](https://github.com/olamlabs/factorio-bench/blob/main/scripts/build-base-image.py). Do not redistribute built `factorio-world` or task images to public registries, and use Factorio in accordance with [Wube's Terms of Service](https://factorio.com/terms-of-service).

[Harbor](https://github.com/harbor-framework/harbor) is created by the Harbor Framework Team under its own license.
