"""Reads won deals and open pipeline from PRISM, which copies them from OneCRM. David never changes anything there.

Off until PRISM_API_KEY is set. Give him his own key, limited to read:presales.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

from plane_client import PlaneError

logger = logging.getLogger("david_bot.prism")

PRACTICE = "DE"
ATTEMPTS = 2
MAX_COMPANIES = 40
UNAVAILABLE = "PRISM isn't answering right now, so I can't read OneCRM figures. Try again in a few minutes."


def is_connected() -> bool:
    return all((os.environ.get(name) or "").strip() for name in ("PRISM_API_KEY", "PRISM_MCP_URL"))


def _call(tool: str, arguments: dict[str, Any]) -> Any:
    headers = {"Authorization": f"Bearer {os.environ['PRISM_API_KEY'].strip()}", "Accept": "application/json"}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    url = os.environ["PRISM_MCP_URL"].strip()
    for attempt in range(1, ATTEMPTS + 1):
        try:
            resp = httpx.post(url, headers=headers, json=body, timeout=45.0)
            if resp.status_code in (401, 403):
                raise PlaneError("PRISM refused David's key. His owner needs to check it.")
            resp.raise_for_status()
            answer = resp.json()
            result = answer.get("result") or {}
            text = "\n".join(str(part.get("text") or "") for part in result.get("content") or [])
            if answer.get("error") or result.get("isError"):
                logger.warning("PRISM %s failed: %s", tool, (text or str(answer.get("error")))[:500])
                raise PlaneError("PRISM couldn't answer that.")
            return json.loads(text)
        except (httpx.HTTPError, ValueError) as exc:
            if attempt == ATTEMPTS:
                logger.warning("PRISM %s failed: %s", tool, exc)
                raise PlaneError(UNAVAILABLE) from exc
            time.sleep(1)


def sales(year: int | None = None, compare: bool = False) -> Any:
    """DE's won deals and open pipeline, in all and by region, sales motion and channel."""
    return _call("get_practice_pipeline", {"practice": PRACTICE, "compare": compare, **({"year": year} if year else {})})


def company_deals(company: str) -> Any:
    """What OSI has sold to, and has open with, companies whose name has these words, in every practice."""
    return _call("summarize_deals", {"group_by": "account", "account": company, "limit": MAX_COMPANIES})
