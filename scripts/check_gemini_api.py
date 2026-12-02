"""Diagnose Gemini models directly without retrieval or gateway adapters."""

import argparse
import json
from collections.abc import Sequence
from time import perf_counter
from typing import Any
from urllib.parse import quote

import httpx

from app.config import get_settings


def main(argv: Sequence[str] | None = None) -> int:
    """Send one synthetic request per selected model and report the results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        action="append",
        required=True,
        help="Model ID to check; repeat to check multiple models",
    )
    parser.add_argument(
        "--structured",
        action="store_true",
        help="Request JSON-schema output instead of plain text",
    )
    args = parser.parse_args(argv)
    models = list(dict.fromkeys(
        model.strip().removeprefix("models/") for model in args.model
    ))
    if any(not model for model in models):
        parser.error("--model must not be blank")

    settings = get_settings()
    secret = settings.gemini_api_key
    if secret is None or not secret.get_secret_value().strip():
        parser.error("GEMINI_API_KEY is required")
    api_key = secret.get_secret_value()

    payload: dict[str, Any] = {
        "contents": [{
            "role": "user",
            "parts": [{"text": "Reply with OK in the requested output format."}],
        }],
    }
    if args.structured:
        payload["generationConfig"] = {
            "candidateCount": 1,
            "responseMimeType": "application/json",
            "responseJsonSchema": {
                "type": "object",
                "properties": {"answer": {"type": "string"}},
                "required": ["answer"],
                "additionalProperties": False,
            },
        }

    failed = False
    try:
        with httpx.Client(
            timeout=settings.llm_timeout_seconds,
            follow_redirects=False,
        ) as client:
            for model in models:
                started = perf_counter()
                report: dict[str, Any] = {
                    "model": model,
                    "structured": args.structured,
                }
                try:
                    response = client.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{quote(model, safe='')}:generateContent",
                        headers={"x-goog-api-key": api_key},
                        json=payload,
                    )
                    report["http_status"] = response.status_code
                    report["response"] = response.text.replace(
                        api_key, "[REDACTED]"
                    )[:2000]
                    failed = failed or not response.is_success
                except httpx.HTTPError as exc:
                    report["error_type"] = type(exc).__name__
                    failed = True
                report["elapsed_seconds"] = round(perf_counter() - started, 2)
                print(json.dumps(report, indent=2), flush=True)
    except (OSError, ValueError) as exc:
        print(json.dumps({"client_setup_error": type(exc).__name__}))
        return 1

    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
