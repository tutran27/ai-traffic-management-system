"""Composite policy: runs multiple sub-policies in tandem on one tick.

Use on networks that mix intersection types — e.g. the `combined` network
has arterial 4-way signals AND ramp meters, each needing their own
controller. Each child's `decide()` returns a `PolicyDecision`; we
concatenate the commands. Each child is responsible for ignoring
intersections it doesn't manage (which both `ActuatedController` and
`AlineaRampController` already do via `meter_info` / `phase_plan` guards).
"""

from __future__ import annotations

from typing import Iterable, List

from shared.types import IntersectionState, PolicyDecision, SignalCommand


class CompositePolicy:
    def __init__(
        self,
        children: Iterable[object],
        arterial_queue_threshold: int = 12,
    ) -> None:
        self.children = list(children)
        self.arterial_queue_threshold = arterial_queue_threshold

    def _apply_arterial_backpressure(self, intersections: List[IntersectionState]) -> None:
        """Throttle ramp meters when downstream arterial intersections back up."""
        arterial_queues = [
            it.queue_lengths.N + it.queue_lengths.S + it.queue_lengths.E + it.queue_lengths.W
            for it in intersections
            if not it.id.startswith(("E", "W"))
        ]
        max_q = max(arterial_queues) if arterial_queues else 0
        congested = max_q >= self.arterial_queue_threshold

        for child in self.children:
            if hasattr(child, "external_rate_cap_vph"):
                if congested:
                    p = child.params
                    child.external_rate_cap_vph = p.r_min_vph + 0.35 * (p.r_max_vph - p.r_min_vph)
                else:
                    child.external_rate_cap_vph = None
            if hasattr(child, "arterial_backpressure"):
                child.arterial_backpressure = congested

    def decide(
        self,
        intersections: List[IntersectionState],
        sim_time: float,
    ) -> PolicyDecision:
        self._apply_arterial_backpressure(intersections)
        commands: List[SignalCommand] = []
        reasons: List[str] = []
        for child in self.children:
            sub = child.decide(intersections, sim_time)
            commands.extend(sub.commands)
            if sub.reason:
                reasons.append(sub.reason)
        return PolicyDecision(commands=commands, reason=" | ".join(reasons))
