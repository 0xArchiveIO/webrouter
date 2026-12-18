"""How calls are routed and governed: routing profiles, policy, budget behaviour, privacy and telemetry."""

from __future__ import annotations

import math
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from web_router_gateway.config.base import Id, Section
from web_router_gateway.config.schema_server import check_url
from web_router_gateway.constants import MSG_BAD_TIMEZONE, MSG_BAD_UNPRICED


class RoutingProfile(Section):
    id: Id
    router: str = Field(min_length=1)


class Routing(Section):
    # Routing stays on this host unless the operator opts in to network deciders.
    external_deciders: bool = False
    default_profile: Id | None = None
    profiles: tuple[RoutingProfile, ...] = ()


class Domains(Section):
    deny: tuple[str, ...] = ()
    allow: tuple[str, ...] = ()


class PolicyRule(Section):
    methods: tuple[str, ...] | None = None
    unpriced: str = "deny"
    max_cost_per_call_usd: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    domains: Domains = Domains()
    allow_private_networks: bool = False

    @field_validator("unpriced")
    @classmethod
    def _unpriced_is_known(cls, value: str) -> str:
        if value in ("deny", "unmetered"):
            return value
        price = value.removeprefix("flat:")
        try:
            valid = price != value and math.isfinite(float(price)) and float(price) >= 0
        except ValueError:
            valid = False
        if not valid:
            raise ValueError(MSG_BAD_UNPRICED)
        return value


class Policy(Section):
    default: PolicyRule = PolicyRule()


class BudgetSettings(Section):
    on_store_error: Literal["deny", "allow_unbudgeted"] = "deny"
    on_orphan: Literal["charge_estimate"] = "charge_estimate"
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def _timezone_exists(cls, zone: str) -> str:
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(MSG_BAD_TIMEZONE.format(zone=zone)) from None
        return zone


class Privacy(Section):
    store_queries: bool = False
    store_urls: bool = False
    event_retention_days: int = Field(default=90, ge=1)
    job_request_retention_hours: int = Field(default=24, ge=1)


class Telemetry(Section):
    prometheus: bool = True
    otlp_endpoint: str | None = None

    @field_validator("otlp_endpoint")
    @classmethod
    def _endpoint_is_http(cls, url: str | None) -> str | None:
        return url if url is None else check_url(url)
