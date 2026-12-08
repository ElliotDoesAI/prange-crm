import hmac
import re
from datetime import datetime, timezone
from fastapi import APIRouter, Header, HTTPException, status
from fastapi.responses import JSONResponse
from src.core.config import settings
from src.services.platform import health as health_app

router = APIRouter()


@router.get("/health")
async def health_check():
    checks: dict[str, dict[str, str | bool]] = {"api": {"status": "ok"}}
    overall_ok = True
    actual_build_sha = settings.build_commit_sha.strip().lower()
    expected_build_sha = settings.expected_build_commit_sha.strip().lower()
    if settings.app_env == "production":
        release_ok = bool(re.fullmatch("[0-9a-f]{40}", actual_build_sha)) and bool(
            re.fullmatch("[0-9a-f]{40}", expected_build_sha)
        )
        release_ok = release_ok and hmac.compare_digest(actual_build_sha, expected_build_sha)
    else:
        release_ok = expected_build_sha in {"", "unknown"} or hmac.compare_digest(
            actual_build_sha, expected_build_sha
        )
    checks["release"] = {
        "status": "ok" if release_ok else "error",
        "build_commit_sha": actual_build_sha,
        "expected_build_commit_sha": expected_build_sha,
    }
    overall_ok = overall_ok and release_ok
    probes = await health_app().readiness_checks()
    checks.update(probes)
    overall_ok = overall_ok and all((item.get("status") == "ok" for item in probes.values()))
    payload = {"status": "ok" if overall_ok else "degraded"}
    return JSONResponse(
        status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )
