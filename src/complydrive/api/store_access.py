from __future__ import annotations

from functools import lru_cache

from complydrive.config import DEFAULT_SCHOOL_ID
from complydrive.ml.risk import RiskScorer
from complydrive.store.compliance_store import ComplianceStore


@lru_cache
def get_store(school_id: str = DEFAULT_SCHOOL_ID) -> ComplianceStore:
    return ComplianceStore(school_id=school_id, bootstrap=True)


@lru_cache
def get_scorer() -> RiskScorer:
    return RiskScorer()


def clear_store_cache() -> None:
    clearer = getattr(get_store, "cache_clear", None)
    if callable(clearer):
        clearer()


def reset_api_caches() -> None:
    for fn in (get_store, get_scorer):
        clearer = getattr(fn, "cache_clear", None)
        if callable(clearer):
            clearer()
