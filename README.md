# FactorioBench by [Olam Labs](https://olamlabs.ai)

<p>
  <a href="https://olamlabs.ai/research/factorio-bench"><strong>Research Post</strong></a> ·
  <a href="#leaderboard">Leaderboard</a> ·
  <a href="#running-factoriobench">Quickstart</a> ·
  <a href="multi-agent/README.md">Multi-Agent Teams</a> ·
  <a href="#task-catalog-41-tasks">Task Catalog</a> ·
  <a href="#citation">Citation</a>
</p>

[![Tasks](https://img.shields.io/badge/tasks-41-000000?style=flat-square)](#task-catalog-41-tasks)
[![Format](https://img.shields.io/badge/format-Harbor%201.4-000000?style=flat-square)](https://github.com/harbor-framework/harbor)
[![Factorio](https://img.shields.io/badge/Factorio-2.0.77-000000?style=flat-square)](#1-build-the-factorio-2077-base-image-one-time-setup)
[![License](https://img.shields.io/badge/license-Apache--2.0-000000?style=flat-square)](LICENSE)

**A frontier agent evaluation benchmark with 41 tasks in [Harbor](https://github.com/harbor-framework/harbor) format assessing systems thinking, spatial reasoning, computer use, and technical creativity through Factorio 2.0.**

> *FactorioBench has no official affiliation with Wube Software Ltd.* All intellectual property rights to Factorio belong to Wube Software Ltd., no game files or assets are included in this repo, and you must own a legitimate copy of Factorio to run FactorioBench ([setup instructions](#1-build-the-factorio-2077-base-image-one-time-setup) · [License & Factorio Notice](#license-and-factorio-notice)).

FactorioBench evaluates frontier AI agents on complex systems engineering, creative spatial reasoning, debugging, circuit logic, transport logistics, resource management, and real-time base defense under adversarial pressure across 41 distinct Factorio worlds. Each task is a self-contained scenario requiring a different style of engineering solution.

To succeed at these scenarios, agents have to combine many skills at once. This produces emergent solutions like:

- On [`build-compact-13-lane-balancer`](tasks/build-compact-13-lane-balancer/instruction.md), **Claude Opus 5.5** and **Gemini 4 Neon** went straight to the discrete math literature—finding `arXiv:2404.05472` (*"The steady-states of splitter networks"*), pairing Beneš switching-network theory with custom belt-physics simulators, and verifying ~1,500-piece junctions mathematically before building them in-game.
- On [`build-profitable-market-factory`](tasks/build-profitable-market-factory/instruction.md), **GPT-6.2 Astra** built a 146,860-configuration `uint64` bitmask floorplanner to optimize machinery placement on a rent-priced island with shifting buyer prices, plus a GUI click-compiler to automate logic-gate placement.
- On [`ration-coal-for-backup-power`](tasks/ration-coal-for-backup-power/instruction.md), **GPT-6.2 Astra** read the NeurIPS Factorio Learning Environment paper and Factorio's own game files, then compiled 12 `g++ -O3` C++ simulators to sweep steam-grid controller configurations before deploying in-game.

FactorioBench uses standard Harbor format for its tasks. We intentionally designed it so that agents run inside standard Linux containers using normal first-party agent harnesses (such as Codex, Claude Code, and Antigravity CLI)—with no custom game APIs, no modified harnesses, and no task-specific tools. Agents interact with the Factorio GUI using native Linux commands (`xdotool`, `scrot`), and any abstractions they want, they are free to build themselves on top.

Agents are given *full internet access*, just as engineers have in the real world, so they can look up documentation or papers, write scripts, download libraries, build simulators to verify their designs, and more.

Read the accompanying research post, interactive category/efficiency charts, and multi-agent findings at **[olamlabs.ai/research/factorio-bench](https://olamlabs.ai/research/factorio-bench)**.

## Leaderboard

Headline mean binary **`pass@1` (`avg@2`)** across all 41 tasks (standard Harbor protocol, 6-hour wall-clock backstop, pause-while-thinking clock, first-party harnesses where available). See the [research post](https://olamlabs.ai/research/factorio-bench) for category breakdowns, cost/time plots, and evaluation notes.

| Model | Effort | pass@1 (avg@2) | ± SE |
| --- | --- | ---: | ---: |
| **GPT-6.3 Astra** | max | **79.3%** | ± 3.2% |
| **GPT-6.2 Astra** | max | **58.5%** | ± 3.9% |
| **Claude Fable 5.2** | high | **45.1%** | ± 3.7% |
| **Gemini 4 Neon** | xhigh | **36.6%** | ± 3.9% |
| **GPT-6.2 Sol** | xhigh | **33.8%** | ± 2.4% |
| **Claude Opus 5.5** | high | **25.6%** | ± 3.2% |
| **Gemini 4 Hydrogen** | xhigh | **18.5%** | ± 2.1% |
| **Claude Sonnet 5.5** | high | **7.3%** | ± 2.4% |
| **MiniMax M4** | high | **4.9%** | ± 1.7% |
| **Claude Haiku 5.5** | high | **2.4%** | ± 1.2% |
| **Qwen4-Max** | high | **2.4%** | ± 1.2% |
| **GPT-6 Luna** | — | **0.0%** | — |
| **GLM-5.4** | — | **0.0%** | — |
| **DeepSeek v4.1 Flash** | — | **0.0%** | — |
| **Inkling-2-Small** | — | **0.0%** | — |
| **Kimi K3.1 Pro** | — | **0.0%** | — |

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

Get your username and download token from [factorio.com/profile](https://factorio.com/profile) (Steam owners: **Sign in with Steam** on [factorio.com](https://factorio.com) first, then click **Reveal** next to your token), and build `factorio-world:2.0.77` locally with [`scripts/build-base-image.py`](scripts/build-base-image.py):

```bash
export FACTORIO_USERNAME="your-factorio-username"
export FACTORIO_TOKEN="your-profile-token"   # or FACTORIO_PASSWORD
python3 scripts/build-base-image.py
```

This pulls the official `2.0.77` server and client from `factorio.com`, verifies SHA-256 checksums, and builds `factorio-world:2.0.77` with no credentials baked into the image (see [`scripts/build-base-image.py`](scripts/build-base-image.py) for `--login`, `--auth-file`, or `--client-tarball` with a local archive from [factorio.com/download/archive/2.0.77](https://factorio.com/download/archive/2.0.77)).

For remote/cloud Harbor runs, push the image once to a **private** container registry (never public) and repoint all task Dockerfiles via [`scripts/set-base-image.py`](scripts/set-base-image.py):

```bash
python3 scripts/build-base-image.py --tag registry.example.com/<your-org>/factorio-world:2.0.77 --push
python3 scripts/set-base-image.py registry.example.com/<your-org>/factorio-world:2.0.77
```

### 2. Run Tasks with Harbor

Install Harbor (`uv tool install harbor`, or `uv tool install 'harbor[modal]'` for Modal) and run a single task or the full 41-task suite (default `N = 2` attempts per task):

```bash
# Single task locally
harbor run -p tasks/automate-solar-order-mall \
  -a codex -m openai/gpt-6.2-astra --ak reasoning_effort=max

# Full 41-task suite (N = 2 attempts per task)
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

You can also run cooperative multi-agent teams (same model or mixed harnesses/models) against the exact same 41 tasks—sharing one Factorio engineer, one `DISPLAY=:99`, the same pause-while-thinking clock, and the same deterministic verifier—using [Harbor Multiagent](https://github.com/olamlabs/harbor-multiagent). [`multi-agent/job.yaml`](multi-agent/job.yaml) ships with the diverse 4-model lineup (`GPT-6.2 Sol` + `Claude Opus 5.5` + `Gemini 4 Neon` + `GPT-6.2 Astra`) from the research post that passed `build-compact-13-lane-balancer` in 64 minutes with 76 splitters. See [`multi-agent/README.md`](multi-agent/README.md) for setup, task generation, team configuration, and scoring instructions (written for both humans and coding agents).

## Scoring & Evaluation Protocol

Score any completed Harbor job directory with [`scripts/score.py`](scripts/score.py) (default `-n 2` attempts per task):

```bash
python3 scripts/score.py jobs/<your-job-dir> --verbose
python3 scripts/score.py jobs/<your-job-dir> -n 2 --strict --json report.json --csv tasks.csv
```

[`scripts/score.py`](scripts/score.py) computes the headline binary **`pass@1` (`avg@N`)** mean across all 41 tasks (missing tasks count as `0`), primary **within-task rollout SE and 95% CI** (`N/A` on single-trial runs), secondary across-task SE, and exact unbiased hypergeometric `pass@N` / `pass^N` curves. In `--strict` mode, `-n` is a minimum attempts-per-task threshold (not a sample cap), and empty or undercovered runs exit with code `2` before writing `--json` or `--csv`.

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
| [`add-circuit-line-to-live-factory`](tasks/add-circuit-line-to-live-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Build an electronic circuit line for the mill's new north-bank dispatch berth and sustain dispatch, smelting, and both science lines unattended. |
| [`automate-multi-product-order-fulfillment`](tasks/automate-multi-product-order-fulfillment/instruction.md) | Logic & Circuits | 8 GB | Commission an immutable logistics plant: dependency-aware multi-product FIFO orders, dynamic recipe control, and native alarms under overlapping faults. |
| [`automate-solar-order-mall`](tasks/automate-solar-order-mall/instruction.md) | Logic & Circuits | 8 GB | Control a two-stage three-assembler mall on a tight solar microgrid with reusable FIFO order slots, exact dispatch, bounded intermediate reserves, load shedding and automatic outage recovery. |
| [`balance-oil-refinery-cracking`](tasks/balance-oil-refinery-cracking/instruction.md) | Logic & Circuits | 8 GB | Build a circuit controller that keeps a self-powered oil refinery online and balanced through chained heavy-oil, light-oil, and petroleum-gas demand shifts. |
| [`build-circuit-factory-from-fixed-kit`](tasks/build-circuit-factory-from-fixed-kit/instruction.md) | Spatial & Belt Routing | 8 GB | Build an electronic-circuit factory on a sealed plot from a fixed kit and keep it delivering through rotating supply, sink and power shifts on a shared steam microgrid. |
| [`build-compact-13-lane-balancer`](tasks/build-compact-13-lane-balancer/instruction.md) | Spatial & Belt Routing | 8 GB | Build a lane-level throughput-unlimited 13-to-13 blue-belt balancer in a notched pad with pillars and water. Use as few splitters as you can. |
| [`build-jam-free-sushi-belt-loop`](tasks/build-jam-free-sushi-belt-loop/instruction.md) | Spatial & Belt Routing | 8 GB | Build a lossless twelve-item sushi distribution and return network that bounds circulating inventory and serves independent consumers through outages and recovery. |
| [`build-profitable-market-factory`](tasks/build-profitable-market-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 12 GB | Build and wire a small factory on a tight, priced island that sells five goods into a market whose prices and order caps keep shifting, and hand it over to run unattended. |
| [`build-uranium-enrichment-plant`](tasks/build-uranium-enrichment-plant/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Commission an empty-pad enrichment and dual-fuel plant with visible custom recipes and sustained production across bounded supply and dispatch disruptions. |
| [`chemical-rail-blackstart`](tasks/chemical-rail-blackstart/instruction.md) | Base Defense & Siege | 16 GB | Restart a rail-fed chemical works whose freight, boilers, oil wells, and bridge defenses depend on the same scarce supplies. |
| [`configure-interrupt-train-fleet`](tasks/configure-interrupt-train-fleet/instruction.md) | Rail & Logistics | 8 GB | Discover and commission a six-train, four-product shared interrupt dispatcher that survives reserved-loader outages and a coal-fed fuel-yard black start. |
| [`coupled-power-crisis-defense`](tasks/coupled-power-crisis-defense/instruction.md) | Base Defense & Siege | 8 GB | Keep the science works, ore mill, and dusk-to-first-light steel depot running unattended through a coupled power shortage and pollution-driven biter pressure. |
| [`cut-over-mines-with-one-train`](tasks/cut-over-mines-with-one-train/instruction.md) | Rail & Logistics | 8 GB | Use one freight engine to sustain a split smelter and provision both mines across staggered rail handoffs. |
| [`display-rolling-stream-statistics`](tasks/display-rolling-stream-statistics/instruction.md) | Logic & Circuits | 8 GB | Display a resettable sampled stream's epoch mean and its 15-sample rolling mean, maximum, minimum and median as signed decimals using as few combinators as possible. |
| [`expand-live-chemical-science-plant`](tasks/expand-live-chemical-science-plant/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Expand the chemical science works while both dispatch bays and the neighboring production lines stay serviceable. |
| [`finish-ore-transload-rail-yard`](tasks/finish-ore-transload-rail-yard/instruction.md) | Rail & Logistics | 8 GB | Complete a staggered mixed-cargo transload yard, sharing six compressed ore outlets and a coal-limited steam grid through changing train arrivals and competing load. |
| [`island-smelter-siege`](tasks/island-smelter-siege/instruction.md) | Base Defense & Siege | 16 GB | Keep an island smelter and its defenses supplied through a siege. |
| [`keep-rocket-silo-supplied-as-mines-dry`](tasks/keep-rocket-silo-supplied-as-mines-dry/instruction.md) | Rail & Logistics | 16 GB | Keep a rocket works supplied when finite starter seams go dry and concurrent freight and power demands strain a shared causeway. |
| [`microgrid-mall-under-siege`](tasks/microgrid-mall-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Run a FIFO mall and robot-maintained wall on a finite solar and accumulator microgrid. |
| [`multi-front-fortress-defense`](tasks/multi-front-fortress-defense/instruction.md) | Base Defense & Siege | 8 GB | Coordinate repair-pack distribution, bot coverage, and wall defenses across the south and east fronts through simultaneous raids while sustaining science and evening steel. |
| [`oil-field-fortress-defense`](tasks/oil-field-fortress-defense/instruction.md) | Base Defense & Siege | 8 GB | Protect the western oil wells and pipeline, feed the wall flamethrowers, and scale oil processing to supply steam power and plastic without interrupting science or the fixed evening steel shift. |
| [`pollution-rationed-smelting`](tasks/pollution-rationed-smelting/instruction.md) | Base Defense & Siege | 8 GB | Run the iron works, steel, magazines and research on one rate-limited coal seam with locked power and a finite module case, and keep the coal field and haul standing against pollution-driven raids, shift after shift without the engineer. |
| [`quarry-fortress-under-siege`](tasks/quarry-fortress-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Run a quarry-fed brick yard, its ammunition lifeline and a three-order Works dock through growing night raids on a locked power grid. |
| [`ration-coal-for-backup-power`](tasks/ration-coal-for-backup-power/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Choose automatic steam and load-shedding control that preserves critical power, delivers noncritical service, and stays within a finite coal budget. |
| [`regulate-nuclear-plant-load`](tasks/regulate-nuclear-plant-load/instruction.md) | Logic & Circuits | 8 GB | Control a nuclear power plant under changing load without blackouts or wasted fuel. |
| [`repair-coupled-logistics-puzzles`](tasks/repair-coupled-logistics-puzzles/instruction.md) | Spatial & Belt Routing | 8 GB | Repair four coupled logistics boards from one shared finite kit chest: an eight-way interchange, a six-item sushi sorter, a circuit lane and a cut-set balancer. |
| [`repair-miniature-factories`](tasks/repair-miniature-factories/instruction.md) | Spatial & Belt Routing | 8 GB | Repair six miniature factories with fixed kits so every workshop's primary and optional production lines run unattended from cleared buffers. |
| [`repair-science-factory-through-blackouts`](tasks/repair-science-factory-through-blackouts/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Repair a science factory and ration a shared coal stock between smelting and steam backup across repeated blackouts without collateral edits. |
| [`restore-nuclear-grid-and-science`](tasks/restore-nuclear-grid-and-science/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Restore utility science and keep the district's reactor-fed grid running without brownouts through sealed neighbouring-district load pulses on a finite receiving yard and fuel supply. |
| [`rocket-launch-under-siege`](tasks/rocket-launch-under-siege/instruction.md) | Base Defense & Siege | 8 GB | Keep rocket dispatch producing rocket parts and rocket fuel through repeated unattended raids while keeping the silo standing. |
| [`run-barrel-freight-crossdock`](tasks/run-barrel-freight-crossdock/instruction.md) | Rail & Logistics | 8 GB | Run a crossing freight network and a closed 240-barrel backhaul with demand-driven backpressure through an unseen shift of closures, surges, bank outages, and patrols. |
| [`run-mixed-feed-solar-factory`](tasks/run-mixed-feed-solar-factory/instruction.md) | Self-Sustaining Loops & Factory Repair | 16 GB | Commission a finite mixed-feed dynamic fabrication plant with shared solar-steam power. |
| [`run-self-fueling-nuclear-reactor`](tasks/run-self-fueling-nuclear-reactor/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Commission a split breeder and fuel works on a shared islanded reactor with variable demand and spent-cell recovery. |
| [`scarce-parts-rail-recovery`](tasks/scarce-parts-rail-recovery/instruction.md) | Base Defense & Siege | 8 GB | Restore the coal shuttle without spare locomotives or drills and keep every line of a rail hub supplying the smelters through power pulses and raids. |
| [`supply-nuclear-causeway-by-rail`](tasks/supply-nuclear-causeway-by-rail/instruction.md) | Rail & Logistics | 8 GB | Run an isolated Factorio steam grid and laser perimeter on finite uranium freight over a single rail crossing. |
| [`sustain-refinery-under-fading-solar`](tasks/sustain-refinery-under-fading-solar/instruction.md) | Self-Sustaining Loops & Factory Repair | 8 GB | Keep Lower Lease supplying chemical science and oil through three days of tightening solar supply. |
| [`time-smelter-inserters-for-full-batches`](tasks/time-smelter-inserters-for-full-batches/instruction.md) | Logic & Circuits | 8 GB | Clock 26 bulk output inserters from the Shift board so a furnace-limited or belt-limited smelter keeps full-hand batches and a compressed belt through changing hand capacity, furnace speed, ore supply and output backpressure. |
| [`unload-mixed-cargo-trains-without-stalls`](tasks/unload-mixed-cargo-trains-without-stalls/instruction.md) | Spatial & Belt Routing | 8 GB | Build a compact mixed-cargo wagon unloader that keeps open lanes compressed through sink stalls and limits powered quarantine on backup. |
| [`wave-defense`](tasks/wave-defense/instruction.md) | Base Defense & Siege | 8 GB | Win Factorio's Wave Defense scenario by defending your rocket silo against escalating nightly biter waves, using team bounty upgrades as needed, and launching a rocket. |
| [`weave-belts-through-narrow-strip`](tasks/weave-belts-through-narrow-strip/instruction.md) | Spatial & Belt Routing | 8 GB | Weave three independent eastbound fixed-tier belt streams through a one-tile-wide 64-tile strip using as few underground endpoints as possible. |
| [`wire-fault-alarm-load-shedding`](tasks/wire-fault-alarm-load-shedding/instruction.md) | Logic & Circuits | 12 GB | Commission a ten-panel annunciator from live circuit signals, including a rolling fault-storm counter and an acknowledge-latched escalation, and use it to drive a load-shedding power switch and a gear-factory inserter, judged tick by tick through unseen overlapping fault sequences. |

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

If you use FactorioBench in your research or evaluations, please cite it using GitHub's **Cite this repository** button ([`CITATION.cff`](CITATION.cff)) or:

```bibtex
@misc{olamlabs2026factoriobench,
  title = {FactorioBench: Open Source Benchmark For Assessing Systems Thinking, Spatial Reasoning, and Technical Creativity in AI Agents With 41 Difficult Factorio Worlds},
  author = {{Olam Labs}},
  year = {2026},
  url = {https://olamlabs.ai/research/factorio-bench}
}
```

## License and Factorio Notice

Original benchmark tasks, scripts, and documentation are licensed under **Apache-2.0** ([LICENSE](LICENSE); see [NOTICE.md](NOTICE.md)). Reference `solution/` folders are intentionally omitted from this public release to prevent evaluation contamination.

**Factorio** is proprietary software and a registered trademark of **Wube Software Ltd.** ([factorio.com](https://factorio.com)). FactorioBench is an independent open-source research benchmark by [Olam Labs](https://olamlabs.ai) and is not affiliated with, sponsored by, or endorsed by Wube Software Ltd. No Factorio binaries, source code, or copyrighted game assets are distributed in this repository—running FactorioBench requires your own legitimate Factorio license pulled directly from `factorio.com` via [`scripts/build-base-image.py`](scripts/build-base-image.py). Do not redistribute built `factorio-world` or task images to public registries, and use Factorio in accordance with [Wube's Terms of Service](https://factorio.com/terms-of-service).

[Harbor](https://github.com/harbor-framework/harbor) is created by the Harbor Framework Team under its own license.
