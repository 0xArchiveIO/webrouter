"""Describe only the methods and job handles available through this MCP session."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from web_router.constants import (
    MCP_TOOL_ANSWER,
    MCP_TOOL_BROWSE,
    MCP_TOOL_BROWSE_STATUS,
    MCP_TOOL_DESCRIPTIONS,
    MCP_TOOL_EXTRACT,
    MCP_TOOL_PROPERTIES,
    MCP_TOOL_RESEARCH,
    MCP_TOOL_RESEARCH_STATUS,
    MCP_TOOL_SEARCH,
)
from web_router.constants_data_driven import DATA_DRIVEN_ROUTER_NAME
from web_router.constants_fallback import FALLBACK_NAME_KEY, FALLBACK_ROUTER_NAME
from web_router.constants_mcp import (
    MCP_DESC_BROWSE_STATUS_ROUTED,
    MCP_DESC_RESEARCH_STATUS_ROUTED,
    MCP_DESC_STATUS_ONLY,
    MCP_DESC_WEB_RUN,
    MCP_DESC_WEB_RUN_ROUTED,
    MCP_DESC_WEB_RUN_SEARCH_ONLY,
    MCP_DESC_WEB_RUN_UNAVAILABLE,
    MCP_TOOL_WEB_RUN,
    MCP_WEB_RUN_ASK_FACT,
    MCP_WEB_RUN_ASK_LIST,
    MCP_WEB_RUN_ASK_PAGE,
    MCP_WEB_RUN_BROWSE_BILL,
    MCP_WEB_RUN_EXTRACT,
    MCP_WEB_RUN_JOB,
    MCP_WEB_RUN_NO_EXTRACT,
    MCP_WEB_RUN_PROMPT_ROUTED,
    MCP_WEB_RUN_VERIFY,
)
from web_router.constants_mcp_context import MCP_TOOL_PARTNERS
from web_router.constants_prefer import PREFERRED_ROUTER_NAME
from web_router.constants_routing import CHEAPEST_ROUTER_NAME, RULES_ROUTER_NAME
from web_router.mcp import methods
from web_router.mcp.routing_config import McpRouting
from web_router.routing.candidates import REQUEST_OF
from web_router.routing.registry import is_builtin

_STATUS = {
    MCP_TOOL_RESEARCH_STATUS: (MCP_TOOL_RESEARCH, MCP_DESC_RESEARCH_STATUS_ROUTED),
    MCP_TOOL_BROWSE_STATUS: (MCP_TOOL_BROWSE, MCP_DESC_BROWSE_STATUS_ROUTED),
}


def _possible(router: object, config: Mapping[str, Any] | None) -> set[str]:
    """The methods ``router`` can pick, known only for the library's own routers; any other may pick any method.

    A fallback chain can pick what any member can, and search, which a plan runs when no member decides.
    """
    if not isinstance(router, str) or not is_builtin(router):
        return set(REQUEST_OF)
    if router in (CHEAPEST_ROUTER_NAME, PREFERRED_ROUTER_NAME):
        return {MCP_TOOL_SEARCH}
    if router == RULES_ROUTER_NAME:
        return {MCP_TOOL_SEARCH, MCP_TOOL_EXTRACT, MCP_TOOL_RESEARCH}
    if router == DATA_DRIVEN_ROUTER_NAME:
        left_out = {MCP_TOOL_ANSWER} | (set() if (config or {}).get("browse") else {MCP_TOOL_BROWSE})
        return {str(method) for method in REQUEST_OF} - left_out
    if router == FALLBACK_ROUTER_NAME:
        found = {MCP_TOOL_SEARCH}
        for member in (config or {}).get("routers") or ():
            if isinstance(member, Mapping):  # a name beside that router's own config, as the chain builds it
                own = {key: value for key, value in member.items() if key != FALLBACK_NAME_KEY}
                found |= _possible(member.get(FALLBACK_NAME_KEY), own)
            else:
                found |= _possible(member, None)
        return found
    return set(REQUEST_OF)


def eligible(routing: McpRouting, served: Collection[str]) -> tuple[str, ...]:
    """Which methods are served, have a backend and can be picked by the configured router."""
    if MCP_TOOL_WEB_RUN not in served:
        return ()
    possible = {MCP_TOOL_SEARCH} if routing.router is None else _possible(routing.router, routing.router_config)
    return tuple(t for t in REQUEST_OF if t in possible and t in served and methods.usable(methods.METHODS[t]))


def chooses(routing: McpRouting, served: Collection[str]) -> bool:
    """Whether ``web_run`` chooses between methods here, so agents should send it each thing they need."""
    return routing.router is not None and len(eligible(routing, served)) > 1


def _asks(choices: Collection[str]) -> str:
    """What to ask ``web_run`` for, by what its methods can deliver."""
    kinds = [MCP_WEB_RUN_ASK_FACT]
    if MCP_TOOL_EXTRACT in choices or MCP_TOOL_BROWSE in choices:
        kinds.append(MCP_WEB_RUN_ASK_PAGE)
    if MCP_TOOL_RESEARCH in choices:
        kinds.append(MCP_WEB_RUN_ASK_LIST)
    return kinds[0] if len(kinds) == 1 else ", ".join(kinds[:-1]) + " or " + kinds[-1]


def description(tool: str, routing: McpRouting, served: Collection[str]) -> str:
    """The tool's description before the server fills in wait times."""
    if tool in _STATUS:
        starter, routed = _STATUS[tool]
        if starter not in served:
            return MCP_DESC_STATUS_ONLY.replace("{method}", starter)
        if routing.router is not None and starter in eligible(routing, served):
            return routed
    if tool != MCP_TOOL_WEB_RUN:
        return MCP_TOOL_DESCRIPTIONS[tool]
    choices = eligible(routing, served)
    if not choices:
        return MCP_DESC_WEB_RUN_UNAVAILABLE
    if routing.router is None:
        return MCP_DESC_WEB_RUN
    if choices == (MCP_TOOL_SEARCH,):
        return MCP_DESC_WEB_RUN_SEARCH_ONLY
    return _routed(choices, served)


def _routed(choices: tuple[str, ...], served: Collection[str]) -> str:
    """``web_run``'s description for a router that chooses between ``choices``."""
    text = MCP_DESC_WEB_RUN_ROUTED.format(asks=_asks(choices), methods=", ".join(choices))
    for method in (MCP_TOOL_RESEARCH, MCP_TOOL_BROWSE):
        if method in choices:
            text += MCP_WEB_RUN_JOB.format(method=method.capitalize(), status=MCP_TOOL_PARTNERS[method])
    if MCP_TOOL_BROWSE in choices:
        text += MCP_WEB_RUN_BROWSE_BILL
    if MCP_TOOL_RESEARCH in choices:
        text += MCP_WEB_RUN_VERIFY + (MCP_WEB_RUN_EXTRACT if MCP_TOOL_EXTRACT in served else MCP_WEB_RUN_NO_EXTRACT)
    return text


def properties(tool: str, routing: McpRouting) -> dict[str, Any]:
    """The input properties with a prompt appropriate to a routed call."""
    found: dict[str, Any] = dict(MCP_TOOL_PROPERTIES[tool])
    if tool == MCP_TOOL_WEB_RUN and routing.router is not None:
        found["prompt"] = {**found["prompt"], "description": MCP_WEB_RUN_PROMPT_ROUTED}
    return found
