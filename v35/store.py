"""SQLite evidence store for issuer, listing, fact and source provenance records."""
from __future__ import annotations
import json, sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Iterable
from v35.core import Issuer, Listing, FinancialFact, SourceEvidence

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
CREATE INDEX IF NOT EXISTS idx_facts_issuer_metric ON financial_facts(issuer_id, metric, period_end);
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
