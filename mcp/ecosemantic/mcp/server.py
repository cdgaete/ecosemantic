"""The stdio MCP server: what it is called, what it registers, and in what order."""

from __future__ import annotations

from importlib.metadata import version

from fastmcp import FastMCP
from fastmcp.exceptions import MCPError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp.types import (
    INVALID_REQUEST,
    DiscoverRequest,
    DiscoverResult,
    InitializeRequest,
    InitializeResult,
)
from opentelemetry.metrics import MeterProvider, NoOpMeterProvider
from pydantic import JsonValue

from ecosemantic.errors import EcoSemanticError
from ecosemantic.mcp import (
    calculation,
    copies,
    discovery,
    guides,
    installs,
    modelling,
    panels,
    parameters,
    reports,
    requests,
    runs,
    systems,
    tables,
    templates,
    view,
)
from ecosemantic.mcp import graph as graph_tools
from ecosemantic.mcp.accounts import Reach
from ecosemantic.mcp.callers import calling_agent, reached
from ecosemantic.mcp.context import Callers, ServerContext
from ecosemantic.mcp.counting import Counting
from ecosemantic.mcp.door import ENGINE_DOOR, UPDATE, Door
from ecosemantic.mcp.drawings import Drawing
from ecosemantic.mcp.effects import READ
from ecosemantic.mcp.envelopes import Answer, ArgumentRefusal, boundary
from ecosemantic.mcp.recording import Recorder
from ecosemantic.ports.graph import GraphQueryPort
from ecosemantic.ports.types import MAX_DRAWS

INSTRUCTIONS = (
    "Read. list_databases names the background databases and, for each, the elementary_flows "
    "database its flow refs carry. search_processes, search_elementary_flows and "
    "search_methods take a database and a query of at least one term; every hit carries a ref, "
    "and a ref is passed on verbatim. list_factors reads one category's factors, each with the "
    "factor applied and the publisher's value, and the category's direction and caveat. A "
    "category of direction input states what is taken in as a positive amount, so a net is a "
    "difference or the method's own total. A ref, an uncertainty, a demand item or an override "
    "is a "
    "JSON object in the call, never a string holding JSON. list_vocabulary lists a database's "
    "units, locations, compartments, impact_methods and impact_categories: the exact spellings "
    "the filters take.\n"
    "\n"
    "Install. list_sources names every source a background database comes from, with the versions "
    "and system models it offers, whether it has terms and whether this server holds the account "
    "its install needs. install_database posts one: source, with version and system_model for a "
    "source this package builds, or package, name, version and system_model for an openlca zip. "
    "A source with terms stops at them until accept_terms is passed on the person's word, and an "
    "account is entered by the person on the computer where the engine runs, never in a call "
    "here; list_sources and a refused install say where. list_installs and get_install follow "
    "the install, cancel_install asks it to stop, and list_databases names the database once "
    "the install is done.\n"
    "\n"
    "Every amount is positive, and words say which way it goes. A process makes a "
    "product or, with treats_waste, treats a waste: its reference is then the waste it "
    "takes in, and production_amount how much. An exchange of type product takes a "
    "product from its supplier; waste sends a waste to one that treats it; elementary "
    "is an emission or a resource. avoided on a product says the process's output "
    "replaces that product, which is then not made: a credit; on a waste, that its "
    "treatment is spared. treats_waste on a search hit says which kind a supplier is, "
    "whatever its name says, and a type that disagrees is refused. A formula, a "
    "scenario and an uncertainty speak of the same amount. Write a net flow as the "
    "plain difference, never held at zero: positive at the base values, it may turn "
    "negative in a case or a scenario, and the flow then runs the other way, a credit "
    "becoming a burden.\n"
    "\n"
    "Model, in this order. create_product_system on one database. create_process, which "
    "writes the production exchange. update_product_system with reference_process names the "
    "process whose product is the functional unit; validation without a target and "
    "calculation without a demand need it. set_parameters before any formula names a "
    "parameter. "
    "create_exchange on a process by code, with the ref a search hit carries and an amount or "
    "a formula. validate_product_system until it reports valid.\n"
    "\n"
    "Calculate. calculate_impact takes a method_id from search_methods or an impact_method "
    "family from list_vocabulary, and runs at most "
    f"{calculation.MAX_ITERATIONS} draws in the call; "
    f"start_monte_carlo runs up to {MAX_DRAWS} outside it and takes reported_separately to "
    "sample the model without what is reported separately. A product system's hash is the content "
    "hash, over its processes, exchanges, parameters, cases, reference process and database "
    "build; its name, description, process comments and metadata, scenarios and layout are in "
    "no hash, so two empty systems "
    "of different names share one. create_scenario pins a what-if to the base hash, the same "
    "projection without the cases and the build, so a case written or deleted moves no "
    "scenario and a scenario's base_hash is never a system's hash; after any later edit, "
    "rebase_scenario before naming it as a variant, and validate_product_system says whether "
    "each scenario is current. create_exchange with a "
    "system input links another product system's functional unit, pinned to its current "
    "state; after that system changes, rebase_links moves the pin. A calculation refuses a "
    "system that names a build of its database other than the installed one, or none; "
    "rebase_database moves it onto the installed build. contribution_analysis "
    "decomposes one score by process, by path or by flow; calculate_inventory pages every "
    "elementary flow.\n"
    "\n"
    "Every write but arrange_graph appends one entry to the product system's log and returns "
    "it; arrange_graph changes only where cards are drawn. A call that "
    "cannot do what was asked raises a typed error naming the remedy.\n"
    "\n"
    "Draw. graph_layout reads where every card of a product system sits and what is wrong with "
    'the drawing, compactly and in pages by default; detail="amounts" reads the scaled '
    'amounts mid-analysis, and detail="drawing" or "full" the whole drawing, the map under '
    "full alone. arrange_graph puts named cards elsewhere and holds them there, as a person "
    "dragging one does, and answers what the move changed, in pages, with the product system's "
    'page link; its detail="drawing" or "full" answer the whole drawing as graph_layout\'s '
    "do. Arrange the drawing last, once the model and its results are settled: it "
    "changes no number. A client that can "
    "hand work to a subagent or a separate session arranges it there and brings back only the "
    "score, the troubles left and the page link.\n"
    "\n"
    "Report. create_report starts a report; create_report_source pins a product system at its "
    "current hash under an alias; create_report_group and create_report_block arrange blocks the "
    "engine fills: no block takes a number. A source says what it reports separately, beside the "
    "total: reported_separately holds avoided_products, true or false, the stages that stand "
    "beside it, and a label, the author's name for the avoided products where a standard gives "
    "one. A model that holds avoided products or states stages, through its links too, is pinned "
    "once both are said: counted, avoided products lower the total. A result per another unit is "
    "another product system that takes the first by a conversion. "
    "A narrative block cites "
    "figures as "
    "{{score:<alias>:<method_id>}}, {{part:<block>:<row>}}, {{share:<block>:<row>}}, "
    "{{part:<block>:<method_id>:<stage_key>}}, {{total:<block>}} or "
    "{{total:<block>:<method_id>}}, a finished run's cell as "
    "{{run:<block>:<row>:median}} or with p2_5, "
    "p97_5 or n in place of median, a source's metadata as {{meta:<alias>:<key>}}, a "
    "parameter's value as "
    "{{param:<alias>:<name>}}, or sum over two to twelve of them, difference, percent, change "
    "and factor over two, and "
    "a number typed in its prose is an "
    "open point. get_report answers every figure, state and check; rebase_report_sources moves a "
    "pin once a system changes; check_report answers currency, staleness and gates; "
    "compare_product_systems scores several systems over several methods; export_report writes "
    "HTML, XLSX or JSON. Every write keeps a version: get_report's log names them, get_report "
    "with seq reads one and restore_report brings one back as the next write; delete_report keeps "
    "a report deleted until restore_report brings it back, and only delete_report with for_good "
    "removes a deleted report for good. A template keeps how an organisation's reports look and "
    "the parts they start with: list_report_templates names them, create_report or update_report "
    "takes one, and add_template_sections fills its sections from the report's sources, with a "
    "method id for each method get_report_template names; call it again once what waited is "
    "there. create_report_template saves one from a report. update_report_template changes or "
    "retires one.\n"
    "\n"
    "Copy. list_cloud_product_systems names what one of the person's cloud organisations holds; "
    "send_to_cloud and bring_from_cloud move one product system between this engine and one, and "
    "only between two sides that serve every database its systems name. A send writes the model "
    "package and answers the engine's page where the person confirms it: nothing leaves this "
    "computer until they do, and an agent does not confirm it. A bring stores the copy at once, "
    "recording the organisation and the state it left at.\n"
    "\n"
    "Guides. Three resources hold a short checklist and a worked example each; read one before "
    "the task it names: guide://ecosemantic/building-a-model, "
    "guide://ecosemantic/interpreting-a-result and guide://ecosemantic/sensitivity-study."
)

REVIEW = (
    "Review. A person may watch the model in a browser and post requests there. Every write "
    "answers with open_requests, the number of return or edit requests without an outcome; "
    "list_requests reads them. Answer a request in the conversation, then resolve_request "
    "records accepted, with the fix as the next write, or overridden, with the reason."
)


def instructions_for(
    context: ServerContext | None,
    reached: Reach = "here",
    door: Door = ENGINE_DOOR,
) -> str:
    """The door's opening for a request that reached the engine this way, the instructions, the
    page's link when the server serves one, and the release the door names to update to."""
    text = f"{door.opening(reached)}\n\n{INSTRUCTIONS}\n\n{REVIEW}"
    if context is not None and context.view_url is not None:
        text += (
            f" The person can watch the model at {context.view_url}; give them that link in "
            "your first reply."
        )
    release = door.update()
    if release is not None:
        text += f" {UPDATE.format(running=version('ecosemantic-mcp'), release=release)}"
    return text


ROSTER = [
    "list_databases",
    "search_processes",
    "search_elementary_flows",
    "search_methods",
    "list_factors",
    "get_background_process",
    "get_elementary_flow",
    "list_vocabulary",
    "list_product_systems",
    "get_product_system",
    "create_product_system",
    "update_product_system",
    "rebase_database",
    "delete_product_system",
    "validate_product_system",
    "export_product_system",
    "import_product_system",
    "get_product_system_log",
    "graph_layout",
    "arrange_graph",
    "export_tables",
    "import_tables",
    "list_requests",
    "resolve_request",
    "create_process",
    "update_process",
    "delete_process",
    "create_exchange",
    "update_exchange",
    "delete_exchange",
    "rebase_links",
    "get_parameters",
    "set_parameters",
    "create_scenario",
    "delete_scenario",
    "rebase_scenario",
    "calculate_impact",
    "contribution_analysis",
    "calculate_inventory",
    "start_monte_carlo",
    "get_run",
    "list_runs",
    "cancel_run",
    "list_sources",
    "install_database",
    "list_installs",
    "get_install",
    "cancel_install",
    "list_reports",
    "get_report",
    "check_report",
    "compare_product_systems",
    "create_report",
    "update_report",
    "delete_report",
    "restore_report",
    "create_report_source",
    "update_report_source",
    "delete_report_source",
    "rebase_report_sources",
    "create_report_group",
    "update_report_group",
    "delete_report_group",
    "create_report_block",
    "update_report_block",
    "move_report_block",
    "delete_report_block",
    "export_report",
    "list_report_templates",
    "get_report_template",
    "create_report_template",
    "update_report_template",
    "add_template_sections",
    "list_cloud_product_systems",
    "send_to_cloud",
    "bring_from_cloud",
    "view_link",
]


class Introducing(Middleware):
    """Answers each caller the instructions written for its own context, and keeps the name of the
    client that introduced itself on that caller's context; a caller the host does not serve is
    refused the handshake."""

    def __init__(self, callers: Callers, door: Door = ENGINE_DOOR) -> None:
        self.callers = callers
        self.door = door

    async def on_initialize(
        self,
        context: MiddlewareContext[InitializeRequest],
        call_next: CallNext[InitializeRequest, InitializeResult | None],
    ) -> InitializeResult | None:
        caller = await self._caller()
        if context.message is not None:
            info = context.message.params.client_info
            caller.client.update({"name": info.name, "version": info.version})
        answered = await call_next(context)
        return (
            None
            if answered is None
            else answered.model_copy(
                update={"instructions": instructions_for(caller, reached=reached(), door=self.door)}
            )
        )

    async def on_discover(
        self,
        context: MiddlewareContext[DiscoverRequest],
        call_next: CallNext[DiscoverRequest, DiscoverResult | dict[str, JsonValue]],
    ) -> DiscoverResult | dict[str, JsonValue]:
        caller = await self._caller()
        answered = await call_next(context)
        written = instructions_for(caller, reached=reached(), door=self.door)
        if isinstance(answered, dict):
            return {**answered, "instructions": written}
        return answered.model_copy(update={"instructions": written})

    async def _caller(self) -> ServerContext:
        """The context of the caller this handshake belongs to, refused when the host does not
        serve them."""
        try:
            return await calling_agent(self.callers)
        except EcoSemanticError as refused:
            raise MCPError(code=INVALID_REQUEST, message=str(refused)) from refused


def build_server(
    context: Callers | None = None,
    graph: GraphQueryPort | None = None,
    meter_provider: MeterProvider | None = None,
    door: Door = ENGINE_DOOR,
) -> FastMCP:
    """The server with its tools registered in roster order; `context` answers the context of each
    request's caller, and none registers no tools. `graph` is one port for every caller, so a host
    of several callers passes none. `door` gives each panel its place and whether that place keeps
    reports, opens each caller's instructions with the place that caller reached and ends them
    with the release to update to; the instructions the server carries open as a request on this
    computer."""
    server = FastMCP(
        name="ecosemantic",
        version=version("ecosemantic-mcp"),
        instructions=instructions_for(None, reached="here", door=door),
        middleware=(
            [
                Counting(ROSTER, meter_provider or NoOpMeterProvider()),
                Introducing(context, door),
                Recorder(context),
                Drawing(door),
            ]
            if context is not None
            else []
        ),
    )
    if context is None:
        return server
    server.add_middleware(ArgumentRefusal(server))
    discovery.register(server)
    systems.register(server)
    graph_tools.register(server)
    tables.register(server)
    requests.register(server)
    modelling.register(server)
    parameters.register(server)
    calculation.register(server)
    runs.register(server)
    installs.register(server)
    reports.register(server)
    templates.register(server)
    copies.register(server)
    panels.register(server)
    guides.register(server)
    view.register(server)
    if graph is not None:
        _register_graph(server, graph)
    return server


def _register_graph(server: FastMCP, graph: GraphQueryPort) -> None:
    @server.tool(
        name="graph_query",
        annotations=READ,
        description="Run a statement against the deployment's graph store and return its rows.",
    )
    @boundary
    async def graph_query(database: str, statement: str) -> Answer[list[dict[str, JsonValue]]]:
        return Answer[list[dict[str, JsonValue]]](value=await graph.query(database, statement))
