"""Secret references: ``env:NAME`` or ``file:/absolute/path``, never the secret itself.

The configuration only ever holds the reference, so printing or exporting it is always safe.
:func:`resolve` reads the secret at the moment a component needs it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, SecretStr

from web_router_gateway.constants import (
    MSG_BAD_ENV_NAME,
    MSG_BAD_FILE_PATH,
    MSG_ENV_UNSET,
    MSG_FILE_EMPTY,
    MSG_FILE_UNREADABLE,
    MSG_NOT_A_REFERENCE,
    REF_ENV,
    REF_FILE,
)
from web_router_gateway.errors import GatewayConfigError

_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def check_reference(text: str) -> str:
    """Accept a well-formed reference unchanged; the errors never quote the text, which may be a secret."""
    if text.startswith(REF_ENV):
        if not _ENV_NAME.fullmatch(text.removeprefix(REF_ENV)):
            raise ValueError(MSG_BAD_ENV_NAME)
    elif text.startswith(REF_FILE):
        if not Path(text.removeprefix(REF_FILE)).is_absolute():
            raise ValueError(MSG_BAD_FILE_PATH)
    else:
        raise ValueError(MSG_NOT_A_REFERENCE)
    return text


SecretRef = Annotated[str, AfterValidator(check_reference)]


def resolve(reference: str, environ: Mapping[str, str] | None = None) -> SecretStr:
    """The secret a reference points to. Raises :class:`GatewayConfigError` naming the variable or file."""
    check_reference(reference)
    if reference.startswith(REF_ENV):
        name = reference.removeprefix(REF_ENV)
        value = (os.environ if environ is None else environ).get(name, "")
        if not value.strip():
            raise GatewayConfigError(MSG_ENV_UNSET.format(name=name))
        return SecretStr(value)
    path = Path(reference.removeprefix(REF_FILE))
    try:
        # One trailing newline is how editors and `echo` end a file, not part of the secret.
        value = path.read_text(encoding="utf-8-sig").removesuffix("\n").removesuffix("\r")
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__
        raise GatewayConfigError(MSG_FILE_UNREADABLE.format(path=path, reason=reason)) from None
    if not value.strip():
        raise GatewayConfigError(MSG_FILE_EMPTY.format(path=path))
    return SecretStr(value)
