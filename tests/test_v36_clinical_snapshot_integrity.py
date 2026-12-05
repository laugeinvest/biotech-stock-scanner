import pytest

from v36.store import V36Store


def test_clinical_snapshot_loader_rejects_blank_run_id(tmp_path):
    store = V36Store(tmp_path / "clinical.sqlite")
    try:
        with pytest.raises(ValueError, match="run_id"):
            store.load_clinical_enrichment(" ")
    finally:
        store.close()


@pytest.mark.parametrize("payload", [
    "not-json",
    "[]",
    "{}",
    '{"studies": [], "sponsor_matches": [], "coverage": [], "conflicted_study_ids": [], "errors": "bad"}',
    '{"studies": [null], "sponsor_matches": [], "coverage": [], "conflicted_study_ids": [], "errors": []}',
])
def test_clinical_snapshot_loader_rejects_corrupted_payloads(tmp_path, payload):
    store = V36Store(tmp_path / "clinical-corrupt.sqlite")
    try:
        with store.db:
            store.db.execute(
                "INSERT INTO clinical_enrichment_runs(run_id,as_of,payload_json) VALUES (?,?,?)",
                ("corrupt-run", "2026-12-05", payload),
            )
        with pytest.raises(ValueError, match="snapshot"):
            store.load_clinical_enrichment("corrupt-run")
    finally:
        store.close()
