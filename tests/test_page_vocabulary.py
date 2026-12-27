from __future__ import annotations

import dataclasses
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel

from ecosemantic.compute.charts import Chart
from ecosemantic.compute.panels import case_loops, warnings_of
from ecosemantic.compute.reports import (
    BlockCause,
    BlockState,
    ChartKind,
    Draft,
    DraftGroup,
    DraftNext,
    DraftPart,
    FigureLabel,
    GateOutcome,
    LeadRunStyle,
    SourceState,
    StalenessGrade,
)
from ecosemantic.compute.stage_layout import ListedWhy, StageLayout
from ecosemantic.compute.stages import StageInputKind
from ecosemantic.compute.words import WORDS
from ecosemantic.events import EventKind
from ecosemantic.mcp.accounts import ACCOUNTS_PATH, Reach
from ecosemantic.mcp.calculation import DECOMPOSITION_PAGES, result_link
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.discovery import VocabularyKind
from ecosemantic.mcp.installs import databases_link
from ecosemantic.mcp.reports import report_link
from ecosemantic.mcp.runs import simulation_link
from ecosemantic.model.entities import (
    ActorKind,
    CopiedFrom,
    ExchangeType,
    ProductSystem,
    Scope,
    UncertaintyType,
)
from ecosemantic.model.refs import DemandItem, ForegroundRef, Scheme
from ecosemantic.model.summary import SummaryKind
from ecosemantic.ports.brand import LogoKind
from ecosemantic.ports.calculation import CUTOFF, MAX_LEVEL, MAX_NODES, TOP_N
from ecosemantic.ports.images import ImageKind
from ecosemantic.ports.looks import Paper, Spacing, TextSize
from ecosemantic.ports.reports import (
    AttributionAxis,
    BandMark,
    BlockKind,
    BlockWidth,
    CaseOrder,
    GateCheck,
    GroupPlace,
    Language,
    NoticeWhen,
    ParameterOnly,
    RankOrder,
    ReportFormat,
    RollupGrouping,
    SensitivityDraw,
    SensitivityMode,
    ShowAs,
    Sign,
    StageOrder,
)
from ecosemantic.ports.types import (
    AvoidedType,
    CallOutcome,
    ChangeOp,
    CompartmentName,
    CredentialKind,
    Decomposition,
    Effect,
    Entity,
    FlowType,
    InstallStatus,
    InventoryOrder,
    MonteCarloConfig,
    Origin,
    RequestKind,
    Resolution,
    Run,
    RunStatus,
    Side,
    Source,
    SourceName,
    Stopped,
    TreeKind,
)
from ecosemantic.troubles import TroubleKind

REPOSITORY = Path(__file__).resolve().parents[1]
TYPES = REPOSITORY / "page" / "src" / "api" / "types.ts"
PATHS = REPOSITORY / "page" / "src" / "lib" / "paths.ts"
STREAM = REPOSITORY / "page" / "src" / "api" / "streamKinds.ts"
RESULTS_EDITOR = REPOSITORY / "page" / "src" / "editors" / "results" / "ResultsEditor.tsx"
RESULT_PARAMS = REPOSITORY / "page" / "src" / "editors" / "results" / "params.ts"
CALCULATION = REPOSITORY / "mcp" / "ecosemantic" / "mcp" / "calculation.py"
KINDS = REPOSITORY / "page" / "src" / "requests" / "kinds.ts"
SETTINGS = REPOSITORY / "page" / "src" / "editors" / "reports" / "settings.ts"
SHARES = REPOSITORY / "page" / "src" / "lib" / "shares.ts"
FORMAT = REPOSITORY / "page" / "src" / "lib" / "format.ts"

VIEW = "http://127.0.0.1:8765"
RESULT_QUERY = {"method_id", "impact_method", "variants", "amount", "variant"}

VOCABULARIES: dict[str, object] = {
    "Scheme": Scheme,
    "ExchangeType": ExchangeType,
    "UncertaintyType": UncertaintyType,
    "ActorKind": ActorKind,
    "CopiedFromPlace": CopiedFrom.model_fields["place"].annotation,
    "Source": Source,
    "Entity": Entity,
    "Effect": Effect,
    "Origin": Origin,
    "RequestKind": RequestKind,
    "Resolution": Resolution,
    "TroubleKind": TroubleKind,
    "Scope": Scope,
    "Stopped": Stopped,
    "RunStatus": RunStatus,
    "SourceName": SourceName,
    "CredentialKind": CredentialKind,
    "InstallStatus": InstallStatus,
    "TreeKind": TreeKind,
    "Decomposition": Decomposition,
    "StageInputKind": StageInputKind,
    "AvoidedType": AvoidedType,
    "FlowType": FlowType,
    "CompartmentName": CompartmentName,
    "Side": Side,
    "InventoryOrder": InventoryOrder,
    "VocabularyKind": VocabularyKind,
    "EventKind": EventKind,
    "ChangeOp": ChangeOp,
    "SummaryKind": SummaryKind,
    "CallOutcome": CallOutcome,
    "Reach": Reach,
    "ShowAs": ShowAs,
    "BlockWidth": BlockWidth,
    "BlockKind": BlockKind,
    "ImageKind": ImageKind,
    "GroupPlace": GroupPlace,
    "RollupGrouping": RollupGrouping,
    "StageOrder": StageOrder,
    "CaseOrder": CaseOrder,
    "BandMark": BandMark,
    "AttributionAxis": AttributionAxis,
    "SensitivityMode": SensitivityMode,
    "SensitivityDraw": SensitivityDraw,
    "GateCheck": GateCheck,
    "NoticeWhen": NoticeWhen,
    "RankOrder": RankOrder,
    "Sign": Sign,
    "ReportFormat": ReportFormat,
    "Language": Language,
    "TextSize": TextSize,
    "Spacing": Spacing,
    "Paper": Paper,
    "ParameterOnly": ParameterOnly,
    "SourceState": SourceState,
    "BlockState": BlockState,
    "BlockCause": BlockCause,
    "GateOutcome": GateOutcome,
    "StalenessGrade": StalenessGrade,
    "FigureLabel": FigureLabel,
    "ChartKind": ChartKind,
    "DraftNext": DraftNext,
    "LeadRunStyle": LeadRunStyle,
    "ListedWhy": ListedWhy,
    "StageForm": StageLayout.model_fields["form"].annotation,
    "LogoKind": LogoKind,
}

STRING_UNION = r"'[^']*'(?:\s*\|\s*'[^']*')+"
UNION = re.compile(
    r"^export type (\w+) =\s*\|?\s*('(?:[^']*)'(?:\s*\|\s*'[^']*')*)(?:\s*\|\s*null)?[ \t]*(?://[^\n]*)?$",
    re.MULTILINE,
)
ANY_UNION = re.compile(STRING_UNION)
NULL = re.compile(r"\|\s*null\b|\bnull\s*\|")
QUOTED = re.compile(r'"[^"\n]*"')
STREAM_ARRAY = re.compile(r"STREAM_KINDS\s*=\s*\[([^\]]*)\]")
BUILDER = re.compile(r"(\w+):\s*\([^)]*\)\s*=>\s*[`']([^`']*)[`'],?[ \t]*$", re.MULTILINE)
PLACEHOLDERS = re.compile(r"(?:\$\{[^}]*\})+")
ROUTE = re.compile(r'path="([^"]+)"')
READ_KEY = re.compile(r"\.(?:get|getAll)\('([^']*)'\)")
RESULT_PAGE = re.compile(r'result_link\(\s*context,\s*[^,]+,\s*"([^"]+)"')
SINGLE_QUOTED = re.compile(r"'([^']*)'")
KIND = re.compile(r"^  (\w+): \{$", re.MULTILINE)
KIND_LABEL = re.compile(r"^    label: '([^']*)',$", re.MULTILINE)
KIND_LINE = re.compile(r"^    line: '([^']*)',$", re.MULTILINE)
LIMITS = re.compile(r"export const CONTRIBUTION_LIMITS = \{([^}]*)\}")
LIMIT_FIELD = re.compile(r"(\w+):\s*(-?\d+(?:\.\d+)?)")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")


def page_vocabularies(source: str | None = None) -> dict[str, set[str]]:
    if source is None:
        source = TYPES.read_text(encoding="utf-8")
    return {name: set(re.findall(r"'([^']*)'", body)) for name, body in UNION.findall(source)}


def inline_unions(source: str | None = None) -> list[str]:
    if source is None:
        source = TYPES.read_text(encoding="utf-8")
    return ANY_UNION.findall(NULL.sub("", UNION.sub("", source)))


def double_quoted(source: str | None = None) -> list[str]:
    if source is None:
        source = TYPES.read_text(encoding="utf-8")
    return QUOTED.findall(source)


def test_every_page_vocabulary_has_its_python_literal() -> None:
    assert set(page_vocabularies()) == set(VOCABULARIES)


def test_each_page_vocabulary_spells_the_values_python_spells() -> None:
    page = page_vocabularies()
    for name, literal in VOCABULARIES.items():
        assert page[name] == set(get_args(literal)), name


def test_no_string_union_is_spelled_inline() -> None:
    assert inline_unions() == []


def test_a_union_with_null_between_its_values_is_found_inline() -> None:
    assert len(inline_unions("  k: 'a' | null | 'b'\n")) == 1


def test_the_page_types_quote_with_single_quotes_only() -> None:
    assert double_quoted() == []


def test_a_double_quoted_literal_is_found() -> None:
    assert double_quoted('  k: "a" | "b"\n') == ['"a"', '"b"']


def test_a_nullable_or_commented_union_is_read() -> None:
    source = "export type A = 'x' | 'y' | null\nexport type B = 'p' | 'q' // note\n"
    assert page_vocabularies(source) == {"A": {"x", "y"}, "B": {"p", "q"}}


def stream_kinds(source: str | None = None) -> set[str]:
    """Every event kind the page's stream subscribes to."""
    if source is None:
        source = STREAM.read_text(encoding="utf-8")
    declared = STREAM_ARRAY.search(source)
    assert declared is not None
    return set(SINGLE_QUOTED.findall(declared.group(1)))


def page_builders(source: str | None = None) -> dict[str, re.Pattern[str]]:
    """The path each builder of `paths.ts` produces, its placeholders matching one segment."""
    if source is None:
        source = PATHS.read_text(encoding="utf-8")
    return {
        name: re.compile("[^/?#]+".join(re.escape(part) for part in PLACEHOLDERS.split(template)))
        for name, template in BUILDER.findall(source)
    }


def result_page_names(source: str | None = None) -> list[str]:
    """The result pages Python's calls of `result_link` write."""
    if source is None:
        source = CALCULATION.read_text(encoding="utf-8")
    return RESULT_PAGE.findall(source)


def kind_words(source: str | None = None) -> dict[str, tuple[str, str]]:
    """Each request kind the page words, with the label and the line it is shown by."""
    if source is None:
        source = KINDS.read_text(encoding="utf-8")
    blocks = KIND.split(source)
    words: dict[str, tuple[str, str]] = {}
    for name, body in zip(blocks[1::2], blocks[2::2], strict=True):
        label, line = KIND_LABEL.search(body), KIND_LINE.search(body)
        assert label is not None and line is not None, name
        words[name] = (label.group(1), line.group(1))
    return words


def test_the_page_words_every_request_kind() -> None:
    assert set(kind_words()) == set(get_args(RequestKind))


def test_a_kind_is_read_with_its_label_and_its_line() -> None:
    source = (
        "  return: {\n    label: 'Return with an objection',\n"
        "    named: false,\n    line: 'It stays open.',\n  },\n"
    )
    assert kind_words(source) == {"return": ("Return with an objection", "It stays open.")}


def test_the_page_subscribes_to_every_event_kind() -> None:
    assert stream_kinds() == set(get_args(EventKind))


def test_every_page_route_python_writes_is_one_the_page_serves(
    context: ServerContext, product_system: ProductSystem
) -> None:
    bound = dataclasses.replace(context, view_url=VIEW)
    builders = page_builders()
    routed = set(ROUTE.findall(RESULTS_EDITOR.read_text(encoding="utf-8")))
    read = set(READ_KEY.findall(RESULT_PARAMS.read_text(encoding="utf-8")))
    reference = product_system.reference_process
    assert reference is not None
    run = Run(
        id=uuid.uuid4(),
        product_system_id=product_system.id,
        at_hash="fixture",
        config=MonteCarloConfig(),
        posted_at=datetime.now(UTC),
    )
    for link in (
        bound.deep_link(product_system.id),
        simulation_link(bound, run),
        databases_link(bound),
        bound.page_at(ACCOUNTS_PATH),
        report_link(bound, uuid.uuid4()),
    ):
        assert link is not None
        assert any(p.fullmatch(urlsplit(link).path) for p in builders.values()), link
    pages = sorted(set(result_page_names()) | set(DECOMPOSITION_PAGES.values()))
    assert pages
    for page in pages:
        link = result_link(
            bound,
            product_system,
            page,
            method_id="gwp",
            impact_method="gwp",
            variants=("a", "b"),
            demand=[DemandItem(ref=ForegroundRef(code=reference), amount=2.0)],
            variant="a",
        )
        assert link is not None
        assert page in routed, page
        assert any(p.fullmatch(urlsplit(link).path) for p in builders.values()), link
        assert RESULT_QUERY <= set(parse_qs(urlsplit(link).query)) <= read, page


def contribution_limits(source: str | None = None) -> dict[str, int | float]:
    """The limits a new contribution starts at, under the names the calculation port writes."""
    if source is None:
        source = SETTINGS.read_text(encoding="utf-8")
    declared = LIMITS.search(source)
    assert declared is not None, "settings.ts declares no CONTRIBUTION_LIMITS"
    return {name: float(number) for name, number in LIMIT_FIELD.findall(declared.group(1))}


def new_block_body(source: str | None = None) -> str:
    """The builder a new block is made by, as settings.ts writes it."""
    if source is None:
        source = SETTINGS.read_text(encoding="utf-8")
    start = source.index("function newBlock(")
    return source[start : source.index("\n}\n", start)]


def test_the_page_starts_a_contribution_at_the_server_s_limits() -> None:
    """A new contribution names no limit of its own: settings.ts holds the port's four, once."""
    assert contribution_limits() == {
        "top_n": TOP_N,
        "cutoff": CUTOFF,
        "max_level": MAX_LEVEL,
        "max_nodes": MAX_NODES,
    }
    body = new_block_body()
    assert "...CONTRIBUTION_LIMITS" in body
    assert NUMBER.findall(body) == []


SHARE_CONSTANT = re.compile(r"^export const (\w+) = (['\"])(.*)\2$", re.MULTILINE)


def page_share_words(source: str | None = None) -> dict[str, str]:
    if source is None:
        source = SHARES.read_text(encoding="utf-8")
    return {name: value for name, _, value in SHARE_CONSTANT.findall(source)}


def test_the_report_s_english_share_words_are_the_page_s() -> None:
    page = page_share_words()
    assert page["DIRECT_SHARE"] == WORDS["share_direct"]["en"]
    assert page["OWN_SHARE"] == WORDS["share_own"]["en"]
    assert page["UPSTREAM_SHARE"] == WORDS["share_upstream"]["en"]
    assert page["DIRECT_LINE"] == WORDS["line_direct"]["en"]
    assert page["OWN_LINE"] == WORDS["line_own"]["en"]
    assert page["UPSTREAM_LINE"] == WORDS["line_upstream"]["en"]


TEMPLATE = re.compile(r"\x60([^\x60]*)\x60")


def format_body(name: str, source: str | None = None) -> str:
    if source is None:
        source = FORMAT.read_text(encoding="utf-8")
    start = source.index(f"export function {name}(")
    return source[start : source.index("\n}\n", start)]


def page_credit_loop_note(
    codes: list[str], variant: str | None = None, source: str | None = None
) -> str:
    templates = TEMPLATE.findall(format_body("creditLoopNote", source))
    loop = templates[0].replace("${codes.join(', ')}", ", ".join(codes))
    if variant is None:
        return loop[0].upper() + loop[1:]
    return templates[2].replace("${variant}", variant).replace("${loop}", loop)


def page_credit_inside_note(named: str, source: str | None = None) -> str:
    template = TEMPLATE.findall(format_body("creditInsideNote", source))[0]
    return template.replace("${named}", named)


def test_the_page_s_credit_sentences_are_the_core_s() -> None:
    codes = ["A", "B"]
    assert page_credit_loop_note(codes) == warnings_of([codes], [], [], [], "en")[0]
    assert page_credit_loop_note(codes, "Caso A") == case_loops("Caso A", [codes], "en")[0]
    assert page_credit_inside_note("Steel") == warnings_of([], [], ["Steel"], [], "en")[0]


INTERFACE = re.compile(r"export interface (\w+) \{([^{}]*)\}", re.DOTALL)


def interface_fields(source: str | None = None) -> dict[str, list[str]]:
    """The field names each interface of the page's types states, in their order."""
    if source is None:
        source = TYPES.read_text(encoding="utf-8")
    found: dict[str, list[str]] = {}
    for name, body in INTERFACE.findall(source):
        fields: list[str] = []
        for part in re.split(r"[;\n]", body):
            match = re.match(r"\s*(\w+)\s*:", part)
            if match:
                fields.append(match.group(1))
        found[name] = fields
    return found


def models_in(annotation: object) -> list[type[BaseModel]]:
    """Every model class this annotation holds, whatever it is nested in."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    found: list[type[BaseModel]] = []
    for arg in get_args(annotation):
        found.extend(models_in(arg))
    return found


def chart_models() -> dict[str, type[BaseModel]]:
    """Every model class a chart of the Chart union holds, by class name."""
    pending = models_in(Chart)
    found: dict[str, type[BaseModel]] = {}
    while pending:
        cls = pending.pop()
        if cls.__name__ in found:
            continue
        found[cls.__name__] = cls
        for field in cls.model_fields.values():
            pending.extend(models_in(field.annotation))
    return found


def test_every_chart_interface_holds_the_fields_of_its_model() -> None:
    interfaces = interface_fields()
    models = chart_models()
    assert {"Scale", "Tick"} <= set(models)
    assert set(models) <= set(interfaces)
    for name, model in models.items():
        assert interfaces[name] == list(model.model_fields), name


def test_each_draft_interface_holds_the_fields_of_its_model_in_order() -> None:
    interfaces = interface_fields()
    for name, model in (("DraftPart", DraftPart), ("DraftGroup", DraftGroup), ("Draft", Draft)):
        assert interfaces[name] == list(model.model_fields), name
