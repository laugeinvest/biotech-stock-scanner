"""Default inventory of relevant official global discovery and clinical sources.

Only explicitly injected adapter factories are enabled. This module does not claim
that a listed source already has a production-ready connector.
"""
from __future__ import annotations
from datetime import timedelta
from .source_registry import SourceDefinition,SourceRegistry

_SOURCE_CATALOG=(
    ("sec-edgar","SEC EDGAR company_tickers_exchange","US","https://www.sec.gov/edgar"),
    ("asx-directory","Australian Securities Exchange listed companies","AU","https://www.asx.com.au"),
    ("sedar-plus","Canadian SEDAR+ issuer filings","CA","https://www.sedarplus.ca"),
    ("uk-fca-rns","United Kingdom FCA and issuer announcements","GB","https://www.fca.org.uk/markets/primary-markets"),
    ("esef-eu","European Single Electronic Format filings","EU","https://www.esma.europa.eu"),
    ("edinet-jp","Japan FSA EDINET filings","JP","https://disclosure2.edinet-fsa.go.jp"),
    ("dart-kr","South Korea DART corporate disclosures","KR","https://englishdart.fss.or.kr"),
    ("hkexnews","Hong Kong Exchange issuer announcements","HK","https://www.hkexnews.hk"),
    ("clinicaltrials-global","ClinicalTrials.gov study registry","GLOBAL","https://clinicaltrials.gov"),
)

def build_default_global_registry(adapter_factories: dict | None=None,
                                  credential_env_vars: dict | None=None) -> SourceRegistry:
    """Build the full source inventory; missing connectors remain NOT_CONFIGURED."""
    adapter_factories=adapter_factories or {}
    credential_env_vars=credential_env_vars or {}
    unknown=set(adapter_factories)-{item[0] for item in _SOURCE_CATALOG}
    if unknown:
        raise ValueError(f"Unknown global source IDs: {sorted(unknown)}")
    definitions=[]
    for source_id,name,market,url in _SOURCE_CATALOG:
        factory=adapter_factories.get(source_id)
        definitions.append(SourceDefinition(
            source_id=source_id,
            source_name=name,
            market=market,
            enabled=factory is not None,
            cadence=timedelta(hours=24),
            adapter_factory=factory,
            credential_env_var=credential_env_vars.get(source_id),
            expected_universe=None,
            official_source_url=url,
        ))
    return SourceRegistry(tuple(definitions))


def build_runtime_global_registry(edinet_api_key: str | None=None,
                                 dart_api_key: str | None=None,
                                 edinet_filing_date=None,
                                 sec_user_agent: str | None=None) -> SourceRegistry:
    """Build source inventory with only credential-configured regulator adapters enabled."""
    from .regulator_adapters import configured_regulator_factories
    factories=configured_regulator_factories(edinet_api_key,dart_api_key,edinet_filing_date,sec_user_agent)
    return build_default_global_registry(factories)
