![pacekeeper](docs/banner.gif)

# pacekeeper

Reads Claude Code's own 5-hour and 7-day usage meters, and reports pace, targets and spend per project.

The number in the picture: the example below: 62% used after 3 hours, so the 5-hour window is gone after 4:50.

Python 3.9+. Apache-2.0.

## Why

The real 5h and 7d meter readings reach only the status line command, and nothing keeps them. pacekeeper saves them, refuses to present a frozen reading as current, and turns them into pacing advice (a percent-per-hour target), and per-project token spend from your local transcripts.

[ccusage](https://github.com/ryoppippi/ccusage) is the well-known tool here. Take ccusage for token and cost reports by day, month or session; take pacekeeper for the real 5h and 7d percent and whether your pace lasts until the reset.

## Install

Ubuntu and Debian refuse `pip install` outside a virtual environment. There, first run `sudo apt install git python3-venv && python3 -m venv .venv && . .venv/bin/activate`.

    pip install git+https://github.com/decentralizeallengineering/pacekeeper

From a checkout, `pip install .` or run in place: `python3 -m pacekeeper <cmd>`.

Python 3.9 or newer, no dependencies.

## Configure

1. Save the real meters. Set the Claude Code status line command to `pacekeeper statusline`. It reads the status line JSON on stdin, writes the `rate_limits` to a snapshot file, and prints `5h 12%  7d 40%` (`--full` prints `Opus | ctx 42% | 5h 12% | 7d 40%` instead). To keep an existing status line, run `pacekeeper statusline --quiet` on the same stdin first.
2. Optional wind-down note: add `pacekeeper hook` as a `UserPromptSubmit` and `PostToolUse` hook command. Past a threshold it injects a one-line note into the session. It never blocks and exits 0.

Environment variables (all optional):

| Variable | Default | Meaning |
|---|---|---|
| `CLAUDE_CONFIG_DIR` | `~/.claude` | where transcripts (`projects/`) live |
| `PACEKEEPER_STATE_DIR` | `$XDG_STATE_HOME/pacekeeper` | snapshot, resets log, hook stamps |
| `PACEKEEPER_SNAPSHOT` | `<state>/usage-state.json` | snapshot file |
| `PACEKEEPER_MAX_AGE` | `180` | seconds before a reading counts as stale |
| `PACEKEEPER_TZ` | local zone | IANA zone for printed times |
| `PACEKEEPER_ROLES` | `<state>/roles.json` | JSON `{"session-id-prefix": "label"}` for `cost --by role` |
| `PACEKEEPER_CONFIG` | `<state>/config.json` | hook thresholds (below) |

Hook config, every key optional, with the defaults:

    {"tiers": [{"at": 80, "action": "wind down: finish the current task, start nothing new"},
               {"at": 95, "action": "pause: commit work and start no new agents until the reset"}],
     "week": {"at": 90, "action": "small steps only"},
     "throttle_seconds": 600, "final_window_minutes": 0, "max_age_seconds": 1800}

## Commands

| Command | What it does |
|---|---|
| `statusline` | status line command: save `rate_limits` from stdin |
| `usage [--json]` | 5h and 7d percent, reset times, pace. Exit 1 if no reading, 2 if stale |
| `pace [--json]` | per window: burn %/h, target %/h, verdict, when the window runs out |
| `line [--json]` | 7d percent against the linear weekly line: delta, burn, hours to cross. Exit 1 if no reading, 2 if stale |
| `govern` | PreToolUse hook: deny opus or sonnet agents (and Workflow) while over the line |
| `budget [--used P --hours-left H --target T --cost-per-turn C]` | allowed %/h and turns left to land on T at the reset; missing values come from the meter and, for the cost per turn, from transcripts |
| `resets [--table] [--note TEXT]` | track window rollovers and peak percent in a log |
| `cost [hours] [--by project\|role\|session\|model]` | weighted token spend from transcripts |
| `audit [hours] [dir]` | token use of the sessions run from one folder, by kind of turn |
| `tick` | old name of `tickwise next`; goes in the next release |
| `hook` | the hook described above |

Spend weight is `input + 1.25 * cache write + 0.1 * cache read + 5 * output` tokens, a rough relative cost. Streamed repeats of one API call are de-duplicated by message id.

## Example

Save one made-up reading, 62% used with two hours left, and read it back. The state goes to a temporary folder.

    $ export PACEKEEPER_STATE_DIR=$(mktemp -d); now=$(date +%s)
    $ echo '{"rate_limits": {"five_hour": {"used_percentage": 62, "resets_at": '$((now+7200))'}, "seven_day": {"used_percentage": 40, "resets_at": '$((now+300000))'}}}' | pacekeeper statusline
    5h 62%  7d 40%
    $ pacekeeper usage
    5h 62%  (resets in 1h59m, at 12-24 02:30)
    7d 40%  (resets in 3d11h, at 12-27 11:50)
    PACE  5h: 62% used, on pace (burn 20.66 %/h, target 19.0 %/h for the next 2.0 h); at this burn the window is gone in 1.84 h, 0.16 h before reset
    PACE  7d: 40% used, under pace (burn 0.47 %/h, target 0.72 %/h for the next 83.33 h)
    reading is 0s old

## Also here

`tickwise` is installed with pacekeeper. `turnthrift` is copied by hand. Each has its own README and tests.

| folder | what it does |
|---|---|
| [`turnthrift`](turnthrift) | Fewer turns: many reads in one call, and hooks that nudge towards batching and short replies. |
| [`tickwise`](tickwise) | Sets the next self-wakeup from what really changed; slows down when nothing does, or when the 5h or 7d usage is high. |

## Data sources

Meters come only from the status line JSON that Claude Code passes to the `statusline` command, and spend comes only from your local transcript files. pacekeeper makes no network calls and reads no login credentials.

## 30 seconds: the weekly line and the govern gate

Set the reset of your weekly window once, in `$XDG_STATE_HOME/pacekeeper/config.json` (or `PACEKEEPER_CONFIG`):

    {"reset": "Wed 12:59 America/Los_Angeles", "margin": 2}

`line` reads the 7d percent from the saved status line snapshot and shows how far it runs ahead of an even burn to the reset:

    $ pacekeeper line
    7d 40.0% used, linear 28.0%, delta +12.0 pts (OVER the line, margin 2)
    burn 1.00 %/h (history over the last 10.0 h), line rate 0.59 %/h
    already over the line
    reset Wed 12:59 America/Los_Angeles: window 11-11 20:59 to 11-18 20:59; reading is 0s old

`govern` is a PreToolUse hook. Wire it with matcher `Agent|Task|Workflow` and command `pacekeeper govern`. While the delta is over the margin it denies opus and sonnet agents and all Workflow runs. It allows everything else, and it fails open with a stderr note when the snapshot is missing or stale.

    $ echo '{"tool_name":"Agent","tool_input":{"subagent_type":"opus-builder"}}' | pacekeeper govern
    {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "pace +12.0 pts over linear line: use haiku or wait"}}

Each deny is appended to `govern-fires.jsonl` in the state directory.

## Tests

    python3 -m unittest discover -s tests

They need no network and no Claude Code: the inputs are in `tests/fixtures`.

## Update and remove

    pip install -U git+https://github.com/decentralizeallengineering/pacekeeper     # with pipx: pipx upgrade pacekeeper
    pip uninstall pacekeeper                                                        # with pipx: pipx uninstall pacekeeper

Before removing it, take the `pacekeeper` and `tickwise` lines out of `~/.claude/settings.json`; a line left there fails at every prompt. Your readings stay in `~/.local/state/pacekeeper` and `~/.local/state/tickwise` until you delete those folders.

## Provenance

pacekeeper was written from scratch in Python for this repository. It is a rewrite of the author's own earlier private shell and Python scripts for the same jobs (usage reading, reset tracking, cost and token reporting, pacing, and the wind-down hook). No code from third-party projects was copied. Parts of those scripts that depended on one private setup (session managers, role lists, service units, health checks, fixed dates and prices) were dropped rather than generalized.

## License

Apache License 2.0, see `LICENSE` and `NOTICE`.
