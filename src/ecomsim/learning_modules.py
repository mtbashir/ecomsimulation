"""Learning modules: which decisions a cohort controls.

A module is chosen per game. It decides which levers teams pull themselves;
every other lever is still in the model and runs at its resolved default
(today a fixed value; the autopilot step makes these respond to the team's
own decisions). See docs/19-modules.md.

The four original presets (foundation, standard, advanced, expert) are the
e-commerce modules. Their decision sets are read from each decision's
``presets`` field, so an existing game plays exactly as before.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .decisions import FUNCTIONS, REGISTRY


@dataclass(frozen=True)
class ModuleSpec:
    key: str
    label: str
    industry: str                 # the archetype the module is written for
    summary: str
    # Either an explicit set of decision codes, or a depth per function:
    # teams control every decision of that function up to that depth.
    codes: frozenset[str] | None = None
    depth: dict[str, int] = field(default_factory=dict)

    def enables(self, code: str) -> bool:
        spec = REGISTRY[code]
        if not spec.presets:            # withdrawn from every game (11.3)
            return False
        if self.codes is not None:
            return code in self.codes
        return spec.depth <= self.depth.get(spec.function, 0)

    def decisions(self) -> list[str]:
        return [c for c in REGISTRY if self.enables(c)]


def _preset_module(key: str, label: str, summary: str) -> ModuleSpec:
    return ModuleSpec(
        key=key, label=label, industry="consumer_goods_online", summary=summary,
        codes=frozenset(c for c, s in REGISTRY.items() if key in s.presets))


MODULES: dict[str, ModuleSpec] = {m.key: m for m in [
    _preset_module("foundation", "E-commerce: foundation",
                   "First exposure: the core levers of an online store."),
    _preset_module("standard", "E-commerce: standard",
                   "MBA elective depth."),
    _preset_module("advanced", "E-commerce: advanced",
                   "The live E-Commerce in Practice course."),
    _preset_module("expert", "E-commerce: expert",
                   "Every lever the engine offers."),
    ModuleSpec(
        key="strategy", label="Business strategy",
        industry="consumer_goods_online",
        summary="Every function at core level: one headline lever each, so "
                "teams see the whole business without depth in any one area.",
        depth={f: 1 for f in FUNCTIONS}),
]}


def get_module(key: str) -> ModuleSpec:
    try:
        return MODULES[key]
    except KeyError:
        raise ValueError(f"unknown module {key!r}; known: {', '.join(MODULES)}") from None
