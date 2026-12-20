"""Run one request end to end on this machine.

    python scripts/run_local.py --mock                  # offline, no API keys
    python scripts/run_local.py --mock --inject-error   # offline, shows the critic forcing a retry
    python scripts/run_local.py                         # real model + Tavily, keys read from .env
"""
import argparse
import json
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_env(path: Path) -> None:
    """Read KEY=value lines. Variables already set in the shell win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and value.strip() and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one BOD request locally.")
    parser.add_argument("event", nargs="?", default=str(ROOT / "samples" / "event_form.json"))
    parser.add_argument("--mock", action="store_true", help="offline mock model and local files, no API keys")
    parser.add_argument("--inject-error", action="store_true", help="with --mock: make the first load estimate wrong")
    args = parser.parse_args()

    if args.mock:
        os.environ.update(MOCK_LLM="1", LOCAL_STORAGE="1", MOCK_INJECT_LOAD_ERROR="1" if args.inject_error else "0")
    else:
        load_env(ROOT / ".env")

    from services.lambda_services import process_request  # after the environment is ready

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    result = process_request(json.loads(Path(args.event).read_text(encoding="utf-8")))
    print(json.dumps(json.loads(result["body"]), indent=2))
    return 0 if result["statusCode"] == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
