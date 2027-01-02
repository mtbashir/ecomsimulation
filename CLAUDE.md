# ecomsimulation

Before building or editing any lecture slides for this course, read
`docs/16-lecture-decks.md` and follow it: no classroom instructions on slides
(questions only; logistics in speaker notes), theory first then a separate
simulation section, simulation numbers always labelled as assumptions, and
introduce the simulation's market before using it.

## Agent workflow

These instructions are for the main session, which coordinates; subagents follow
their own files in `.claude/agents/` and do not delegate.

| Agent | Does | Access |
|---|---|---|
| `software-architect` | Plans the change and sets acceptance criteria | Read-only |
| `software-developer` | Implements the plan, tests and docs | Edit and run |
| `qa-reviewer` | Reviews the result independently | Read-only |

**When to use it.** Use the full sequence for changes to the engine, `params/`,
scoring, the database schema, per-game rules, or several modules. Make small,
clear edits directly. Lecture decks follow `docs/16-lecture-decks.md` instead.

**Sequence**, one agent at a time:

1. Send `software-architect` the request and its context. Settle any blocking
   question with the user, and get the user's approval of the plan before
   changing a market rule, scoring or the database schema.
2. Send `software-developer` the whole plan. Agents do not see this
   conversation or each other's reports, so pass on everything they need.
3. Run the checks yourself. Save their output and the diff (new files included)
   to the scratchpad, and send `qa-reviewer` those paths, the acceptance
   criteria and the list of changed files. It cannot run commands.
4. On CHANGES REQUIRED, send the findings to `software-developer`, then review
   again. After two rounds without a PASS, stop and ask the user.
5. Report to the user what changed, the check results and anything unresolved.

Only the main session commits or pushes. Never push
`claude/beautiful-hypatia-d7shuu` unless the user asks: it redeploys the live
class site.
