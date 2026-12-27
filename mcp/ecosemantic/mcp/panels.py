"""The five in-chat panels: UI resources a host renders beside a tool's result."""

from __future__ import annotations

from collections.abc import Callable
from importlib import resources
from importlib.metadata import version

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig, ResourceCSP
from fastmcp.utilities.mime import UI_MIME_TYPE

PANELS: dict[str, str] = {
    "comparison": "ui://ecosemantic/comparison.html",
    "contribution": "ui://ecosemantic/contribution.html",
    "impact": "ui://ecosemantic/impact.html",
    "inventory": "ui://ecosemantic/inventory.html",
    "report": "ui://ecosemantic/report.html",
}

PANEL_KEY = "ecosemantic/panel"


COMMON = "/* common */"
COMMON_STYLE = "/* common style */"
VERSION_PLACEHOLDER = "__ECOSEMANTIC_VERSION__"


def _panel_file(name: str) -> str:
    """The text of one file the panels are served from, read from package data."""
    return (resources.files("ecosemantic.mcp") / "panels" / name).read_text(encoding="utf-8")


def panel(name: str) -> AppConfig:
    """The app configuration a tool carries: its resource and a policy that loads nothing."""
    return AppConfig(
        resource_uri=PANELS[name], csp=ResourceCSP(connect_domains=[], resource_domains=[])
    )


def html(name: str) -> str:
    """The panel's document, with the line `/* common style */` replaced by the text of
    `common.css` and `/* common */` by the text of `common.js`, the style and script every panel
    shares, and its `VERSION_PLACEHOLDER` by the installed `ecosemantic-mcp` version the panel
    reports to its host, so each served panel is one self-contained document."""
    return (
        _panel_file(f"{name}.html")
        .replace(COMMON_STYLE, _panel_file("common.css"))
        .replace(COMMON, _panel_file("common.js"))
        .replace(VERSION_PLACEHOLDER, version("ecosemantic-mcp"))
    )


def _reader(name: str) -> Callable[[], str]:
    def read() -> str:
        return html(name)

    read.__name__ = f"{name}_panel"
    return read


CARRIED_BY: dict[str, str] = {
    "comparison": "compare_product_systems",
    "contribution": "contribution_analysis",
    "impact": "calculate_impact",
    "inventory": "calculate_inventory",
    "report": "get_report",
}


def register(server: FastMCP) -> None:
    """Register the five resources, each described by the tool that carries it, so a host can
    fetch what the tools name."""
    for name, uri in PANELS.items():
        server.resource(
            uri,
            name=f"{name}_panel",
            mime_type=UI_MIME_TYPE,
            description=(
                f"A figure that carries no data: the host fills it with the result of "
                f"{CARRIED_BY[name]}, the call beside it, and renders it in the chat."
            ),
        )(_reader(name))
