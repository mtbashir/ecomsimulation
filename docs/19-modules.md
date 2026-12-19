# 19 — Learning modules

One engine, one business, many cohorts. A **module** decides which levers a
cohort pulls itself; every other lever stays in the model and runs at its
resolved default. The design and the roadmap behind this file are in the
modular simulation design spec (Claude doc "One simulation, many modules").

Code: `ecomsim/learning_modules.py` (the registry), `ecomsim/decisions.py`
(`FUNCTIONS`, `TAGS`). Tests: `tests/test_modules.py`.

## Functions and depth

Every decision carries a business function and a depth:

| Depth | Meaning |
|---|---|
| 1 Core | The headline lever of its function |
| 2 Detailed | The function's main tools |
| 3 Specialist | What an expert in that function decides |

Functions: pricing, range, marketing, channels, supply, fulfilment, payments,
service, technology, finance, governance (research and the board memo).

`tests/test_modules.py` fails if a decision is added without a function and
depth, or if a function loses its core lever.

## Modules as built

| Module | Decisions | How it is defined |
|---|---|---|
| `foundation` | 20 | The old Foundation preset |
| `standard` | 33 | The old Standard preset |
| `advanced` | 37 | The old Advanced preset (the live course) |
| `expert` | 37 | The old Expert preset |
| `strategy` | 12 | Every function at depth 1 |

The game's `preset` setting (database column, `ECOMSIM_PRESET`) now names a
module. The four original presets are e-commerce modules whose decision sets
are read from each decision's `presets` field, so an existing game plays
exactly as before: all tests and the thirteen balance invariants give the same
results.

A module is either an explicit set of codes or a depth per function. A
withdrawn decision (enabled in no preset, today 11.3) is off in every module.

## Not built yet

- **Autopilot.** Levers outside a module run at fixed defaults today. The next
  step makes them respond to the team's own decisions (stock already does:
  it orders to a cover target when the order is left blank).
- **Scorecard weights and report sections per module.**
- **Industry plug-in points, offline trade channels, the RGM module.**
- **The strategy module has not been balance-tested.** Its fixed defaults for
  marketing channels other than Meta are a placeholder until the autopilot.
