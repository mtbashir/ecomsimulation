# Quickstart

## See it without installing anything

The repository ships a finished twelve-round game. **No Python needed** - just
open the file.

| | |
|---|---|
| **Windows** (PowerShell) | `ii demo\round_12\console_r12.html` |
| **macOS** | `open demo/round_12/console_r12.html` |
| **Linux** | `xdg-open demo/round_12/console_r12.html` |

Or just double-click it in the file browser.

That console is what you read between rounds as the instructor. Beside it,
`report_<team>_r12.html` is what each team receives. Start with
`report_team_02_r12.html` - the discount-led team, which finished last. The demo was made
on older rules, so new games give different numbers.

## Run it yourself

Needs **Python 3.11 or newer**. Nothing else: no database, no server, no build
step.

### Check what you have

| | |
|---|---|
| **Windows** | `py --version` (and `python --version`) |
| **macOS / Linux** | `python3 --version` |

On Windows the command is **`py`** or **`python`** - `python3` is not a thing,
and typing it opens a Microsoft Store prompt. Install from
[python.org/downloads](https://www.python.org/downloads/) and tick **"Add
python.exe to PATH"** on the first screen. Avoid the Microsoft Store build: it
sandboxes file writes, and this writes files.

Below, **`py`** means `py` on Windows and `python3` on macOS/Linux.

### Play the demo

```
py demo.py --out demo
```

Six teams, twelve rounds, about ten seconds. Then open
`demo/round_12/console_r12.html` as above.

### Run a real cohort — the web app

Teams sign in and submit in a browser; you run the rounds from an instructor
console.

```
py -m pip install flask
py serve.py init --teams 8 --name "E-Commerce in Practice"
```

That prints every account's password **once** — write them down, they are
hashed and cannot be recovered. Then:

```
py serve.py
```

It prints two addresses. Teams on the same wifi use the first; you use either.

| Who | Does what |
|---|---|
| **You** (`admin`) | Open a round · choose which decisions are open · set AI competitors and economics · preview, then run the round · read the console · choose what teams see in their report |
| **Teams** | Sign in, set decisions for the open round (saved as they type; Submit saves the lot), read every month's report and, once published, the rankings |

`docs/17-instructor-guide.md` walks through a month from the instructor's side.

Everything lives in `game.db`. Back it up by copying that file.

**If the app fails mid-class:** download the decisions CSV from the console and
run `py run.py round --decisions <file>` offline. That path is kept working on
purpose.

### Run a real cohort — files only

```
py run.py new --teams 8 --out game        # create the game
py run.py template --game game            # blank decisions file
#   send game/decisions_r1.csv to the teams
py run.py round --game game               # process the round
```

Then open `game/round_1/console_r1.html` for your view, and send each team its
own `report_<team>_r1.html`. Repeat `template` / `round` for each round.
`results.csv` accumulates every team's every round for your own analysis.

The decisions file is long-format - `team_id,decision,value` - so a Google Form
export drops straight in. A blank value means "use the default", and a team
that submits nothing keeps its previous round's decisions.

### Check it is behaving

```
py -m pip install -e ".[dev]"     # once, for the test suite
py -m pytest -q                   # the test suite, several minutes
py calibrate.py                   # baseline holds? ~2 minutes
py validate.py                    # the thirteen invariants, about a minute
py tools/doc_tables.py --check    # the generated docs match the engine
```

Run `validate.py` after changing anything in `params/`. It reports which
invariant broke and what to check first.

## Changing the economics

Everything lives in `params/parameters.csv`. Nothing is hardcoded in the
engine. Each row carries a default plus green and hard bands. Set a value
outside its hard band and the run is refused with the reason; inside the amber
range it runs but warns and marks the configuration unvalidated.

## Where to look

| | |
|---|---|
| What changed, and when | `CHANGELOG.md` |
| What it simulates | `docs/00-game-world.md`, `docs/01-decision-list.md` |
| How a round is computed | `docs/07-engine-chain.md` |
| How teams are scored | `docs/08-scoring.md` |
| What the instructor can change | `docs/04-configurability.md` |
| Why each number is what it is | `docs/13-calibration-log.md` |

## Hosting it

For teams submitting between sessions rather than in one room, deploy it. See
`docs/14-deployment.md` — Render reads `render.yaml` and needs one secret set by
hand, or the `Dockerfile` runs the same thing anywhere.

The only thing that really matters: **the database must sit on a persistent
disk.** Without one the game is wiped on every restart.
