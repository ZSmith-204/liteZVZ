"""
Discord webhook formatting and stateless HTTP POST helpers.

Uses httpx (stateless HTTP POSTs; no persistent bot WebSocket).
DISCORD_WEBHOOK_URL is read from the environment and never exposed in
templates or client-side JavaScript.
"""
import os
import json
from typing import Any, Dict, Tuple

import httpx

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")


def build_event_signup_payload(event: Dict[str, Any]) -> Dict[str, Any]:
    """Build a Discord-shaped payload for an Event Signup webhook message."""
    lines = [f"**{event.get('title') or 'New CTA'}**"]
    if event.get("mass_time"):
        lines.append(f"Mass-up (UTC): {event['mass_time']}")
    if event.get("event_link"):
        lines.append(f"Sign up: {event['event_link']}")
    return {"content": "\n".join(lines)}


async def post_webhook(payload: Dict[str, Any], content_type: str = "application/json") -> Tuple[int, str]:
    """
    POST a JSON payload to the configured Discord webhook.
    Returns (status_code, response_text).
    Raises RuntimeError if DISCORD_WEBHOOK_URL is not set.
    """
    if not DISCORD_WEBHOOK_URL:
        raise RuntimeError("DISCORD_WEBHOOK_URL is not configured")
    url = DISCORD_WEBHOOK_URL if DISCORD_WEBHOOK_URL.startswith("http") else f"https://discord.com/api/webhooks/{DISCORD_WEBHOOK_URL}"
    headers = {"Content-Type": content_type}
    body = json.dumps(payload).encode("utf-8")
    async with httpx.AsyncClient() as client:
        resp = await client.post(url, data=body, headers=headers)
        # httpx: `text` is a property (str), not a method — calling it raises
        # TypeError: 'str' object is not callable.
        return resp.status_code, resp.text


async def post_event_signup(event: Dict[str, Any]) -> Tuple[int, str]:
    """POST the Event Signup webhook payload for a new event."""
    payload = build_event_signup_payload(event)
    return await post_webhook(payload)
