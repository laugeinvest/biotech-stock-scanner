"""SQLite evidence store for issuer, listing, fact and source provenance records."""
from __future__ import annotations
import json, sqlite3
from dataclasses import asdict, replace
from pathlib import Path
from typing import Iterable
from v35.core import Issuer, Listing, FinancialFact, SourceEvidence
from v35.identity import IssuerIdentifiers, canonical_issuer_key

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS issuers (
 issuer_id TEXT PRIMARY KEY, legal_name TEXT NOT NULL, country_code TEXT, lei TEXT, cik TEXT,
 primary_exchange TEXT, primary_ticker TEXT, website TEXT
);
CREATE TABLE IF NOT EXISTS listings (
 issuer_id TEXT NOT NULL REFERENCES issuers(issuer_id), ticker TEXT NOT NULL,
 exchange_mic TEXT, country_code TEXT, currency TEXT, share_class TEXT,
 listing_type TEXT NOT NULL, is_primary INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY (issuer_id, ticker, exchange_mic, share_class)
);
CREATE TABLE IF NOT EXISTS evidence (
 evidence_id TEXT PRIMARY KEY, source_name TEXT NOT NULL, source_url TEXT NOT NULL,
 retrieved_at TEXT NOT NULL, published_at TEXT, accession TEXT, document_type TEXT,
 excerpt TEXT, content_sha256 TEXT
);
CREATE TABLE IF NOT EXISTS financial_facts (
 fact_id TEXT PRIMARY KEY, issuer_id TEXT NOT NULL REFERENCES issuers(issuer_id),
 metric TEXT NOT NULL, value REAL, currency TEXT, unit TEXT, period_start TEXT,
 period_end TEXT, filing_date TEXT, status TEXT NOT NULL, evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
 extraction_method TEXT NOT NULL, original_value TEXT
);
CREATE TABLE IF NOT EXISTS issuer_identifiers (\n namespace TEXT NOT NULL, identifier_value TEXT NOT NULL, issuer_id TEXT NOT NULL REFERENCES issuers(issuer_id),\n PRIMARY KEY(namespace, identifier_value)\n);\nCREATE INDEX IF NOT EXISTS idx_identifiers_issuer ON issuer_identifiers(issuer_id);\nCREATE INDEX IF NOT EXISTS idx_facts_issuer_metric ON financial_facts(issuer_id, metric, period_end);
CREATE INDEX IF NOT EXISTS idx_listings_ticker ON listings(ticker);
"""

class EvidenceStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self):
        self.db.close()

    def upsert_issuer(self, issuer: Issuer):
        d = asdict(issuer)
        self.db.execute("""INSERT INTO issuers VALUES (:issuer_id,:legal_name,:country_code,:lei,:cik,:primary_exchange,:primary_ticker,:website)
          ON CONFLICT(issuer_id) DO UPDATE SET legal_name=excluded.legal_name,country_code=excluded.country_code,
          lei=excluded.lei,cik=excluded.cik,primary_exchange=excluded.primary_exchange,
          primary_ticker=excluded.primary_ticker,website=excluded.website""", d)
        self.db.commit()

    def upsert_identified_issuer(self, issuer: Issuer, identifiers: IssuerIdentifiers) -> str:
        """Persist an issuer under its authoritative identity and reserve its identifiers.

        Existing identifier-to-issuer conflicts are rejected; this method never
        silently merges two issuer records. Listings are stored separately.
        """
        issuer_id = canonical_issuer_key(identifiers)
        normalized_issuer = replace(
            issuer,
            issuer_id=issuer_id,
            lei=(identifiers.lei or issuer.lei),
            cik=(str(identifiers.cik).zfill(10) if identifiers.cik else issuer.cik),
        )
        identity_values = []
        if identifiers.lei:
            identity_values.append(("LEI", identifiers.lei.replace(" ", "").upper()))
        if identifiers.cik:
            identity_values.append(("CIK", str(identifiers.cik).strip().zfill(10)))
        if identifiers.edinet_code:
            identity_values.append(("EDINET", identifiers.edinet_code.strip().upper()))
        if identifiers.japan_corporate_number:
            identity_values.append(("JP_CORP", identifiers.japan_corporate_number.strip()))
        if identifiers.companies_house_number:
            identity_values.append(("UK_CH", identifiers.companies_house_number.strip().upper()))
        if identifiers.sedar_issuer_id:
            identity_values.append(("CA_SEDAR", identifiers.sedar_issuer_id.strip().upper()))
        if identifiers.asx_issuer_code:
            identity_values.append(("AU_ASX", identifiers.asx_issuer_code.strip().upper()))

        try:
            self.db.execute("BEGIN")
            self.db.execute("""INSERT INTO issuers VALUES (?,?,?,?,?,?,?,?)
              ON CONFLICT(issuer_id) DO UPDATE SET legal_name=excluded.legal_name,
              country_code=excluded.country_code,lei=excluded.lei,cik=excluded.cik,
              primary_exchange=excluded.primary_exchange,primary_ticker=excluded.primary_ticker,
              website=excluded.website""",
              (normalized_issuer.issuer_id, normalized_issuer.legal_name,
               normalized_issuer.country_code, normalized_issuer.lei, normalized_issuer.cik,
               normalized_issuer.primary_exchange, normalized_issuer.primary_ticker,
               normalized_issuer.website))
            for namespace, value in identity_values:
                row = self.db.execute(
                    "SELECT issuer_id FROM issuer_identifiers WHERE namespace=? AND identifier_value=?",
                    (namespace, value),
                ).fetchone()
                if row and row[0] != issuer_id:
                    raise ValueError(f"{namespace} identifier already belongs to {row[0]}")
                self.db.execute(
                    "INSERT OR IGNORE INTO issuer_identifiers(namespace,identifier_value,issuer_id) VALUES (?,?,?)",
                    (namespace, value, issuer_id),
                )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return issuer_id

    def issuer_id_for_identifier(self, namespace: str, value: str) -> str | None:
        namespace = namespace.strip().upper()
        normalized = value.strip().upper()
        if namespace == "CIK" and normalized.isdigit():
            normalized = normalized.zfill(10)
        elif namespace == "LEI":
            normalized = normalized.replace(" ", "")
        row = self.db.execute(
            "SELECT issuer_id FROM issuer_identifiers WHERE namespace=? AND identifier_value=?",
            (namespace, normalized),
        ).fetchone()
        return row[0] if row else None

    def upsert_listing(self, listing: Listing):
        d = asdict(listing); d["is_primary"] = int(d["is_primary"])
        self.db.execute("""INSERT INTO listings VALUES (:issuer_id,:ticker,:exchange_mic,:country_code,:currency,:share_class,:listing_type,:is_primary)
          ON CONFLICT(issuer_id,ticker,exchange_mic,share_class) DO UPDATE SET country_code=excluded.country_code,
          currency=excluded.currency,listing_type=excluded.listing_type,is_primary=excluded.is_primary""", d)
        self.db.commit()

    def add_evidence(self, evidence_id: str, evidence: SourceEvidence):
        d = asdict(evidence); d["evidence_id"] = evidence_id
        self.db.execute("""INSERT OR IGNORE INTO evidence VALUES (:evidence_id,:source_name,:source_url,:retrieved_at,
          :published_at,:accession,:document_type,:excerpt,:content_sha256)""", d)
        self.db.commit()

    def add_financial_fact(self, fact_id: str, fact: FinancialFact, evidence_id: str):
        self.db.execute("""INSERT OR REPLACE INTO financial_facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (fact_id, fact.issuer_id, fact.metric, fact.value, fact.currency, fact.unit, fact.period_start,
           fact.period_end, fact.filing_date, fact.status.value, evidence_id, fact.extraction_method, fact.original_value))
        self.db.commit()

    def facts(self, issuer_id: str, metric: str | None = None) -> list[dict]:
        sql = "SELECT * FROM financial_facts WHERE issuer_id=?"
        args: list = [issuer_id]
        if metric:
            sql += " AND metric=?"; args.append(metric)
        sql += " ORDER BY period_end DESC"
        cur = self.db.execute(sql, args)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def issuer_for_ticker(self, ticker: str) -> list[dict]:
        cur = self.db.execute("""SELECT i.*,l.ticker,l.exchange_mic,l.currency,l.share_class,l.is_primary
          FROM listings l JOIN issuers i USING(issuer_id) WHERE upper(l.ticker)=upper(?)""", (ticker,))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
