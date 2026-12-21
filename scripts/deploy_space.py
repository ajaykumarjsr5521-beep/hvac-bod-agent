"""Publish the web page to a Hugging Face Space (free CPU hardware).

    pip install huggingface_hub
    hf auth login                                         # once, with a write token
    python scripts/deploy_space.py USER/hvac-bod-agent             # code only
    python scripts/deploy_space.py USER/hvac-bod-agent --secrets   # also send the keys in .env

--secrets stores GEMINI_API_KEY, TAVILY_API_KEY and ACCESS_CODE as private Space secrets. If .env has no
ACCESS_CODE, one is created, added to .env and printed once. Without the keys the Space runs in demo mode only.
"""
import argparse
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]
FILES = ["app.py", "config.py", "handler.py", "requirements.txt"]
FOLDERS = ["bidding_agent", "pdf_agent", "services", "user_data"]
SECRETS = ["GEMINI_API_KEY", "TAVILY_API_KEY", "OPENAI_API_KEY", "ACCESS_CODE"]
VARIABLES = ["LLM_PROVIDER", "GEMINI_MODEL", "GEMINI_RPM", "LIVE_DAILY_LIMIT"]


def read_env(path: Path) -> dict[str, str]:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and value.strip() and not key.startswith("#"):
                values[key.strip()] = value.strip().strip("\"'")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish the BOD web page to a Hugging Face Space.")
    parser.add_argument("space", help="USER/SPACE_NAME")
    parser.add_argument("--secrets", action="store_true", help="also store the API keys from .env as Space secrets")
    args = parser.parse_args()
    api = HfApi()

    if args.secrets:
        env_path = ROOT / ".env"
        env = read_env(env_path)
        if not env.get("ACCESS_CODE"):
            env["ACCESS_CODE"] = secrets.token_urlsafe(9)
            with env_path.open("a", encoding="utf-8") as f:
                f.write(f"\nACCESS_CODE={env['ACCESS_CODE']}\n")
            print(f"New access code for live mode (also saved in .env): {env['ACCESS_CODE']}")

    api.create_repo(args.space, repo_type="space", space_sdk="gradio", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for name in FILES:
            shutil.copy(ROOT / name, stage / name)
        for name in FOLDERS:
            shutil.copytree(ROOT / name, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copy(ROOT / "deploy" / "space_README.md", stage / "README.md")
        api.upload_folder(repo_id=args.space, repo_type="space", folder_path=stage, delete_patterns="*",
                          commit_message="Update from GitHub repository")

    if args.secrets:
        for key in SECRETS:
            if env.get(key):
                api.add_space_secret(args.space, key, env[key])
        for key in VARIABLES:
            if env.get(key):
                api.add_space_variable(args.space, key, env[key])
        print("Secrets stored:", ", ".join(k for k in SECRETS if env.get(k)) or "none")
    print(f"Published: https://huggingface.co/spaces/{args.space}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
