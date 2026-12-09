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
    ("uk-companies-house","UK Companies House company identity","GB","https://api.company-information.service.gov.uk"),
    ("uk-fca-rns","United Kingdom FCA and issuer announcements","GB","https://www.fca.org.uk/markets/primary-markets"),
    ("esef-eu","European Single Electronic Format filings","EU","https://www.esma.europa.eu"),
    ("dk-oam-public-api","Danish FSA OAM public read API","DK","https://api.finanstilsynet.dk/ESAP_PublicAPI/v1"),
    ("edinet-jp","Japan FSA EDINET filings","JP","https://api.edinet-fsa.go.jp"),
    ("dart-kr","South Korea DART corporate disclosures","KR","https://opendart.fss.or.kr"),
    ("hkexnews","Hong Kong Exchange issuer announcements","HK","https://www.hkexnews.hk"),
    ("clinicaltrials-global","ClinicalTrials.gov study registry","GLOBAL","https://clinicaltrials.gov"),
)

def build_default_global_registry(adapter_factories: dict | None=None,
                                  credential_env_vars: dict | None=None) -> SourceRegistry:
    """Build the full source inventory; missing connectors remain NOT_CONFIGURED."""
    if adapter_factories is None:
        adapter_factories={}
    if credential_env_vars is None:
        credential_env_vars={}
    if not isinstance(adapter_factories, dict):
        raise TypeError("adapter_factories must be a mapping")
    if not isinstance(credential_env_vars, dict):
        raise TypeError("credential_env_vars must be a mapping")
    known_ids={item[0] for item in _SOURCE_CATALOG}
    for mapping_name, mapping in (("adapter_factories",adapter_factories),
                                  ("credential_env_vars",credential_env_vars)):
        if any(not isinstance(key,str) or not key.strip() for key in mapping):
            raise ValueError(f"{mapping_name} keys must be non-empty source IDs")
        unknown=set(mapping)-known_ids
        if unknown:
            raise ValueError(f"Unknown global source IDs in {mapping_name}: {sorted(unknown)}")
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
                                 companies_house_api_key: str | None=None,
                                 companies_house_query: str | None=None,
                                 edinet_filing_date=None,
                                 sec_user_agent: str | None=None) -> SourceRegistry:
    """Build source inventory with only credential-configured regulator adapters enabled."""
    from .regulator_adapters import configured_regulator_factories
    factories=configured_regulator_factories(edinet_api_key=edinet_api_key,dart_api_key=dart_api_key,
        companies_house_api_key=companies_house_api_key,companies_house_query=companies_house_query,
        edinet_filing_date=edinet_filing_date,sec_user_agent=sec_user_agent)
    return build_default_global_registry(factories)
