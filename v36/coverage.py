"""Explicit source and market coverage accounting; unknown denominator stays unknown."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime

_STATES={"NOT_CONFIGURED","NOT_RUN","SUCCESS","PARTIAL","FAILED"}

@dataclass(frozen=True)
class SourceCoverage:
    source_name: str
    market: str
    state: str
    retrieved_at: datetime | None
    discovered_records: int
    accepted_issuers: int
    rejected_records: int
    expected_universe: int | None = None
    warnings: tuple[str,...] = ()

    def __post_init__(self):
        if not isinstance(self.source_name, str) or not self.source_name.strip():
            raise ValueError("source name is required")
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("market is required")
        if not isinstance(self.warnings, tuple) or any(
            not isinstance(item, str) for item in self.warnings
        ):
            raise TypeError("source coverage warnings must be a tuple of strings")
        if not isinstance(self.state, str) or self.state not in _STATES:
            raise ValueError("invalid source coverage state")
        for value in (self.discovered_records,self.accepted_issuers,self.rejected_records):
            if not isinstance(value,int) or isinstance(value,bool) or value<0:
                raise ValueError("coverage counts must be non-negative integers")
        if self.accepted_issuers+self.rejected_records>self.discovered_records:
            raise ValueError("accepted plus rejected records cannot exceed discovered records")
        if self.expected_universe is not None and (not isinstance(self.expected_universe,int) or isinstance(self.expected_universe,bool) or self.expected_universe<=0):
            raise ValueError("expected universe must be a positive integer when known")
        if self.retrieved_at is not None and (
            not isinstance(self.retrieved_at, datetime)
            or self.retrieved_at.tzinfo is None
            or self.retrieved_at.utcoffset() is None
        ):
            raise ValueError("retrieved_at must be a timezone-aware datetime")
        if self.state in {"NOT_CONFIGURED","NOT_RUN","FAILED"} and self.accepted_issuers:
            raise ValueError("non-success source state cannot report accepted issuers")
        if self.state in {"NOT_CONFIGURED", "NOT_RUN"} and (
            self.discovered_records or self.rejected_records
        ):
            raise ValueError("unattempted sources cannot report discovered or rejected records")
        if self.rejected_records and self.state != "PARTIAL":
            raise ValueError("source coverage with rejected records must be PARTIAL")
        if self.state in {"NOT_CONFIGURED", "NOT_RUN"} and (
            self.discovered_records or self.rejected_records
        ):
            raise ValueError("unattempted sources cannot report discovered or rejected records")
        if self.rejected_records and self.state == "SUCCESS":
            raise ValueError("source with rejected records must be PARTIAL")

    @property
    def coverage_ratio(self) -> float | None:
        if self.expected_universe is None:
            return None
        return min(1.0,self.accepted_issuers/self.expected_universe)

@dataclass(frozen=True)
class MarketCoverage:
    market: str
    sources: tuple[SourceCoverage,...]

    def __post_init__(self):
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("market is required")
        if not isinstance(self.sources, tuple) or any(
            not isinstance(source, SourceCoverage) for source in self.sources
        ):
            raise TypeError("market sources must be a tuple of SourceCoverage records")
        if any(source.market.upper()!=self.market.upper() for source in self.sources):
            raise ValueError("market coverage cannot mix different markets")

    @property
    def configured_sources(self) -> int:
        return sum(1 for source in self.sources if source.state!="NOT_CONFIGURED")

    @property
    def successful_sources(self) -> int:
        return sum(1 for source in self.sources if source.state=="SUCCESS")

    @property
    def known_coverage_ratios(self) -> tuple[float,...]:
        return tuple(source.coverage_ratio for source in self.sources if source.coverage_ratio is not None)

    @property
    def coverage_ratio(self) -> float | None:
        # Multiple sources often overlap or cover different universes. Averaging
        # their percentages would imply a denominator that has not been measured.
        ratios=self.known_coverage_ratios
        return ratios[0] if len(ratios)==1 else None
