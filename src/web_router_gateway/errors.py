"""The one error the Gateway's configuration raises: its message is safe to print, and never holds a secret."""

from __future__ import annotations


class GatewayConfigError(Exception):
    """gateway.yaml, the environment or a secret reference is wrong; the message says where and why."""
