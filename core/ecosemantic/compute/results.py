"""The shapes a calculation answers with, where the tool layer and the writers both see them."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, model_validator

from ecosemantic.compute.montecarlo import PairedDelta
from ecosemantic.compute.stages import StagePart
from ecosemantic.model.entities import Method, method_by_id
from ecosemantic.model.refs import Database, DemandItem
from ecosemantic.model.summary import Summary, SummaryScore
from ecosemantic.ports.types import (
    AvoidedPart,
    Cut,
    Decomposition,
    FlowHotspot,
    Hotspot,
    LinkedLoop,
    MonteCarloResult,
    Score,
    Total,
    TreeNode,
)


class VariantScores(BaseModel):
    """One variant's scores and its difference from the base, method by method, with the
    processes of each loop in the variant that holds a credit, whose delivery no check decides.
    `scores` are the point values and `deltas` each one less the base's, with or
    without a Monte Carlo block; `total_deltas` holds, in the order of `totals`, each total less
    the base's total of the same set, and none where either gives none. A pair is the base's and
    the variant's draws at one position, over the first draws of each up to the shorter run,
    since each run's own stop rule ends it; `paired_deltas` hold each pair's difference with its
    interval and percentage, and `uncertainty` the variant's own samples at the base's seed,
    which can outnumber the pairs."""

    name: str
    scores: list[Score]
    deltas: list[float]
    totals: list[Total] = Field(default_factory=list)
    total_deltas: list[float | None]
    credit_loops: list[list[str]]
    linked_credit_loops: list[LinkedLoop] = Field(default_factory=list)
    uncertainty: MonteCarloResult | None = None
    paired_deltas: list[PairedDelta] | None = None


class PinBehind(BaseModel):
    """A linked system whose pinned state no longer buys what that system now offers."""

    product_system_id: uuid.UUID
    name: str
    at_hash: str


class ImpactResult(BaseModel):
    """The characterised score of a product system over the database build `database` names, for
    the `demand` it scored: each item's reference and amount, with the one the calculation
    resolved to when the caller named none. It carries variants and uncertainty, the processes of
    each loop holding a credit, whose delivery no check decides, and the links the score was
    taken behind. `methods` lists every method scored once, in the order
    `scores`, each variant's `scores` and each Monte Carlo category follow, and a score names its
    method by `method_id`. `totals` holds one total per weighting set of the family the methods
    belong to, each resting on the method's value choices. `product_system_id` and `at_hash`
    name the stored system the score was read from and the hash it was calculated at, both None
    for a system no store holds."""

    product_system: str
    database: Database
    methods: list[Method]
    scores: list[Score]
    demand: list[DemandItem]
    credit_loops: list[list[str]]
    totals: list[Total] = Field(default_factory=list)
    linked_credit_loops: list[LinkedLoop] = Field(default_factory=list)
    links_behind: list[PinBehind] = Field(default_factory=list)
    credit_inside: list[str] = Field(default_factory=list)
    variants: list[VariantScores] = Field(default_factory=list)
    uncertainty: MonteCarloResult | None = None
    product_system_id: uuid.UUID | None = None
    at_hash: str | None = None

    def summarise(self) -> Summary:
        """The base scores, one per method, and the demand they were scored for."""
        return Summary(
            scores=[
                SummaryScore(
                    method=method_by_id(self.methods, score.method_id).spec,
                    value=score.value,
                    unit=score.unit,
                )
                for score in self.scores
            ],
            demand=self.demand,
        )


class InventoryResult(BaseModel):
    """What an inventory carries beside its rows: the database build `database` names, the
    processes of each loop holding a credit, whose delivery no check decides, and the amounts
    set aside as float64 residue: those at or below `floor`, which `dropped` counts."""

    database: Database
    credit_loops: list[list[str]]
    floor: float
    dropped: int
    linked_credit_loops: list[LinkedLoop] = Field(default_factory=list)


def _absent(value: object) -> bool:
    """Whether a row of a decomposition holds nothing, so a dump leaves the row out."""
    return value is None


class ContributionResult(BaseModel):
    """One decomposition of a total over the database build `database` names: flat over
    emitters, nested over paths, flat over flows, or split over life-cycle stages, with the
    processes of each loop holding a credit, whose delivery no check decides. `cut` is what a
    flat list leaves out, under its cut-off and past its length, and a tree holds its own
    `truncated`
    beside none. The rows the axis does not name hold nothing, and a dump leaves out each of the
    rows that holds nothing, so a reader finds only the row its axis names and no row of the
    others. `method` is the method of `total`, which names it by `method_id`, and `variant` is
    the case or the scenario it decomposed, none for the base. `product_system_id` and
    `at_hash` name the stored system the decomposition was read from and the hash it was
    calculated at, both None for a system no store holds. A split by stage lists the avoided
    products reported separately in `avoided_products`, empty where there are none, with an amount
    and no
    share; `without_avoided` is the score of its stages, which every fraction and the cut-off
    are of, and `avoided_total` is the sum of the avoided products. Each of these three is left
    out of a dump where it is None."""

    database: Database
    by: Decomposition
    method: Method
    total: Score
    credit_loops: list[list[str]]
    linked_credit_loops: list[LinkedLoop] = Field(default_factory=list)
    credit_inside: list[str] = Field(default_factory=list)
    processes: list[Hotspot] | None = Field(default=None, exclude_if=_absent)
    root: TreeNode | None = Field(default=None, exclude_if=_absent)
    truncated: bool | None = Field(default=None, exclude_if=_absent)
    flows: list[FlowHotspot] | None = Field(default=None, exclude_if=_absent)
    stages: list[StagePart] | None = Field(default=None, exclude_if=_absent)
    avoided_products: list[AvoidedPart] | None = Field(default=None, exclude_if=_absent)
    without_avoided: Score | None = Field(default=None, exclude_if=_absent)
    avoided_total: Score | None = Field(default=None, exclude_if=_absent)
    cut: Cut | None = Field(default=None, exclude_if=_absent)
    variant: str | None = None
    product_system_id: uuid.UUID | None = None
    at_hash: str | None = None

    def summarise(self) -> Summary:
        """The total the decomposition divides."""
        return Summary(
            scores=[
                SummaryScore(method=self.method.spec, value=self.total.value, unit=self.total.unit)
            ]
        )

    @model_validator(mode="after")
    def _carried(self) -> ContributionResult:
        """A decomposition carries the rows its axis names and no others, so a writer that
        finds none has nothing to leave out."""
        carried = sorted(name for name in set(_ROWS.values()) if getattr(self, name) is not None)
        if carried != [_ROWS[self.by]]:
            raise ValueError(f"by={self.by!r} carries {_ROWS[self.by]}, not {carried}")
        if self.by != "stage" and (
            self.avoided_products is not None
            or self.without_avoided is not None
            or self.avoided_total is not None
        ):
            raise ValueError(f"by={self.by!r} carries {_ROWS[self.by]}, not avoided_products")
        return self


_ROWS: dict[Decomposition, str] = {
    "process": "processes",
    "path": "root",
    "flow": "flows",
    "stage": "stages",
}
