"""SQLite persistence for V36 cards, signals, forecasts and outcomes."""
import json, sqlite3
from pathlib import Path
from .models import IntelligenceCard
from .learning import ForecastRecord, OutcomeRecord

SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS intelligence_cards(card_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,ticker TEXT NOT NULL,as_of TEXT NOT NULL,opportunity_score REAL,risk_score REAL,evidence_confidence REAL NOT NULL,data_coverage REAL NOT NULL,methodology_version TEXT NOT NULL,warnings_json TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS signals(signal_id TEXT PRIMARY KEY,card_id TEXT NOT NULL REFERENCES intelligence_cards(card_id),name TEXT NOT NULL,value REAL,direction TEXT NOT NULL,evidence_level TEXT NOT NULL,confidence REAL NOT NULL,rationale TEXT NOT NULL,as_of TEXT NOT NULL,evidence_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS forecasts(forecast_id TEXT PRIMARY KEY,issuer_id TEXT NOT NULL,ticker TEXT NOT NULL,created_on TEXT NOT NULL,horizon_days INTEGER NOT NULL,predicted_direction TEXT NOT NULL,predicted_probability_up REAL NOT NULL,methodology_version TEXT NOT NULL,price_at_creation REAL);
CREATE TABLE IF NOT EXISTS outcomes(forecast_id TEXT PRIMARY KEY REFERENCES forecasts(forecast_id),measured_on TEXT NOT NULL,price_at_horizon REAL NOT NULL,total_return REAL NOT NULL,outcome_up INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_cards_issuer_date ON intelligence_cards(issuer_id,as_of);
CREATE INDEX IF NOT EXISTS idx_forecasts_created ON forecasts(created_on,methodology_version);
"""
class V36Store:
    def __init__(self,path: str | Path):
        self.db=sqlite3.connect(str(path)); self.db.execute("PRAGMA foreign_keys=ON"); self.db.executescript(SCHEMA); self.db.commit()
    def close(self): self.db.close()
    def save_card(self,card: IntelligenceCard,card_id: str):
        self.db.execute("INSERT OR REPLACE INTO intelligence_cards VALUES (?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",(card_id,card.issuer_id,card.ticker,card.as_of,card.opportunity_score,card.risk_score,card.evidence_confidence,card.data_coverage,card.methodology_version,json.dumps(card.warnings)))
        for idx,s in enumerate(card.signals):
            evidence=[e.__dict__ for e in s.evidence]
            self.db.execute("INSERT OR REPLACE INTO signals VALUES (?,?,?,?,?,?,?,?,?,?)",(f"{card_id}:{idx}:{s.name}",card_id,s.name,s.value,s.direction,s.evidence_level.value,s.confidence,s.rationale,s.as_of,json.dumps(evidence)))
        self.db.commit()
    def save_forecast(self,f: ForecastRecord):
        self.db.execute("INSERT OR REPLACE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?)",(f.forecast_id,f.issuer_id,f.ticker,f.created_on.isoformat(),f.horizon_days,f.predicted_direction,f.predicted_probability_up,f.methodology_version,f.price_at_creation)); self.db.commit()
    def save_outcome(self,o: OutcomeRecord):
        self.db.execute("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?)",(o.forecast_id,o.measured_on.isoformat(),o.price_at_horizon,o.total_return,int(o.outcome_up))); self.db.commit()
    def evaluation_rows(self,methodology_version: str | None=None):
        sql="SELECT f.*,o.measured_on,o.price_at_horizon,o.total_return,o.outcome_up FROM forecasts f JOIN outcomes o USING(forecast_id)"; args=()
        if methodology_version: sql+=" WHERE f.methodology_version=?"; args=(methodology_version,)
        sql+=" ORDER BY f.created_on"; cur=self.db.execute(sql,args); names=[x[0] for x in cur.description]
        return [dict(zip(names,row)) for row in cur.fetchall()]
