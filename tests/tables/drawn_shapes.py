"""The shapes a compiled page draws: their boxes, fills, strokes, dashes and corners."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from typing import NamedTuple


class Shape(NamedTuple):
    """One shape of a compiled page: its box in points from the page's corner, its fill and its
    stroke as the SVG states them, whether the stroke is dashed, and how many corners it has."""

    left: float
    top: float
    right: float
    bottom: float
    fill: str
    stroke: str
    dashed: bool
    corners: int

    @property
    def middle(self) -> tuple[float, float]:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2


def _matrix(text: str) -> tuple[float, ...]:
    held = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for name, inner in re.findall(r"(\w+)\(([^)]*)\)", text):
        n = [float(one) for one in re.split(r"[\s,]+", inner.strip())]
        if name == "matrix":
            step = tuple(n)
        elif name == "translate":
            step = (1.0, 0.0, 0.0, 1.0, n[0], n[1] if len(n) > 1 else 0.0)
        elif name == "scale":
            step = (n[0], 0.0, 0.0, n[-1], 0.0, 0.0)
        else:
            raise ValueError(f"the page holds a transform {name}")
        held = _joined(held, step)
    return held


def _joined(m: tuple[float, ...], n: tuple[float, ...]) -> tuple[float, ...]:
    return (
        m[0] * n[0] + m[2] * n[1],
        m[1] * n[0] + m[3] * n[1],
        m[0] * n[2] + m[2] * n[3],
        m[1] * n[2] + m[3] * n[3],
        m[0] * n[4] + m[2] * n[5] + m[4],
        m[1] * n[4] + m[3] * n[5] + m[5],
    )


def _points(path: str) -> list[tuple[float, float]]:
    """The end point of every command of a path; a curve's handles are no point of it."""
    found: list[tuple[float, float]] = []
    x = y = 0.0
    for command, inner in re.findall(r"([MLHVCZmlhvcz])([^MLHVCZmlhvcz]*)", path):
        n = [float(one) for one in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", inner)]
        size = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Z": 0}[command.upper()]
        for at in range(0, len(n), size or 1):
            part = n[at : at + size]
            relative = command.islower()
            if command.upper() == "H":
                x = part[0] + (x if relative else 0)
            elif command.upper() == "V":
                y = part[0] + (y if relative else 0)
            else:
                x = part[-2] + (x if relative else 0)
                y = part[-1] + (y if relative else 0)
            found.append((x, y))
    return found


def drawn_shapes(svg: str) -> list[Shape]:
    """Every shape the page draws, where it is drawn: the transforms of its groups composed, the
    letters and the pattern of a hatching left out."""
    found: list[Shape] = []

    def walk(node: ElementTree.Element, held: tuple[float, ...]) -> None:
        tag = node.tag.rpartition("}")[2]
        if tag in ("defs", "symbol", "pattern", "clipPath", "use"):
            return
        held = _joined(held, _matrix(node.get("transform", "")))
        if tag == "path":
            points = [
                (held[0] * x + held[2] * y + held[4], held[1] * x + held[3] * y + held[5])
                for x, y in _points(node.get("d", ""))
            ]
            xs, ys = [x for x, _ in points], [y for _, y in points]
            found.append(
                Shape(
                    left=min(xs),
                    top=min(ys),
                    right=max(xs),
                    bottom=max(ys),
                    fill=node.get("fill", "none"),
                    stroke=node.get("stroke", "none"),
                    dashed=bool(node.get("stroke-dasharray")),
                    corners=len({(round(x, 2), round(y, 2)) for x, y in points}),
                )
            )
        for child in node:
            walk(child, held)

    walk(ElementTree.fromstring(svg), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
    return found
