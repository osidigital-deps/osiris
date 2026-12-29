#!/usr/bin/env python3
"""Build a Microsoft Teams app package (.zip) for Max, or for David with --template david-manifest.template.json."""

from __future__ import annotations

import argparse
import json
import uuid
import zipfile
from pathlib import Path

TEAMS_DIR = Path(__file__).resolve().parent


def build_max_package(
    domain: str,
    bot_id: str,
    app_id: str,
    version: str,
    out_path: Path,
    color_png: Path | None = None,
    outline_png: Path | None = None,
    template_name: str = "max-manifest.template.json",
) -> Path:
    domain_clean = domain.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
    template = (TEAMS_DIR / template_name).read_text(encoding="utf-8")
    rendered = (
        template.replace("${OSIRIS_DOMAIN}", domain_clean)
        .replace("${TEAMS_BOT_APP_ID}", bot_id.strip())
        .replace("${TEAMS_APP_ID}", app_id.strip())
        .replace("${TEAMS_APP_VERSION}", version.strip())
    )
    json.loads(rendered)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", rendered)
        zf.write(color_png or (TEAMS_DIR / "color.png"), "color.png")
        zf.write(outline_png or (TEAMS_DIR / "outline.png"), "outline.png")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Max Microsoft Teams app .zip package")
    parser.add_argument("--domain", required=True, help="Osiris hostname (no scheme)")
    parser.add_argument("--bot-id", required=True, help="Max Microsoft Bot ID UUID")
    parser.add_argument("--app-id", default=str(uuid.uuid4()), help="Teams App ID UUID")
    parser.add_argument("--version", default="1.0.0", help="App manifest version")
    parser.add_argument("--template", default="max-manifest.template.json", help="Manifest template in this folder")
    parser.add_argument("--color-png", default="", help="Optional custom 192x192 color.png path")
    parser.add_argument("--outline-png", default="", help="Optional custom 32x32 outline.png path")
    parser.add_argument(
        "--out",
        default=str(TEAMS_DIR / "max-teams-app.zip"),
        help="Output zip path",
    )
    args = parser.parse_args()
    out = build_max_package(
        args.domain,
        args.bot_id,
        args.app_id,
        args.version,
        Path(args.out),
        Path(args.color_png) if args.color_png else None,
        Path(args.outline_png) if args.outline_png else None,
        args.template,
    )
    print(f"Built Teams package: {out} (app ID {args.app_id})")


if __name__ == "__main__":
    main()
