"""Optional Dagster Definitions — loads when dagster is installed."""

from __future__ import annotations

try:
    import dagster as dg

    from complydrive.config import DEFAULT_SCHOOL_ID
    from complydrive.dagster_defs.assets import complydrive_full_pipeline_asset
    from complydrive.db.session import get_session_factory
    from complydrive.pipeline.checks import (
        check_both_renewal_outcomes,
        check_expiry_dates,
        check_unique_plates,
    )

    @dg.asset(name="complydrive_pipeline", group_name="complydrive")
    def complydrive_pipeline(context: dg.AssetExecutionContext) -> dict:
        result = complydrive_full_pipeline_asset()
        context.log.info("pipeline result: %s", result)
        return result

    def _asset_check(check):
        @dg.asset_check(asset=complydrive_pipeline, name=check.__name__)
        def _run():
            session = get_session_factory()()
            try:
                result = check(session, DEFAULT_SCHOOL_ID)
                return dg.AssetCheckResult(passed=bool(result["passed"]), description=check.__name__)
            finally:
                session.close()

        return _run

    asset_checks = [
        _asset_check(check_unique_plates),
        _asset_check(check_expiry_dates),
        _asset_check(check_both_renewal_outcomes),
    ]
    defs = dg.Definitions(assets=[complydrive_pipeline], asset_checks=asset_checks)
except ImportError:  # pragma: no cover
    defs = None
