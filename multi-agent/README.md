# Multi-Agent Teams on FactorioBench

Run cooperative multi-agent teams against the **exact same 41 FactorioBench tasks**—same world, same single engineer, same pause-while-thinking clock, and same deterministic verifier—so team runs compare apples-to-apples against single-agent runs.

This folder contains the templates, generator, and job config needed to build and run multi-agent tasks with [Harbor Multiagent](https://github.com/olamlabs/harbor-multiagent).

## Architecture (Shared Engineer)

Each generated multi-agent task runs as a Docker Compose project with:

- **`main`**: The unmodified FactorioBench Factorio `2.0.77` server, single GUI client (`DISPLAY=:99`, `1280×720`), pause-on-think `clock.py`, and deterministic DST verifier (`tests/grade.py`).
- **`comms`**: A lightweight HTTP message board (`http://comms:8080/messages`) backed by `/shared/chat.jsonl` inside the shared `/shared` volume. Archived to `artifacts/comms/chat.jsonl` on every trial.
- **`seat-1` … `seat-N`**: Lightweight Ubuntu 24.04 containers (`uid 1000`, `pid: "service:main"`) mounting `main`'s `/tmp/.X11-unix` and `/shared`, with `xdotool`, `scrot`, `xclip`, and `python-xlib`.

Because every seat shares `main`'s PID namespace and `uid 1000`, `clock.py` tracks X11 commands from any seat identically to solo play: thinking, chatting, and running local scripts or solvers cost zero in-game ticks, while any seat touching `DISPLAY=:99` unpauses the shared clock. Play ends when all seats stop (or at the shared 6-hour wall-clock backstop), and `tests/test.sh` grades the handed-off world once in `main`.

## Prerequisites

1. **Factorio `2.0.77` base image:** Complete [Step 1 of the root README](../README.md#1-build-the-factorio-2077-base-image-one-time-setup) (`scripts/build-base-image.py`).
   - If you use a private container registry for remote runs, run `scripts/set-base-image.py <your-image>` **before** generating multi-agent tasks so generated `environment/Dockerfile`s inherit that base image.
2. **Harbor Multiagent:** Install the multi-agent Harbor runner (single-agent upstream Harbor does not support `[agents.<service>]` seats):
   ```bash
   uv tool install git+https://github.com/olamlabs/harbor-multiagent
   ```

## Step 1: Generate Multi-Agent Task(s)

Run [`multi-agent/generate.py`](generate.py) from the repository root. Generated tasks are written to `multi-agent/tasks/` (gitignored) so the 41 canonical single-agent tasks in `tasks/` remain untouched.

```bash
# One task, 4 seats (default)
python3 multi-agent/generate.py build-compact-13-lane-balancer

# Specific tasks with a 2-agent team
python3 multi-agent/generate.py --seats 2 build-compact-13-lane-balancer weave-belts-through-narrow-strip

# All 41 tasks with a 4-agent team
python3 multi-agent/generate.py --all --seats 4

# Regenerate after changing seat count, resources, or base image
python3 multi-agent/generate.py --all --seats 3 --force
```

Resource flags (defaults sized for a 4-agent team running local scripts/solvers alongside Factorio):
- `--seats N` (default `4`, minimum `2`)
- `--cpus N` (default `16`)
- `--memory-mb N` (default `32768`)
- `--storage-mb N` (default `65536`)
- `--output PATH` (default `multi-agent/tasks`)
- `--force` (overwrite existing generated task folders)

## Step 2: Configure Your Team (`job.yaml`)

Edit [`multi-agent/job.yaml`](job.yaml) (or copy it to your own config file):

1. **Match `participants` to `--seats`:** List one entry for every generated seat (`seat-1` … `seat-N`). Harbor Multiagent rejects a launch if any required seat has no participant or if a participant names an unknown seat.
2. **Choose models & harnesses:** Teams can be homogeneous (same model/harness in every seat) or heterogeneous (mix `codex`, `claude-code`, `antigravity-cli`, `gemini-cli`, or any Harbor-supported agent across seats). Each participant's `model_api_key_name` names the environment variable exported in your shell.
3. **Select tasks:** Set `tasks:` to a single generated task path (`multi-agent/tasks/<slug>`) or the entire folder (`multi-agent/tasks`) to run all generated tasks.
4. **Select environment backend:** Any Harbor environment that supports Docker Compose works (`docker`, `podman`, `gke`, `daytona`, `ec2`, or `modal` with `environment.kwargs: {modal_vm_runtime: true}`). E2B's standard Dockerfile backend does not support Compose tasks.

Example heterogeneous 4-agent team (`--seats 4`, matching [`multi-agent/job.yaml`](job.yaml)):

```yaml
participants:
  - seat: seat-1
    name: codex
    model_name: openai/gpt-6.2-sol
    model_api_key_name: OPENAI_API_KEY
    kwargs:
      reasoning_effort: high
      reasoning_summary: auto
  - seat: seat-2
    name: claude-code
    model_name: anthropic/claude-opus-5-5
    model_api_key_name: ANTHROPIC_API_KEY
    kwargs:
      reasoning_effort: high
      thinking_display: summarized
  - seat: seat-3
    name: antigravity-cli
    model_name: gemini/gemini-4-neon
    model_api_key_name: GEMINI_API_KEY
    kwargs:
      reasoning_effort: high
  - seat: seat-4
    name: codex
    model_name: openai/gpt-6.2-astra
    model_api_key_name: OPENAI_API_KEY
    kwargs:
      reasoning_effort: high
      reasoning_summary: auto
```

### Optional: Custom Roles or Team Instructions

By default, `generate.py` writes symmetric instructions (`instructions/seat-1.md` … `instructions/seat-N.md`) containing the exact single-agent task goal plus a `## Team & Shared Display` section describing `http://comms:8080/messages`, `/shared`, and `DISPLAY=:99` coordination.

To test specialized team structures (for example, planner / builder / verifier roles), edit the generated `instructions/seat-k.md` files after running `generate.py`. Keep the core task specification intact so results remain comparable.

## Step 3: Run the Team

Export the API key(s) referenced by `model_api_key_name` in your job config, then run Harbor Multiagent from the repository root:

```bash
export OPENAI_API_KEY="..." ANTHROPIC_API_KEY="..." GEMINI_API_KEY="..."
harbor run -c multi-agent/job.yaml
```

For a single trial without a job wrapper, use `harbor trial start -c trial.yaml` with `task: { path: multi-agent/tasks/<slug> }` and the same `participants:` list (see [Harbor Multiagent's multi-agent docs](https://github.com/olamlabs/harbor-multiagent/blob/main/docs-mintlify/tasks/multi-agent.mdx)).

## Step 4: Score & Inspect Results

Generated tasks keep the exact same `[task].name` (`olamlabs/<slug>`) and binary `0`/`1` verifier output as single-agent FactorioBench, so [`scripts/score.py`](../scripts/score.py) scores multi-agent jobs directly against [`manifest.json`](../manifest.json):

```bash
python3 scripts/score.py jobs/<your-job-dir> --verbose
python3 scripts/score.py jobs/<your-job-dir> -n 2 --strict --json team-report.json --csv team-tasks.csv
```

Harbor Multiagent sums token usage and reported model cost across all seats into `result.json` (while preserving per-seat breakdowns in `seat_results`). Inside each trial directory you will also find:
- `seats/seat-k/agent/` — each teammate's logs and `trajectory.json`
- `artifacts/comms/chat.jsonl` — full team message board log
- `verifier/metrics.json` — per-predicate deterministic replay telemetry

## Quick Checklist for Coding Agents

If a user asks you to set up and run a multi-agent team on FactorioBench:

1. Verify the Factorio `2.0.77` base image exists (locally via `docker image inspect factorio-world:2.0.77`, or pushed to the user's private registry and applied via `python3 scripts/set-base-image.py <image>`).
2. Verify `harbor` is installed from `olamlabs/harbor-multiagent` (`harbor --help` / `uv tool install git+https://github.com/olamlabs/harbor-multiagent`).
3. Generate the requested task(s) with the requested team size:
   `python3 multi-agent/generate.py --seats <N> [--all | <slug> ...] [--force]`
4. Write or update a job YAML (starting from `multi-agent/job.yaml`) with exactly `N` `participants` (`seat-1` … `seat-N`), the user's chosen harness/model/API-key env var per seat, the target `environment.type`, and the generated `tasks:` path(s).
5. If the user asked for distinct seat roles, edit `multi-agent/tasks/<slug>/instructions/seat-k.md` without altering the task goal or rules.
6. Launch with `harbor run -c <job.yaml>` and score the output directory with `python3 scripts/score.py jobs/<job-dir> --verbose`.
