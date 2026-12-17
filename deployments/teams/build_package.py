#!/usr/bin/env python3
"""Build a Microsoft Teams app package (.zip) from manifest.template.json."""

from __future__ import annotations

import argparse
import json
import uuid
import zipfile
from pathlib import Path

TEAMS_DIR = Path(__file__).resolve().parent


def build_package(domain: str, bot_id: str, app_id: str, version: str, out_path: Path) -> Path:
    domain_clean = domain.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
    template = (TEAMS_DIR / "manifest.template.json").read_text(encoding="utf-8")
    rendered = (
        template.replace("${OSIRIS_DOMAIN}", domain_clean)
        .replace("${TEAMS_BOT_APP_ID}", bot_id.strip())
        .replace("${TEAMS_APP_ID}", app_id.strip())
        .replace("${TEAMS_APP_VERSION}", version.strip())
    )
    # Validate JSON before packaging
    json.loads(rendered)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", rendered)
        zf.write(TEAMS_DIR / "color.png", "color.png")
        zf.write(TEAMS_DIR / "outline.png", "outline.png")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Osiris Microsoft Teams app .zip package")
    parser.add_argument("--domain", required=True, help="Osiris hostname (no scheme), e.g. osiris.example.com")
    parser.add_argument("--bot-id", required=True, help="Microsoft Bot ID UUID")
    parser.add_argument("--app-id", default=str(uuid.uuid4()), help="Teams App ID UUID (generated if omitted)")
    parser.add_argument("--version", default="1.0.0", help="App manifest version (default: 1.0.0)")
    parser.add_argument(
        "--out",
        default=str(TEAMS_DIR / "osiris-teams-app.zip"),
        help="Output zip path (default: deployments/teams/osiris-teams-app.zip)",
    )
    args = parser.parse_args()
    out = build_package(args.domain, args.bot_id, args.app_id, args.version, Path(args.out))
    print(f"Built Teams package: {out}")


if __name__ == "__main__":
    main()
