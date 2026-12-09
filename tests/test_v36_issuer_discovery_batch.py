from datetime import datetime, timezone

import pytest

from v36.issuers import Issuer, Listing
from v36.store import V36Store


def valid_record(issuer_id="issuer-1"):
    issuer = Issuer(
        issuer_id, "Example Bio", "US", lei="A" * 20,
        listings=(Listing("EXB", "NASDAQ", "US", "USD",
                          isin="US0378331005", is_primary=True),),
    )
    provenance = ({"source_name": "SEC EDGAR", "source_url": "https://www.sec.gov"},)
    identifiers = (("SEC EDGAR", "https://www.sec.gov",
                    "2026-12-05T12:00:00+00:00"),)
    return issuer, provenance, identifiers


def test_issuer_discovery_batch_persists_snapshot_and_identifiers_atomically(tmp_path):
    store = V36Store(tmp_path / "discovery.sqlite")
    try:
        saved, identifiers = store.save_issuer_discovery_batch(
            (valid_record(),), "2026-12-05"
        )
        assert saved == 1
        assert identifiers == 2
        assert len(store.issuer_record_rows("issuer-1")) == 1
        assert len(store.issuer_identifier_rows("issuer-1")) == 2
    finally:
        store.close()


def test_issuer_discovery_batch_is_idempotent(tmp_path):
    store = V36Store(tmp_path / "idempotent.sqlite")
    try:
        batch = (valid_record(),)
        first = store.save_issuer_discovery_batch(batch, "2026-12-05")
        second = store.save_issuer_discovery_batch(batch, "2026-12-05")
        assert first == (1, 2)
        assert second == (0, 0)
        assert len(store.issuer_record_rows()) == 1
        assert len(store.issuer_identifier_rows()) == 2
    finally:
        store.close()


def test_issuer_discovery_batch_validates_every_record_before_writing(tmp_path):
    store = V36Store(tmp_path / "atomic.sqlite")
    bad = (
        Issuer("issuer-2", "Bad Bio", "US"),
        ({"source_name": "Broken", "source_url": "http://not-https.example"},),
        (),
    )
    try:
        with pytest.raises(ValueError, match="HTTPS"):
            store.save_issuer_discovery_batch(
                (valid_record(), bad), "2026-12-05"
            )
        assert store.issuer_record_rows() == []
        assert store.issuer_identifier_rows() == []
    finally:
        store.close()


def test_issuer_discovery_batch_rejects_duplicate_issuer_ids(tmp_path):
    store = V36Store(tmp_path / "duplicates.sqlite")
    try:
        with pytest.raises(ValueError, match="duplicate issuer IDs"):
            store.save_issuer_discovery_batch(
                (valid_record(), valid_record()), "2026-12-05"
            )
        assert store.issuer_record_rows() == []
    finally:
        store.close()



def test_issuer_discovery_batch_requires_typed_issuer_records(tmp_path):
    store = V36Store(tmp_path / "typed-issuer.sqlite")
    try:
        with pytest.raises(TypeError, match="Issuer records"):
            store.save_issuer_discovery_batch(
                ((object(), (), ()),), "2026-12-05"
            )
        assert store.issuer_record_rows() == []
    finally:
        store.close()



@pytest.mark.parametrize("observed_at", [
    "not-a-date",
    "2026-12-05T12:00:00",
])
def test_issuer_discovery_batch_rejects_naive_or_invalid_identifier_times(tmp_path, observed_at):
    store = V36Store(tmp_path / "identifier-time.sqlite")
    issuer, provenance, _ = valid_record()
    try:
        with pytest.raises(ValueError, match="observation time"):
            store.save_issuer_discovery_batch(
                ((issuer, provenance, (("SEC EDGAR", "https://www.sec.gov", observed_at),)),),
                "2026-12-05",
            )
        assert store.issuer_record_rows() == []
    finally:
        store.close()


def test_issuer_discovery_batch_rejects_identifier_source_without_provenance(tmp_path):
    store = V36Store(tmp_path / "identifier-provenance.sqlite")
    issuer, provenance, _ = valid_record()
    try:
        with pytest.raises(ValueError, match="must exist in issuer provenance"):
            store.save_issuer_discovery_batch(
                ((issuer, provenance, (("Other Source", "https://other.example",
                                        "2026-12-05T12:00:00+00:00"),)),),
                "2026-12-05",
            )
        assert store.issuer_record_rows() == []
    finally:
        store.close()
