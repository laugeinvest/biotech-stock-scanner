"""Declarative registry for global discovery sources; secrets are never stored here."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable
import re
from urllib.parse import urlparse
from .adapters import AdapterBatch,MarketAdapter

@dataclass(frozen=True)
class SourceDefinition:
    source_id: str
    source_name: str
    market: str
    enabled: bool
    cadence: timedelta
    adapter_factory: Callable[[],MarketAdapter] | None = None
    credential_env_var: str | None = None
    expected_universe: int | None = None
    official_source_url: str = ""

    def __post_init__(self):
        if not isinstance(self.source_id, str) or not self.source_id.strip():
            raise ValueError("source ID is required")
        if not isinstance(self.source_name, str) or not self.source_name.strip():
            raise ValueError("source name is required")
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("source market is required")
        if not isinstance(self.enabled, bool):
            raise ValueError("source enabled flag must be a boolean")
        if not isinstance(self.cadence, timedelta) or self.cadence.total_seconds()<=0:
            raise ValueError("source cadence must be a positive timedelta")
        if self.adapter_factory is not None and not callable(self.adapter_factory):
            raise ValueError("adapter_factory must be callable when supplied")
        if self.expected_universe is not None and (
            not isinstance(self.expected_universe,int) or isinstance(self.expected_universe,bool) or self.expected_universe<=0
        ):
            raise ValueError("expected universe must be a positive integer")
        if not isinstance(self.official_source_url, str):
            raise ValueError("official source URL must be a string using HTTPS when supplied")
        if self.official_source_url:
            parsed_url = urlparse(self.official_source_url)
            if (parsed_url.scheme.casefold() != "https" or not parsed_url.hostname
                    or parsed_url.username is not None or parsed_url.password is not None):
                raise ValueError("official source URL must be an absolute HTTPS URL without credentials")
        if self.credential_env_var is not None and (
            not isinstance(self.credential_env_var, str)
            or re.fullmatch(r"[A-Z_][A-Z0-9_]*", self.credential_env_var) is None
        ):
            raise ValueError("credential env var must be a valid uppercase environment variable name")

class SourceRegistry:
    def __init__(self,definitions: tuple[SourceDefinition,...]=()):
        if not isinstance(definitions, (tuple, list)):
            raise TypeError("source definitions must be a tuple or list")
        self._definitions={}
        for definition in definitions:
            self.register(definition)

    def register(self,definition: SourceDefinition):
        if not isinstance(definition,SourceDefinition):
            raise TypeError("only SourceDefinition objects can be registered")
        if definition.source_id in self._definitions:
            raise ValueError(f"duplicate source ID: {definition.source_id}")
        if any(
            existing.source_name.casefold() == definition.source_name.casefold()
            for existing in self._definitions.values()
        ):
            raise ValueError(
                f"duplicate source name cannot be mapped to persisted coverage: {definition.source_name}"
            )
        self._definitions[definition.source_id]=definition

    def get(self,source_id: str) -> SourceDefinition:
        return self._definitions[source_id]

    def enabled(self) -> tuple[SourceDefinition,...]:
        return tuple(item for item in self._definitions.values() if item.enabled)

    def all(self) -> tuple[SourceDefinition,...]:
        return tuple(self._definitions.values())

    def markets(self) -> tuple[str,...]:
        return tuple(sorted({item.market.upper() for item in self._definitions.values()}))
