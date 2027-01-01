"""Signed owner reconciliation and bounded outbox recovery; no provider resend."""

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID, uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.security import signed_headers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=UUID, required=True)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.api.rstrip("/")
    if base != "http://127.0.0.1:8000" and not base.startswith("https://"):
        parser.error("Use HTTPS or the default local API")
    settings = Settings(_env_file=ROOT / "backend/.env")
    path = "/internal/reconcile"
    body = json.dumps(
        {
            "job_id": str(args.job),
            "actor": "owner",
            "reason": "manual-recovery",
            "correlation_id": str(uuid4()),
        },
        separators=(",", ":"),
    ).encode()
    try:
        response = httpx.post(
            base + path,
            content=body,
            headers=signed_headers(
                settings.internal_signing_key, path, str(uuid4()), body
            ),
            timeout=15,
            follow_redirects=False,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        parser.exit(
            1, "Recovery not confirmed; check API availability and configuration.\n"
        )
    print(json.dumps(response.json()))


if __name__ == "__main__":
    main()
