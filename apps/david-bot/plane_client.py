"""Small Plane REST client that acts as one person and copes with the per-person rate limit."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx

from mcp_agent import resolve_plane_api_credential

logger = logging.getLogger("david_bot.plane")

DEFAULT_BASE_URL = "https://d3go7t1io89c7p.cloudfront.net"
MAX_RATE_LIMIT_WAIT = 60
# A Plane deploy restarts its API, which answers 502 for up to a minute or so.
RESTART_WAITS = (2, 5, 10, 15, 20, 30)


class PlaneError(Exception):
    """A Plane request failed. The message is safe to show in chat."""


class NoRoadmapAccess(PlaneError):
    """This person has no Plane account, or isn't a member of the roadmap project."""


class NoAnswer(PlaneError):
    """The connection broke, so a write may or may not have been saved."""


class PlaneClient:
    def __init__(self, plane_email: str):
        self.email = plane_email
        self.base_url = (os.environ.get("PLANE_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
        self.slug = (os.environ.get("PLANE_WORKSPACE_SLUG") or "de-presales").strip()

    def request(self, method: str, path: str, *, params: dict | None = None, body: dict | None = None) -> Any:
        url = f"{self.base_url}/api/v1/workspaces/{self.slug}{path}"
        # Only reads are repeated after a failure: a write may have gone through before the connection broke.
        attempts = 3 if method == "GET" else 1
        failures = 0
        waits = 0
        restart_waits = list(RESTART_WAITS) if method == "GET" else []
        while True:
            # Signed tokens last five minutes, so make one per request.
            headers = {"X-Api-Key": resolve_plane_api_credential(self.email), "Accept": "application/json"}
            try:
                resp = httpx.request(method, url, headers=headers, params=params, json=body, timeout=25.0)
            except httpx.HTTPError as exc:
                failures += 1
                if failures >= attempts:
                    raise NoAnswer("Plane didn't answer") from exc
                time.sleep(failures)
                continue
            if resp.status_code == 429 and waits < 2:
                waits += 1
                retry_after = resp.headers.get("Retry-After") or ""
                time.sleep(min(int(retry_after) if retry_after.isdigit() else 15, MAX_RATE_LIMIT_WAIT))
                continue
            if resp.status_code in (502, 503, 504):
                if restart_waits:
                    time.sleep(restart_waits.pop(0))
                    continue
                raise NoAnswer("Plane isn't answering right now; it may be restarting. Try again in a few minutes.")
            break
        if resp.status_code in (401, 403):
            raise NoRoadmapAccess("You don't have access to the DE roadmap in Plane yet. Ask David's owner to add you.")
        if resp.status_code == 429:
            raise PlaneError("Plane is limiting requests right now. Try again in a minute.")
        if resp.status_code >= 400:
            logger.warning("Plane %s %s failed (%s): %s", method, path, resp.status_code, resp.text[:500])
            raise PlaneError(f"Plane refused that ({resp.status_code}).")
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError as exc:
            # CloudFront swaps Plane's 403 and 404 answers for the web app's page, with status 200.
            logger.warning("Plane %s %s returned a page instead of data", method, path)
            raise NoRoadmapAccess("Plane refused that. You may not have access to it, or it no longer exists.") from exc

    def get_all(self, path: str, params: dict | None = None) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        query = {"per_page": 100, **(params or {})}
        while True:
            data = self.request("GET", path, params=query)
            if isinstance(data, list):
                return results + data
            results.extend(data.get("results") or [])
            if not data.get("next_page_results") or not data.get("next_cursor"):
                return results
            query["cursor"] = data["next_cursor"]
