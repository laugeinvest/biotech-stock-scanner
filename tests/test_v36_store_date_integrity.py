import pytest

from v36.clinical_enrichment import ClinicalTrialsEnrichment
from v36.store import V36Store


def empty_enrichment():
    return ClinicalTrialsEnrichment((), (), (), (), ())


@pytest.mark.parametrize(
    "as_of",
    ["2026-2-05", "2026-02-30", "2026-02-05T00:00:00", " 2026-02-05", "2026-02-05 "],
)
def test_clinical_enrichment_snapshot_rejects_noncanonical_dates(tmp_path, as_of):
    store = V36Store(tmp_path / "v36.sqlite")
    try:
        with pytest.raises(ValueError):
            store.save_clinical_enrichment(empty_enrichment(), as_of)
    finally:
        store.close()


def test_clinical_enrichment_snapshot_accepts_canonical_date(tmp_path):
    store = V36Store(tmp_path / "v36.sqlite")
    try:
        run_id = store.save_clinical_enrichment(empty_enrichment(), "2026-02-05")
        rows = store.clinical_enrichment_rows("2026-02-05")
        assert rows[0]["run_id"] == run_id
        assert rows[0]["as_of"] == "2026-02-05"
    finally:
        store.close()
