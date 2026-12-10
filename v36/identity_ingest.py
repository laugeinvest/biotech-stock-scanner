"""Atomic integration of adapter issuer batches and typed identifiers."""
from __future__ import annotations

from dataclasses import dataclass

from .adapters import AdapterBatch
from .issuer_identifiers import IssuerIdentifier, IssuerIdentifierRegistry


@dataclass(frozen=True)
class IdentityIngestResult:
    source_name: str
    market: str
    issuer_count: int
    identifier_count: int
    warnings: tuple[str, ...]


def ingest_batch_identity(
    batch: AdapterBatch,
    identifiers: tuple[IssuerIdentifier, ...],
    registry: IssuerIdentifierRegistry,
) -> IdentityIngestResult:
    """Register identifiers only when they refer to issuers present in the same batch.

    Validate all caller-controlled containers before inspecting their contents or
    touching the registry. The registry itself commits atomically, so a malformed
    batch or identifier collision cannot leave partial identity state behind.
    """
    if not isinstance(batch, AdapterBatch):
        raise ValueError("batch must be a validated AdapterBatch")
    if not isinstance(identifiers, (tuple, list)):
        raise TypeError("identifiers must be a tuple or list of IssuerIdentifier records")
    if any(not isinstance(record, IssuerIdentifier) for record in identifiers):
        raise TypeError("every identifier must be an IssuerIdentifier")
    if not isinstance(registry, IssuerIdentifierRegistry):
        raise TypeError("registry must be an IssuerIdentifierRegistry")

    issuer_ids = {issuer.issuer_id for issuer in batch.issuers}
    foreign = [record.issuer_id for record in identifiers if record.issuer_id not in issuer_ids]
    if foreign:
        raise ValueError("identifier references an issuer not present in the supplied adapter batch")

    # register_many stages all changes before committing; a collision leaves the registry unchanged.
    registry.register_many(identifiers)
    warnings = list(batch.warnings)
    if len(identifiers) < len(batch.issuers):
        warnings.append("Some issuers have no additional typed identifier in this batch")
    return IdentityIngestResult(
        batch.source_name, batch.market, len(batch.issuers), len(identifiers), tuple(warnings)
    )
