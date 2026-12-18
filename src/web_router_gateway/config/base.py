"""What every gateway.yaml section shares: unknown keys are errors and a loaded value never changes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

# A short slug, so ids read the same in YAML, the CLI, URLs and logs.
Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,62}$")]


class Section(BaseModel):
    """A frozen, strict section of gateway.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)
