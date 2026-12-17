"""The supply chain a demand draws on, read from a technosphere's entries."""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp


def supply_chain(technosphere: sp.csc_matrix, demand: np.ndarray) -> np.ndarray:
    """Whether each activity is on the demand's supply chain: those it asks for and those an
    activity of the chain uses, at any depth. A nonsingular technosphere supplies nothing outside
    it, so what a solve leaves there is float64 residue, on other activities under another solver,
    thread count or processor, and a supply other than zero does not say what a demand reaches."""
    reached = demand != 0
    frontier = np.flatnonzero(reached)
    while frontier.size:
        used = technosphere[:, frontier]
        rows = np.unique(used.indices[used.data != 0])
        frontier = rows[~reached[rows]]
        reached[frontier] = True
    return reached
