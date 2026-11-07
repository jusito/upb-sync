"""Health rules before deleting (spec §7.2, §5.6; plan deletion §4.2; D284, D286, D287): pure functions.

A candidate is a stable key such as `file:<target>`, `activity:<cmid>` or `course:<id>` (plan §4.5). Only what was
deferred before is confirmed; new candidates pass H3, H2 and M (in this order, the first one names the comparison).
"""

from collections import Counter
from dataclasses import dataclass

FULL = "full"


@dataclass(frozen=True)
class Verdict:
    execute: frozenset[str] = frozenset()  # confirmed ∪ released new candidates
    confirmed: frozenset[str] = frozenset()
    defer: frozenset[str] = frozenset()  # new candidates kept back by `rule`
    drop: frozenset[str] = frozenset()  # deferred before, no longer due: forgotten without deleting
    rule: str | None = None  # first, h3, h2, mass or window
    metric: str | None = None
    value: float | None = None
    set_baseline: bool = False  # the area keeps nothing deferred: its metrics become the baseline


def kind(candidate: str) -> str:
    return candidate.partition(":")[0]


def _group(candidate: str, mass_rule: str) -> str:
    """The window protection counts courses and semester parts as one inventory (D287 (3))."""
    return "unit" if mass_rule == "window" else kind(candidate)


def _h3(baseline, metrics):
    for metric in sorted(baseline):
        if metric in metrics and baseline[metric] > 0 and metrics[metric] == 0:
            return metric
    return None


def _h2(baseline, metrics):
    for metric in sorted(baseline):
        if metric in metrics:
            drop = baseline[metric] - metrics[metric]
            if drop >= 3 and 2 * drop >= baseline[metric]:
                return metric
    return None


def _mass(fresh, local, mass_rule) -> bool:
    counted = Counter(_group(k, mass_rule) for k in fresh)
    return any(n >= 3 and 2 * n >= local.get(group, 0) for group, n in counted.items())


def decide(area: str, baseline: dict | None, metrics: dict, local: dict, candidates, deferred_before, scope: str,
           *, mass_rule: str = "mass") -> Verdict:
    """`baseline`: metric → value of the last complete run without deferral, None without one; `metrics`: this run;
    `local`: own local inventory per candidate kind (`unit` for the window); `deferred_before`: the candidates this
    area deferred before."""
    if scope != FULL:
        return Verdict()
    candidates, deferred_before = frozenset(candidates), frozenset(deferred_before)
    if not baseline:
        return Verdict(drop=deferred_before - candidates, rule="first", set_baseline=True)
    confirmed = candidates & deferred_before
    fresh = candidates - deferred_before
    drop = deferred_before - candidates
    rule = metric = value = None
    if fresh:
        if (metric := _h3(baseline, metrics)) is not None:
            rule = "h3"
        elif (metric := _h2(baseline, metrics)) is not None:
            rule = "h2"
        elif _mass(fresh, local, mass_rule):
            rule = mass_rule
    if rule is None:
        return Verdict(confirmed | fresh, confirmed, frozenset(), drop, None, None, None, True)
    if metric is not None:
        value = metrics[metric]
    return Verdict(confirmed, confirmed, fresh, drop, rule, metric, value, False)
