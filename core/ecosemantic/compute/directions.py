"""Which impact categories count against each other: an input category whose applied factors
oppose a peer of another direction on every flow they share."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from ecosemantic.model.entities import Method

AppliedFactors = Mapping[str, Mapping[str, float]]


def opposing_peers(method: Method, peers: Sequence[Method]) -> list[Method]:
    """Every peer of the same database, impact method and unit and the other direction, in the
    order given."""
    if method.direction is None:
        return []
    return [
        peer
        for peer in peers
        if peer.id != method.id
        and peer.direction is not None
        and peer.direction != method.direction
        and peer.tuple[0] == method.tuple[0]
        and peer.impact_method == method.impact_method
        and peer.unit == method.unit
    ]


def _opposed(one: float, other: float) -> bool:
    """Whether two factors hold opposite signs, neither being zero."""
    return (one > 0 and other < 0) or (one < 0 and other > 0)


def counted_against(
    method: Method,
    factors: AppliedFactors,
    peers: Sequence[Method],
) -> Method | None:
    """The first peer of another direction whose applied factors carry the opposite sign to this
    category's on every flow the two share, and which shares one or more flows, or None."""
    candidates = opposing_peers(method, peers)
    if not candidates:
        return None
    own = factors[method.id]
    for peer in candidates:
        theirs = factors[peer.id]
        shared = own.keys() & theirs.keys()
        if shared and all(_opposed(own[flow], theirs[flow]) for flow in shared):
            return peer
    return None
