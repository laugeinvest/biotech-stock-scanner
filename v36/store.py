"""SQLite persistence for V36 cards, signals, forecasts and outcomes."""
import json, sqlite3, hashlib
from pathlib import Path
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from .models import IntelligenceCard, stable_signal_id
from .learning import ForecastRecord, OutcomeRecord
from .coverage import SourceCoverage
from .fx import FxRate
from .models import FinancialFact

SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS intelligence_cards(card_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,ticker TEXT NOT NULL,as_of TEXT NOT NULL,opportunity_score REAL,risk_score REAL,evidence_confidence REAL NOT NULL,data_coverage REAL NOT NULL,methodology_version TEXT NOT NULL,warnings_json TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS signals(signal_id TEXT PRIMARY KEY,card_id TEXT NOT NULL REFERENCES intelligence_cards(card_id),name TEXT NOT NULL,value REAL,direction TEXT NOT NULL,evidence_level TEXT NOT NULL,confidence REAL NOT NULL,rationale TEXT NOT NULL,as_of TEXT NOT NULL,evidence_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS forecasts(forecast_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,ticker TEXT NOT NULL,created_on TEXT NOT NULL,horizon_days INTEGER NOT NULL,predicted_direction TEXT NOT NULL,predicted_probability_up REAL NOT NULL,methodology_version TEXT NOT NULL,price_at_creation REAL);
CREATE TABLE IF NOT EXISTS outcomes(forecast_id TEXT PRIMARY KEY REFERENCES forecasts(forecast_id),measured_on TEXT NOT NULL,price_at_horizon REAL NOT NULL,total_return REAL NOT NULL,outcome_up INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS source_coverage(coverage_id TEXT PRIMARY KEY,source_name TEXT NOT NULL,market TEXT NOT NULL,state TEXT NOT NULL,retrieved_at TEXT,discovered_records INTEGER NOT NULL,accepted_issuers INTEGER NOT NULL,rejected_records INTEGER NOT NULL,expected_universe INTEGER,warnings_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS issuer_profiles(profile_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,as_of TEXT NOT NULL,payload_json TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS issuer_records(record_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,as_of TEXT NOT NULL,payload_json TEXT NOT NULL,source_provenance_json TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_issuer_records_id_date ON issuer_records(issuer_id,as_of);
CREATE TABLE IF NOT EXISTS clinical_enrichment_runs(run_id TEXT PRIMARY KEY,as_of TEXT NOT NULL,payload_json TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS issuer_identifier_observations(observation_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,namespace TEXT NOT NULL,value TEXT NOT NULL,source_name TEXT NOT NULL,source_url TEXT NOT NULL,observed_at TEXT NOT NULL,verified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fx_rate_observations(rate_id TEXT PRIMARY KEY,base_currency TEXT NOT NULL,quote_currency TEXT NOT NULL,rate TEXT NOT NULL,effective_date TEXT NOT NULL,source_name TEXT NOT NULL,source_url TEXT NOT NULL,retrieved_at TEXT NOT NULL,verified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS financial_fact_observations(fact_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,concept TEXT NOT NULL,value TEXT NOT NULL,currency TEXT NOT NULL,period_end TEXT NOT NULL,unit TEXT NOT NULL,source_name TEXT NOT NULL,source_url TEXT NOT NULL,retrieved_at TEXT NOT NULL,verified INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_financial_fact_issuer_period ON financial_fact_observations(issuer_id,period_end,concept);
CREATE INDEX IF NOT EXISTS idx_fx_pair_date ON fx_rate_observations(base_currency,quote_currency,effective_date);
CREATE INDEX IF NOT EXISTS idx_identifier_lookup ON issuer_identifier_observations(namespace,value);
CREATE INDEX IF NOT EXISTS idx_profiles_issuer_date ON issuer_profiles(issuer_id,as_of);
CREATE INDEX IF NOT EXISTS idx_cards_issuer_date ON intelligence_cards(issuer_id,as_of);
CREATE INDEX IF NOT EXISTS idx_forecasts_created ON forecasts(created_on,methodology_version);
"""
def _require_canonical_iso_date(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} date is required")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} date must be a canonical ISO calendar date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field_name} date must use canonical YYYY-MM-DD format")


def _json_value(value):
    """Convert typed profile data to deterministic, loss-explicit JSON primitives."""
    if is_dataclass(value):
        return {field.name:_json_value(getattr(value,field.name)) for field in fields(value)}
    if isinstance(value,dict):
        return {str(key):_json_value(item) for key,item in value.items()}
    if isinstance(value,(tuple,list)):
        return [_json_value(item) for item in value]
    if isinstance(value,Enum):
        return value.value
    if isinstance(value,(datetime,date)):
        return value.isoformat()
    if isinstance(value,Decimal):
        return str(value)
    if value is None or isinstance(value,(str,int,float,bool)):
        return value
    raise TypeError(f"unsupported profile serialization type: {type(value).__name__}")


class V36Store:
    def __init__(self,path: str | Path):
        self.db=sqlite3.connect(str(path))
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self):
        self.db.close()

    def save_card(self,card: IntelligenceCard,card_id: str):
        values=(card_id,card.issuer_id,card.ticker,card.as_of,card.opportunity_score,card.risk_score,
            card.evidence_confidence,card.data_coverage,card.methodology_version,json.dumps(card.warnings))
        with self.db:
            self.db.execute("""INSERT INTO intelligence_cards
                (card_id,issuer_id,ticker,as_of,opportunity_score,risk_score,evidence_confidence,data_coverage,methodology_version,warnings_json)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(card_id) DO UPDATE SET issuer_id=excluded.issuer_id,ticker=excluded.ticker,
                as_of=excluded.as_of,opportunity_score=excluded.opportunity_score,risk_score=excluded.risk_score,
                evidence_confidence=excluded.evidence_confidence,data_coverage=excluded.data_coverage,
                methodology_version=excluded.methodology_version,warnings_json=excluded.warnings_json""",values)
            self.db.execute("DELETE FROM signals WHERE card_id=?",(card_id,))
            for signal in card.signals:
                evidence=[e.__dict__ for e in signal.evidence]
                self.db.execute("INSERT INTO signals VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (stable_signal_id(signal),card_id,signal.name,signal.value,signal.direction,
                     signal.evidence_level.value,signal.confidence,signal.rationale,signal.as_of,json.dumps(evidence)))

    def save_forecast(self,f: ForecastRecord):
        with self.db:
            self.db.execute("""INSERT INTO forecasts VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(forecast_id) DO UPDATE SET issuer_id=excluded.issuer_id,ticker=excluded.ticker,
                created_on=excluded.created_on,horizon_days=excluded.horizon_days,
                predicted_direction=excluded.predicted_direction,
                predicted_probability_up=excluded.predicted_probability_up,
                methodology_version=excluded.methodology_version,price_at_creation=excluded.price_at_creation""",
                (f.forecast_id,f.issuer_id,f.ticker,f.created_on.isoformat(),f.horizon_days,
                 f.predicted_direction,f.predicted_probability_up,f.methodology_version,f.price_at_creation))

    def save_outcome(self,o: OutcomeRecord):
        with self.db:
            self.db.execute("""INSERT INTO outcomes VALUES (?,?,?,?,?)
                ON CONFLICT(forecast_id) DO UPDATE SET measured_on=excluded.measured_on,
                price_at_horizon=excluded.price_at_horizon,total_return=excluded.total_return,
                outcome_up=excluded.outcome_up""",
                (o.forecast_id,o.measured_on.isoformat(),o.price_at_horizon,o.total_return,int(o.outcome_up)))


    def save_clinical_enrichment(self,enrichment,as_of: str):
        """Persist a deterministic, auditable ClinicalTrials.gov enrichment snapshot."""
        from .clinical_enrichment import ClinicalTrialsEnrichment
        if not isinstance(enrichment,ClinicalTrialsEnrichment):
            raise TypeError("enrichment must be a ClinicalTrialsEnrichment")
        _require_canonical_iso_date(as_of, "clinical enrichment as_of")
        payload_json=json.dumps(
            _json_value(enrichment),sort_keys=True,separators=(",",":"),allow_nan=False
        )
        run_id=hashlib.sha256(
            f"{as_of}|{payload_json}".encode("utf-8")
        ).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO clinical_enrichment_runs(run_id,as_of,payload_json)
                VALUES (?,?,?) ON CONFLICT(run_id) DO NOTHING""",
                (run_id,as_of,payload_json))
        return run_id

    def clinical_enrichment_rows(self,as_of: str | None=None):
        sql="SELECT run_id,as_of,payload_json,created_at FROM clinical_enrichment_runs"
        args=()
        if as_of is not None:
            sql+=" WHERE as_of=?"
            args=(as_of,)
        sql+=" ORDER BY as_of,created_at,run_id"
        cur=self.db.execute(sql,args)
        names=[item[0] for item in cur.description]
        rows=[]
        for row in cur.fetchall():
            item=dict(zip(names,row))
            item["payload"]=json.loads(item.pop("payload_json"))
            rows.append(item)
        return rows

    def load_clinical_enrichment(self,run_id: str):
        """Rehydrate one persisted clinical snapshot into its typed evidence objects."""
        from datetime import datetime
        from .clinical_enrichment import (
            ClinicalIssuerCoverage,
            ClinicalTrialsEnrichment,
        )
        from .clinical_trials import ClinicalStudyLead, SponsorMatch

        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("clinical enrichment run_id must be a non-empty string")
        row=self.db.execute(
            "SELECT payload_json FROM clinical_enrichment_runs WHERE run_id=?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"clinical enrichment run not found: {run_id}")
        try:
            payload=json.loads(row[0])
            if not isinstance(payload, dict):
                raise ValueError("snapshot payload must be an object")
            for key in ("studies", "sponsor_matches", "coverage",
                        "conflicted_study_ids", "errors"):
                if not isinstance(payload.get(key), list):
                    raise ValueError(f"snapshot field {key} must be a list")
            if any(not isinstance(item, dict) for item in payload["studies"]):
                raise ValueError("snapshot studies must contain objects")
            if any(not isinstance(item, dict) for item in payload["sponsor_matches"]):
                raise ValueError("snapshot sponsor matches must contain objects")
            if any(not isinstance(item, dict) for item in payload["coverage"]):
                raise ValueError("snapshot coverage must contain objects")
            if any(not isinstance(item, str) for item in payload["conflicted_study_ids"]):
                raise ValueError("snapshot conflicted study IDs must be strings")
            if any(not isinstance(item, str) for item in payload["errors"]):
                raise ValueError("snapshot errors must be strings")
            studies=tuple(ClinicalStudyLead(
                **{
                    **item,
                    "phase":tuple(item.get("phase",())),
                    "conditions":tuple(item.get("conditions",())),
                    "interventions":tuple(item.get("interventions",())),
                    "retrieved_at":datetime.fromisoformat(item["retrieved_at"]),
                }
            ) for item in payload["studies"])
            matches=tuple(SponsorMatch(**item) for item in payload["sponsor_matches"])
            coverage=tuple(ClinicalIssuerCoverage(
                **{
                    **item,
                    "warnings":tuple(item.get("warnings",())),
                }
            ) for item in payload["coverage"])
            return ClinicalTrialsEnrichment(
                studies=studies,
                sponsor_matches=matches,
                coverage=coverage,
                conflicted_study_ids=tuple(payload["conflicted_study_ids"]),
                errors=tuple(payload["errors"]),
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"clinical enrichment snapshot is malformed: {exc}") from exc

    def save_issuer_profile(self,profile):
        """Persist a complete issuer-profile snapshot without dropping evidence fields."""
        if not isinstance(getattr(profile,"issuer_id",None), str) or not profile.issuer_id.strip():
            raise ValueError("issuer profile requires issuer_id")
        _require_canonical_iso_date(getattr(profile,"as_of",None), "issuer profile as_of")
        payload=_json_value(profile)
        payload_json=json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False)
        profile_id=hashlib.sha256(
            f"{profile.issuer_id}|{profile.as_of}|{payload_json}".encode("utf-8")
        ).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO issuer_profiles(profile_id,issuer_id,as_of,payload_json)
                VALUES (?,?,?,?) ON CONFLICT(profile_id) DO NOTHING""",
                (profile_id,profile.issuer_id,profile.as_of,payload_json))
        return profile_id

    def save_issuer_profiles(self,profiles):
        """Persist a batch of profile snapshots in one SQLite transaction."""
        from .issuer_profile import IssuerProfile
        if not isinstance(profiles, (tuple, list)):
            raise TypeError("issuer profiles must be a tuple or list")
        prepared=[]
        seen_issuers=set()
        for profile in profiles:
            if not isinstance(profile, IssuerProfile):
                raise TypeError("every profile must be an IssuerProfile")
            if not isinstance(profile.issuer_id,str) or not profile.issuer_id.strip():
                raise ValueError("issuer profile requires issuer_id")
            if profile.issuer_id in seen_issuers:
                raise ValueError("profile batch contains duplicate issuer IDs")
            seen_issuers.add(profile.issuer_id)
            _require_canonical_iso_date(getattr(profile,"as_of",None),"issuer profile as_of")
            payload_json=json.dumps(_json_value(profile),sort_keys=True,separators=(",",":"),allow_nan=False)
            profile_id=hashlib.sha256(
                f"{profile.issuer_id}|{profile.as_of}|{payload_json}".encode("utf-8")
            ).hexdigest()
            prepared.append((profile_id,profile.issuer_id,profile.as_of,payload_json))
        with self.db:
            self.db.executemany("""INSERT INTO issuer_profiles(profile_id,issuer_id,as_of,payload_json)
                VALUES (?,?,?,?) ON CONFLICT(profile_id) DO NOTHING""",prepared)
        return tuple(row[0] for row in prepared)

    def issuer_profile_rows(self,issuer_id: str | None=None):
        sql="SELECT profile_id,issuer_id,as_of,payload_json,created_at FROM issuer_profiles"
        args=()
        if issuer_id is not None:
            sql+=" WHERE issuer_id=?"
            args=(issuer_id,)
        sql+=" ORDER BY as_of,created_at,profile_id"
        cur=self.db.execute(sql,args)
        names=[item[0] for item in cur.description]
        rows=[]
        for row in cur.fetchall():
            item=dict(zip(names,row))
            item["payload"]=json.loads(item.pop("payload_json"))
            rows.append(item)
        return rows

    def save_issuer_discovery_batch(self, records, as_of: str):
        """Atomically persist issuer snapshots and their observed identifiers.

        Each record is (issuer, source_provenance, identifier_sources), where
        identifier_sources contains (source_name, source_url, observed_at) tuples.
        """
        _require_canonical_iso_date(as_of, "issuer discovery as_of")
        from .issuers import Issuer
        if not isinstance(records, (tuple, list)):
            raise TypeError("issuer discovery records must be a tuple or list")
        prepared_records = []
        prepared_identifiers = []
        seen_issuer_ids = set()
        for issuer, source_provenance, identifier_sources in records:
            if not isinstance(issuer, Issuer):
                raise TypeError("issuer discovery batch entries must contain Issuer records")
            issuer_id = getattr(issuer, "issuer_id", None)
            if not isinstance(issuer_id, str) or not issuer_id.strip():
                raise ValueError("issuer snapshot requires issuer_id")
            if issuer_id in seen_issuer_ids:
                raise ValueError("issuer discovery batch contains duplicate issuer IDs")
            seen_issuer_ids.add(issuer_id)
            payload_json = json.dumps(
                _json_value(issuer), sort_keys=True, separators=(",", ":"), allow_nan=False
            )
            if not isinstance(source_provenance, (tuple, list)):
                raise TypeError("source provenance must be a tuple or list")
            if not isinstance(identifier_sources, (tuple, list)):
                raise TypeError("identifier sources must be a tuple or list")
            provenance = []
            for item in source_provenance:
                if (not isinstance(item, dict) or not isinstance(item.get("source_name"), str)
                        or not item["source_name"].strip() or not isinstance(item.get("source_url"), str)
                        or not item["source_url"].startswith("https://")):
                    raise ValueError("source provenance requires a source name and HTTPS source URL")
                provenance.append((item["source_name"], item["source_url"]))
            provenance = sorted(set(provenance))
            provenance_set = set(provenance)
            provenance_json = json.dumps(
                [{"source_name": name, "source_url": url} for name, url in provenance],
                sort_keys=True, separators=(",", ":")
            )
            record_id = hashlib.sha256(
                f"{issuer_id}|{as_of}|{payload_json}|{provenance_json}".encode()
            ).hexdigest()
            prepared_records.append((record_id, issuer_id, as_of, payload_json, provenance_json))

            identifiers = []
            if getattr(issuer, "lei", None):
                identifiers.append(("LEI", issuer.lei))
            for listing in getattr(issuer, "listings", ()):
                if listing.isin:
                    identifiers.append(("ISIN", listing.isin))
            for identifier_source in identifier_sources:
                if not isinstance(identifier_source, (tuple, list)) or len(identifier_source) != 3:
                    raise ValueError("each identifier source must contain source name, URL and observation time")
                source_name, source_url, observed_at = identifier_source
                if (not isinstance(source_name, str) or not source_name.strip()
                        or not isinstance(source_url, str) or not source_url.startswith("https://")
                        or not isinstance(observed_at, str) or not observed_at.strip()):
                    raise ValueError("identifier observation requires source name, HTTPS URL and observation time")
                if (source_name, source_url) not in provenance_set:
                    raise ValueError("identifier observation source must exist in issuer provenance")
                try:
                    observed_datetime = datetime.fromisoformat(observed_at)
                except ValueError as exc:
                    raise ValueError("identifier observation time must be ISO datetime") from exc
                if observed_datetime.tzinfo is None or observed_datetime.utcoffset() is None:
                    raise ValueError("identifier observation time must be timezone-aware")
                for namespace, value in sorted(set(identifiers)):
                    observation_id = hashlib.sha256(
                        f"{issuer_id}|{namespace}|{value}|{source_name}|{source_url}|{observed_at}".encode()
                    ).hexdigest()
                    prepared_identifiers.append((
                        observation_id, issuer_id, namespace, value,
                        source_name, source_url, observed_at
                    ))

        with self.db:
            record_cursor = self.db.executemany("""INSERT INTO issuer_records
                (record_id,issuer_id,as_of,payload_json,source_provenance_json)
                VALUES (?,?,?,?,?) ON CONFLICT(record_id) DO NOTHING""", prepared_records)
            identifier_cursor = self.db.executemany("""INSERT INTO issuer_identifier_observations
                (observation_id,issuer_id,namespace,value,source_name,source_url,observed_at,verified)
                VALUES (?,?,?,?,?,?,?,0) ON CONFLICT(observation_id) DO NOTHING""",
                prepared_identifiers)
        return max(record_cursor.rowcount, 0), max(identifier_cursor.rowcount, 0)

    def save_issuer_snapshot(self,issuer,as_of: str,source_provenance):
        """Persist a deterministic issuer/listing snapshot with the exact source references."""
        if not isinstance(getattr(issuer,"issuer_id",None), str) or not issuer.issuer_id.strip():
            raise ValueError("issuer snapshot requires issuer_id")
        _require_canonical_iso_date(as_of, "issuer snapshot as_of")
        payload_json=json.dumps(_json_value(issuer),sort_keys=True,separators=(",",":"),allow_nan=False)
        provenance=[]
        for item in source_provenance:
            if not isinstance(item,dict) or not item.get("source_name") or not item.get("source_url"):
                raise ValueError("source provenance requires source_name and source_url")
            provenance.append({"source_name":str(item["source_name"]),"source_url":str(item["source_url"])})
        provenance=sorted({(x["source_name"],x["source_url"]) for x in provenance})
        provenance_json=json.dumps([{"source_name":n,"source_url":u} for n,u in provenance],sort_keys=True,separators=(",",":"))
        record_id=hashlib.sha256(f"{issuer.issuer_id}|{as_of}|{payload_json}|{provenance_json}".encode()).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO issuer_records(record_id,issuer_id,as_of,payload_json,source_provenance_json)
                VALUES (?,?,?,?,?) ON CONFLICT(record_id) DO NOTHING""",
                (record_id,issuer.issuer_id,as_of,payload_json,provenance_json))
        return record_id

    def save_issuer_identifiers_from_snapshot(self,issuer,source_name: str,source_url: str,observed_at: str):
        """Store only identifiers explicitly present on the issuer/listings; never infer or verify them."""
        if not source_name.strip() or not source_url.startswith("https://") or not observed_at.strip():
            raise ValueError("identifier observation requires source name, HTTPS URL and observation time")
        identifiers=[]
        if getattr(issuer,"lei",None):
            identifiers.append(("LEI",issuer.lei))
        for listing in getattr(issuer,"listings",()):
            if listing.isin:
                identifiers.append(("ISIN",listing.isin))
        saved=0
        with self.db:
            for namespace,value in sorted(set(identifiers)):
                observation_id=hashlib.sha256(
                    f"{issuer.issuer_id}|{namespace}|{value}|{source_name}|{source_url}|{observed_at}".encode()
                ).hexdigest()
                cursor=self.db.execute("""INSERT INTO issuer_identifier_observations
                    (observation_id,issuer_id,namespace,value,source_name,source_url,observed_at,verified)
                    VALUES (?,?,?,?,?,?,?,0) ON CONFLICT(observation_id) DO NOTHING""",
                    (observation_id,issuer.issuer_id,namespace,value,source_name,source_url,observed_at))
                saved+=max(cursor.rowcount,0)
        return saved

    def issuer_identifier_rows(self,issuer_id: str | None=None):
        sql="SELECT issuer_id,namespace,value,source_name,source_url,observed_at,verified FROM issuer_identifier_observations"
        args=()
        if issuer_id is not None:
            sql+=" WHERE issuer_id=?"
            args=(issuer_id,)
        sql+=" ORDER BY issuer_id,namespace,value,observed_at"
        cur=self.db.execute(sql,args)
        names=[item[0] for item in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]

    def issuer_record_rows(self,issuer_id: str | None=None):
        sql="SELECT record_id,issuer_id,as_of,payload_json,source_provenance_json,created_at FROM issuer_records"
        args=()
        if issuer_id is not None:
            sql+=" WHERE issuer_id=?"
            args=(issuer_id,)
        sql+=" ORDER BY as_of,created_at,record_id"
        cur=self.db.execute(sql,args)
        names=[item[0] for item in cur.description]
        rows=[]
        for row in cur.fetchall():
            item=dict(zip(names,row))
            item["payload"]=json.loads(item.pop("payload_json"))
            item["source_provenance"]=json.loads(item.pop("source_provenance_json"))
            rows.append(item)
        return rows

    def save_financial_fact(self,issuer_id: str,concept: str,fact: FinancialFact):
        """Persist one issuer-linked accounting observation with immutable source provenance."""
        if not isinstance(fact,FinancialFact):
            raise TypeError("fact must be a FinancialFact")
        if not isinstance(issuer_id,str) or not issuer_id.strip():
            raise ValueError("issuer ID is required")
        if not isinstance(concept,str) or not concept.strip():
            raise ValueError("financial concept is required")
        fact_id=hashlib.sha256(
            f"{issuer_id}|{concept}|{fact.value}|{fact.currency}|{fact.period_end.isoformat()}|{fact.unit}|{fact.source_name}|{fact.source_url}|{fact.retrieved_at.isoformat()}|{int(fact.verified)}".encode()
        ).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO financial_fact_observations
                (fact_id,issuer_id,concept,value,currency,period_end,unit,source_name,source_url,retrieved_at,verified)
                VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(fact_id) DO NOTHING""",
                (fact_id,issuer_id,concept,str(fact.value),fact.currency,fact.period_end.isoformat(),
                 fact.unit,fact.source_name,fact.source_url,fact.retrieved_at.isoformat(),int(fact.verified)))
        return fact_id

    def save_financial_facts(self, issuer_id: str, observations):
        """Atomically persist a batch of (canonical_concept, FinancialFact) pairs."""
        if not isinstance(issuer_id, str) or not issuer_id.strip():
            raise ValueError("issuer ID is required")
        if not isinstance(observations, (tuple, list)):
            raise TypeError("financial observations must be a tuple or list")
        prepared = []
        seen = set()
        for concept, fact in observations:
            if not isinstance(concept, str) or not concept.strip():
                raise ValueError("financial concept is required")
            if not isinstance(fact, FinancialFact):
                raise TypeError("every financial observation must contain a FinancialFact")
            fact_id = hashlib.sha256(
                f"{issuer_id}|{concept}|{fact.value}|{fact.currency}|{fact.period_end.isoformat()}|{fact.unit}|{fact.source_name}|{fact.source_url}|{fact.retrieved_at.isoformat()}|{int(fact.verified)}".encode()
            ).hexdigest()
            if fact_id in seen:
                raise ValueError("financial batch contains duplicate observations")
            seen.add(fact_id)
            prepared.append((
                fact_id, issuer_id, concept, str(fact.value), fact.currency,
                fact.period_end.isoformat(), fact.unit, fact.source_name,
                fact.source_url, fact.retrieved_at.isoformat(), int(fact.verified),
            ))
        with self.db:
            cursor = self.db.executemany("""INSERT INTO financial_fact_observations
                (fact_id,issuer_id,concept,value,currency,period_end,unit,source_name,source_url,retrieved_at,verified)
                VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(fact_id) DO NOTHING""", prepared)
        return max(cursor.rowcount, 0)

    def financial_fact_rows(self,issuer_id: str | None=None,concept: str | None=None):
        sql="SELECT fact_id,issuer_id,concept,value,currency,period_end,unit,source_name,source_url,retrieved_at,verified FROM financial_fact_observations WHERE 1=1"
        args=[]
        if issuer_id is not None:
            sql+=" AND issuer_id=?"
            args.append(issuer_id)
        if concept is not None:
            sql+=" AND concept=?"
            args.append(concept)
        sql+=" ORDER BY issuer_id,concept,period_end,source_name,fact_id"
        cur=self.db.execute(sql,tuple(args))
        names=[item[0] for item in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]

    def load_financial_facts(self,issuer_id: str,concept: str | None=None):
        """Rehydrate source facts without converting currencies or changing verification."""
        from datetime import date
        from decimal import Decimal
        return tuple((row["concept"],FinancialFact(
            value=Decimal(row["value"]),currency=row["currency"],
            period_end=date.fromisoformat(row["period_end"]),unit=row["unit"],
            source_name=row["source_name"],source_url=row["source_url"],
            retrieved_at=date.fromisoformat(row["retrieved_at"]),verified=bool(row["verified"])
        )) for row in self.financial_fact_rows(issuer_id,concept))

    def issuer_financial_facts(self,issuer_id: str):
        """Return all typed source facts for one issuer in deterministic period/concept order."""
        return tuple(fact for _,fact in self.load_financial_facts(issuer_id))

    def save_fx_rate(self,rate: FxRate):
        """Persist one dated FX observation; never overwrite another source observation."""
        if not isinstance(rate,FxRate):
            raise TypeError("rate must be an FxRate")
        rate_id=hashlib.sha256(
            f"{rate.base_currency}|{rate.quote_currency}|{rate.rate}|{rate.effective_date.isoformat()}|{rate.source_name}|{rate.source_url}|{rate.retrieved_at.isoformat()}|{int(rate.verified)}".encode()
        ).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO fx_rate_observations
                (rate_id,base_currency,quote_currency,rate,effective_date,source_name,source_url,retrieved_at,verified)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(rate_id) DO NOTHING""",
                (rate_id,rate.base_currency,rate.quote_currency,str(rate.rate),rate.effective_date.isoformat(),
                 rate.source_name,rate.source_url,rate.retrieved_at.isoformat(),int(rate.verified)))
        return rate_id

    def save_fx_rates(self, rates):
        """Atomically persist a batch of dated FX observations."""
        if not isinstance(rates, (tuple, list)):
            raise TypeError("FX rates must be a tuple or list")
        prepared = []
        seen = set()
        for rate in rates:
            if not isinstance(rate, FxRate):
                raise TypeError("every FX observation must be an FxRate")
            rate_id = hashlib.sha256(
                f"{rate.base_currency}|{rate.quote_currency}|{rate.rate}|{rate.effective_date.isoformat()}|{rate.source_name}|{rate.source_url}|{rate.retrieved_at.isoformat()}|{int(rate.verified)}".encode()
            ).hexdigest()
            if rate_id in seen:
                raise ValueError("FX batch contains duplicate observations")
            seen.add(rate_id)
            prepared.append((
                rate_id, rate.base_currency, rate.quote_currency, str(rate.rate),
                rate.effective_date.isoformat(), rate.source_name, rate.source_url,
                rate.retrieved_at.isoformat(), int(rate.verified),
            ))
        with self.db:
            cursor = self.db.executemany("""INSERT INTO fx_rate_observations
                (rate_id,base_currency,quote_currency,rate,effective_date,source_name,source_url,retrieved_at,verified)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(rate_id) DO NOTHING""", prepared)
        return max(cursor.rowcount, 0)

    def fx_rate_rows(self,base_currency: str | None=None,quote_currency: str | None=None,
                     effective_date: str | None=None):
        sql="SELECT rate_id,base_currency,quote_currency,rate,effective_date,source_name,source_url,retrieved_at,verified FROM fx_rate_observations WHERE 1=1"
        args=[]
        if base_currency is not None:
            sql+=" AND base_currency=?"
            args.append(base_currency)
        if quote_currency is not None:
            sql+=" AND quote_currency=?"
            args.append(quote_currency)
        if effective_date is not None:
            sql+=" AND effective_date=?"
            args.append(effective_date)
        sql+=" ORDER BY effective_date,base_currency,quote_currency,source_name,rate_id"
        cur=self.db.execute(sql,tuple(args))
        names=[item[0] for item in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]

    def load_fx_rates(self,base_currency: str | None=None,quote_currency: str | None=None,
                      effective_date: str | None=None):
        """Rehydrate persisted observations as typed FxRate values for conversion."""
        from datetime import date
        from decimal import Decimal
        return tuple(FxRate(
            base_currency=row["base_currency"],
            quote_currency=row["quote_currency"],
            rate=Decimal(row["rate"]),
            effective_date=date.fromisoformat(row["effective_date"]),
            source_name=row["source_name"],
            source_url=row["source_url"],
            retrieved_at=date.fromisoformat(row["retrieved_at"]),
            verified=bool(row["verified"]),
        ) for row in self.fx_rate_rows(base_currency,quote_currency,effective_date))

    def save_coverages(self, coverages):
        """Atomically upsert a validated collection of source coverage records."""
        if not isinstance(coverages, (tuple, list)):
            raise TypeError("coverage records must be a tuple or list")
        prepared = []
        seen = set()
        for coverage in coverages:
            if not isinstance(coverage, SourceCoverage):
                raise TypeError("every coverage record must be a SourceCoverage")
            timestamp = coverage.retrieved_at.isoformat() if coverage.retrieved_at else None
            identity = f"{coverage.source_name}|{coverage.market}|{coverage.state}|{timestamp or 'no-timestamp'}"
            coverage_id = hashlib.sha256(identity.encode()).hexdigest()
            if coverage_id in seen:
                raise ValueError("coverage batch contains duplicate record identities")
            seen.add(coverage_id)
            prepared.append((
                coverage_id, coverage.source_name, coverage.market, coverage.state,
                timestamp, coverage.discovered_records, coverage.accepted_issuers,
                coverage.rejected_records, coverage.expected_universe,
                json.dumps(coverage.warnings),
            ))
        with self.db:
            self.db.executemany("""INSERT INTO source_coverage VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(coverage_id) DO UPDATE SET state=excluded.state,retrieved_at=excluded.retrieved_at,
                discovered_records=excluded.discovered_records,accepted_issuers=excluded.accepted_issuers,
                rejected_records=excluded.rejected_records,expected_universe=excluded.expected_universe,
                warnings_json=excluded.warnings_json""", prepared)
        return len(prepared)

    def save_coverage(self, coverage: SourceCoverage):
        return self.save_coverages((coverage,))

    def source_coverage_rows(self,market: str | None=None):
        sql="SELECT * FROM source_coverage"
        args=()
        if market:
            sql+=" WHERE market=?"
            args=(market.upper(),)
        sql+=" ORDER BY market,source_name,retrieved_at"
        cur=self.db.execute(sql,args)
        names=[x[0] for x in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]


    def load_source_coverage(self, markets, as_of: str):
        """Load typed source-coverage observations for markets as known on a date."""
        if not isinstance(markets, (tuple, list, set)):
            raise TypeError("markets must be a tuple, list or set")
        normalized = set()
        for market in markets:
            if not isinstance(market, str) or not market.strip():
                raise ValueError("market codes must be non-empty strings")
            normalized.add(market.upper())
        try:
            cutoff = date.fromisoformat(as_of)
        except (TypeError, ValueError) as exc:
            raise ValueError("coverage as_of must be a canonical ISO date") from exc
        if cutoff.isoformat() != as_of:
            raise ValueError("coverage as_of must be a canonical ISO date")
        rows = self.source_coverage_rows()
        result = []
        for row in rows:
            if row["market"].upper() not in normalized:
                continue
            retrieved_at = (
                datetime.fromisoformat(row["retrieved_at"])
                if row["retrieved_at"] else None
            )
            if retrieved_at is not None and retrieved_at.date() > cutoff:
                continue
            warnings = json.loads(row["warnings_json"])
            result.append(SourceCoverage(
                source_name=row["source_name"],
                market=row["market"],
                state=row["state"],
                retrieved_at=retrieved_at,
                discovered_records=row["discovered_records"],
                accepted_issuers=row["accepted_issuers"],
                rejected_records=row["rejected_records"],
                expected_universe=row["expected_universe"],
                warnings=tuple(warnings),
            ))
        return tuple(result)

    def latest_source_attempts(self):
        """Return the latest actual attempt per source; NOT_RUN snapshots do not reset cadence."""
        cur=self.db.execute("""SELECT source_name,market,retrieved_at,state FROM source_coverage
            WHERE state IN ('SUCCESS','PARTIAL','FAILED') AND retrieved_at IS NOT NULL
            ORDER BY rowid""")
        latest={}
        for source_name,market,retrieved_at,state in cur.fetchall():
            # Registry IDs are supplied by orchestration; this method exposes source names.
            latest[source_name]={"market":market,"retrieved_at":retrieved_at,"state":state}
        return latest

    def evaluation_rows(self,methodology_version: str | None=None):
        sql="SELECT f.*,o.measured_on,o.price_at_horizon,o.total_return,o.outcome_up FROM forecasts f JOIN outcomes o USING(forecast_id)"
        args=()
        if methodology_version:
            sql+=" WHERE f.methodology_version=?"
            args=(methodology_version,)
        sql+=" ORDER BY f.created_on"
        cur=self.db.execute(sql,args)
        names=[x[0] for x in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]
