# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Whisper audio transcription and Claude AI meeting summarization + action-item-to-ticket extraction.

Whisper transcription supports:
  1. Custom OpenAI-compatible Whisper server (WHISPER_API_URL + optional WHISPER_API_KEY)
  2. OpenAI Whisper API (OPENAI_API_KEY or LLM_API_KEY starting with 'sk-')
  (Client also runs free on-device Whisper Base in a Web Worker when server Whisper is not configured.)

Summarization & action-item extraction supports:
  1. Anthropic Claude API (ANTHROPIC_API_KEY)
  2. Amazon Bedrock Converse API (Claude Sonnet 4.5 / Amazon Nova via EC2 IAM role, zero API keys needed)
  3. OpenAI Chat Completions fallback (OPENAI_API_KEY)
  4. Smart deterministic fallback when no LLM provider is reachable, so the workflow never blocks.
"""

# Python imports
import io
import json
import logging
import os
import re
import uuid
from datetime import date, timedelta
from html import escape

logger = logging.getLogger("plane.api")

DEFAULT_ANTHROPIC_MODEL = os.environ.get("MEETING_SUMMARY_MODEL", "claude-opus-5-5")
DEFAULT_WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "whisper-1")
DEFAULT_BEDROCK_MODELS = (
    "global.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "apac.anthropic.claude-sonnet-4-20250514-v1:0",
    "apac.amazon.nova-pro-v1:0",
)
VALID_PRIORITIES = {"urgent", "high", "medium", "low", "none"}


def get_whisper_config():
    """Return (api_key, base_url, model) if server Whisper transcription is configured, else (None, None, None)."""
    whisper_url = (os.environ.get("WHISPER_API_URL") or "").strip() or None
    whisper_key = (os.environ.get("WHISPER_API_KEY") or "").strip()
    openai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    llm_key = (os.environ.get("LLM_API_KEY") or "").strip()
    model = (os.environ.get("WHISPER_MODEL") or DEFAULT_WHISPER_MODEL).strip() or "whisper-1"

    if whisper_url:
        return whisper_key or openai_key or "local-whisper", whisper_url, model
    if openai_key:
        return openai_key, None, model
    if llm_key.startswith("sk-"):
        return llm_key, None, model
    return None, None, None


def whisper_available() -> bool:
    api_key, base_url, _ = get_whisper_config()
    return bool(api_key or base_url)


def _bedrock_enabled() -> bool:
    if (os.environ.get("DISABLE_BEDROCK_AI") or "").strip().lower() in ("1", "true", "yes"):
        return False
    return bool((os.environ.get("AWS_REGION") or os.environ.get("BEDROCK_REGION") or "").strip())


def ai_summary_available() -> bool:
    return bool(
        (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        or (os.environ.get("OPENAI_API_KEY") or "").strip()
        or _bedrock_enabled()
    )


def transcribe_audio_bytes(audio_bytes: bytes, filename: str = "meeting.webm", offset_seconds: float = 0.0):
    """Transcribe an audio chunk or recording via Whisper API.

    Returns dict {text, segments, provider} or None if server Whisper is not configured.
    Raises RuntimeError on transport/API error.
    """
    api_key, base_url, model = get_whisper_config()
    if not api_key and not base_url:
        return None

    import openai

    client_kwargs = {"api_key": api_key or "local", "timeout": 120.0}
    if base_url:
        client_kwargs["base_url"] = base_url
    client = openai.OpenAI(**client_kwargs)

    buf = io.BytesIO(audio_bytes)
    buf.name = filename or "meeting.webm"

    try:
        response = client.audio.transcriptions.create(
            model=model,
            file=buf,
            response_format="verbose_json",
        )
    except Exception as exc:
        logger.warning("whisper transcription failed: %s", exc)
        raise RuntimeError(f"Whisper transcription failed: {exc}") from exc

    text = (getattr(response, "text", None) or "").strip()
    raw_segments = getattr(response, "segments", None) or []
    segments = []
    for seg in raw_segments:
        seg_text = (seg.get("text") if isinstance(seg, dict) else getattr(seg, "text", "")) or ""
        seg_text = seg_text.strip()
        if not seg_text:
            continue
        start = float((seg.get("start") if isinstance(seg, dict) else getattr(seg, "start", 0)) or 0) + offset_seconds
        end = float((seg.get("end") if isinstance(seg, dict) else getattr(seg, "end", start)) or start) + offset_seconds
        segments.append({"start": round(start, 2), "end": round(end, 2), "text": seg_text})

    if not segments and text:
        segments.append({"start": round(offset_seconds, 2), "end": round(offset_seconds, 2), "text": text})

    return {
        "text": text,
        "segments": segments,
        "provider": "whisper",
    }


def _match_member(assignee_name: str, members: list[dict]):
    """Fuzzy-match an extracted assignee name to a workspace/project member."""
    if not assignee_name or not members:
        return None, ""
    needle = assignee_name.strip().lower()
    if not needle or needle in {"unassigned", "none", "tbd", "team", "everyone"}:
        return None, ""
    for m in members:
        candidates = [
            (m.get("display_name") or "").strip().lower(),
            (m.get("full_name") or "").strip().lower(),
            (m.get("first_name") or "").strip().lower(),
            (m.get("email") or "").split("@")[0].strip().lower(),
        ]
        if needle in candidates:
            return m["id"], m.get("display_name") or m.get("full_name") or m.get("email") or assignee_name
    for m in members:
        hay = " ".join(
            [
                (m.get("display_name") or ""),
                (m.get("full_name") or ""),
                (m.get("email") or ""),
            ]
        ).lower()
        if needle in hay or any(part and part in hay for part in needle.split() if len(part) >= 3):
            return m["id"], m.get("display_name") or m.get("full_name") or m.get("email") or assignee_name
    return None, assignee_name.strip()


def _format_ticket_html(item: dict, meeting_title: str) -> str:
    """Build a crisp, detailed HTML description suitable for Plane's rich-text issue editor."""
    if item.get("description_html") and "<p>" in str(item.get("description_html")):
        return str(item["description_html"])

    context = str(item.get("context") or item.get("description") or "").strip()
    criteria = item.get("acceptance_criteria") or []
    quote = str(item.get("quote") or "").strip()

    parts = []
    if context:
        parts.append(f"<h3>Context</h3><p>{escape(context)}</p>")
    if isinstance(criteria, list) and criteria:
        li = "".join(f"<li><p>{escape(str(c).strip())}</p></li>" for c in criteria if str(c).strip())
        if li:
            parts.append(f"<h3>Acceptance Criteria / Next Steps</h3><ul>{li}</ul>")
    if quote:
        parts.append(f'<h3>Meeting Excerpt ({escape(meeting_title)})</h3><blockquote><p>"{escape(quote)}"</p></blockquote>')
    if not parts:
        parts.append(f"<p>Action item captured from meeting: {escape(meeting_title)}.</p>")
    return "".join(parts)


def _normalize_analysis(raw: dict, meeting_title: str, members: list[dict], default_project_id: str | None) -> dict:
    summary = str(raw.get("summary") or "").strip()
    key_decisions = [str(d).strip() for d in (raw.get("key_decisions") or []) if str(d).strip()][:12]

    topics = []
    for t in raw.get("topics") or []:
        if not isinstance(t, dict):
            continue
        t_title = str(t.get("title") or "").strip()
        pts = [str(p).strip() for p in (t.get("points") or []) if str(p).strip()][:8]
        if t_title or pts:
            topics.append({"title": t_title or "Discussion", "points": pts})

    action_items = []
    for raw_item in raw.get("action_items") or []:
        if not isinstance(raw_item, dict):
            continue
        title = str(raw_item.get("title") or "").strip()[:255]
        if not title:
            continue
        priority = str(raw_item.get("priority") or "medium").lower()
        if priority not in VALID_PRIORITIES:
            priority = "medium"
        assignee_id, assignee_label = _match_member(str(raw_item.get("assignee_name") or ""), members)
        raw_due = str(raw_item.get("target_date") or "").strip()
        target_date = raw_due if re.match(r"^\d{4}-\d{2}-\d{2}$", raw_due) else None

        action_items.append(
            {
                "id": f"ai-{uuid.uuid4().hex[:8]}",
                "title": title,
                "description_html": _format_ticket_html(raw_item, meeting_title),
                "priority": priority,
                "assignee_id": assignee_id,
                "assignee_name": assignee_label,
                "target_date": target_date,
                "quote": str(raw_item.get("quote") or "").strip()[:300],
                "selected": True,
                "project_id": default_project_id,
                "issue_id": None,
                "issue_identifier": None,
            }
        )

    return {
        "summary": summary,
        "key_decisions": key_decisions,
        "topics": topics,
        "action_items": action_items,
    }


def _infer_relative_due_date(sentence: str) -> str:
    lower = sentence.lower()
    today = date.today()
    if "today" in lower or "eod" in lower:
        return today.isoformat()
    if "tomorrow" in lower:
        return (today + timedelta(days=1)).isoformat()
    if "next week" in lower:
        return (today + timedelta(days=7)).isoformat()
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for idx, day_name in enumerate(weekdays):
        if re.search(rf"\b(by|on|before|this)\s+{day_name}\b", lower):
            delta = (idx - today.weekday()) % 7 or 7
            return (today + timedelta(days=delta)).isoformat()
    return ""


def _clean_task_title(sentence: str) -> str:
    cleaned = re.sub(
        r"^(?:um+|uh+|so|okay|ok|alright|basically|actually|well|hey|and|also|then)[,\s]+",
        "",
        sentence.strip(),
        flags=re.I,
    )
    cleaned = re.sub(
        r"^(?:action item|todo|to-do|follow up|follow-up|next step)[:\-\s]+",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = cleaned.strip().rstrip(".,;:")
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned[:96]


def _heuristic_fallback(title: str, transcript: str, members: list[dict], default_project_id: str | None) -> dict:
    """Smart deterministic fallback when no LLM provider is reachable."""
    cleaned = (transcript or "").strip()
    if not cleaned:
        return {
            "summary": f"Meeting '{title}' recorded with no transcript text yet.",
            "key_decisions": [],
            "topics": [],
            "action_items": [],
        }

    raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", cleaned) if len(s.strip()) > 10]
    sentences = []
    for s in raw_sentences:
        if len(s) > 220:
            parts = [p.strip() for p in re.split(r",\s+(?=(?:and|also|then|so we|we need|please)\b)", s, flags=re.I) if len(p.strip()) > 15]
            sentences.extend(parts or [s])
        else:
            sentences.append(s)

    summary = " ".join(sentences[:3])[:500] or cleaned[:400]

    action_patterns = re.compile(
        r"\b(will|need to|needs to|should|have to|must|let's|lets|can you|please|make sure|action item|todo|to-do|"
        r"follow up|create|ticket|issue|bug|fix|build|implement|update|deploy|send|schedule|review|prepare|add|"
        r"set up|setup|configure|test|check|investigate|ship|deliver|design|plan|integrate|connect|share)\b",
        re.I,
    )
    decision_patterns = re.compile(r"\b(decided|agreed|approved|confirmed|going with|ship|launch|resolved|finalized)\b", re.I)

    decisions = [s[:220] for s in sentences if decision_patterns.search(s)][:5]
    raw_items = []
    for sent in sentences:
        if action_patterns.search(sent):
            assignee_guess = ""
            for m in members:
                first = (m.get("first_name") or (m.get("display_name") or "").split(" ")[0]).strip()
                if len(first) >= 3 and re.search(rf"\b{re.escape(first)}\b", sent, re.I):
                    assignee_guess = m.get("display_name") or first
                    break

            short_title = _clean_task_title(sent)
            raw_items.append(
                {
                    "title": short_title,
                    "context": sent,
                    "acceptance_criteria": [f"Complete task discussed in {title}: {short_title}"],
                    "priority": "high" if re.search(r"\b(urgent|asap|blocker|critical|today|immediately)\b", sent, re.I) else "medium",
                    "assignee_name": assignee_guess,
                    "target_date": _infer_relative_due_date(sent),
                    "quote": sent[:240],
                }
            )
            if len(raw_items) >= 8:
                break

    return _normalize_analysis(
        {
            "summary": summary,
            "key_decisions": decisions,
            "topics": [{"title": "Meeting Notes", "points": sentences[:6]}],
            "action_items": raw_items,
        },
        title,
        members,
        default_project_id,
    )


MEETING_SYSTEM_PROMPT = """You are an expert technical product manager and engineering scribe inside Plane (project management).
Given a meeting transcript, produce:
1. A crisp executive summary (2 to 4 sentences covering goal, outcomes, and next steps).
2. Concrete key decisions made during the meeting.
3. Structured discussion topics with bullet points.
4. High-quality, actionable engineering/product tickets (action_items) extracted from commitments, tasks, bugs, follow-ups, or deliverables mentioned in the meeting.

For every action item:
- Write a clear, imperative ticket title (under 100 chars).
- Write rich, detailed context explaining WHY this task matters and WHAT was discussed.
- Provide 2 to 4 concrete acceptance_criteria / next steps grounded in the transcript.
- Pick a realistic priority: urgent, high, medium, low, or none.
- If a specific person from the team list was assigned or volunteered, put their exact name in assignee_name (otherwise empty string).
- If a concrete due date was mentioned, resolve it to YYYY-MM-DD using the provided today date (otherwise empty string).
- Include a short verbatim quote from the transcript supporting the action item.
Never invent tasks or details that were not discussed in the transcript. Never use em dashes."""


ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "key_decisions": {"type": "array", "items": {"type": "string"}},
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "points": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "points"],
                "additionalProperties": False,
            },
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "context": {"type": "string"},
                    "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
                    "priority": {"type": "string", "enum": ["urgent", "high", "medium", "low", "none"]},
                    "assignee_name": {"type": "string"},
                    "target_date": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": [
                    "title",
                    "context",
                    "acceptance_criteria",
                    "priority",
                    "assignee_name",
                    "target_date",
                    "quote",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "key_decisions", "topics", "action_items"],
    "additionalProperties": False,
}


def _analyze_via_bedrock(user_payload: str) -> tuple[dict, str] | None:
    """Call Claude Sonnet 4.5 / Amazon Nova on AWS Bedrock via Converse forced tool-use for guaranteed JSON."""
    if not _bedrock_enabled():
        return None
    region = (os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "ap-south-1").strip()
    custom_model = (os.environ.get("BEDROCK_MEETING_MODEL") or "").strip()
    models = ([custom_model] if custom_model else []) + [m for m in DEFAULT_BEDROCK_MODELS if m != custom_model]

    try:
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(read_timeout=90, connect_timeout=10, retries={"max_attempts": 2}),
        )
    except Exception as exc:
        logger.warning("bedrock client init failed: %s", exc)
        return None

    tool_config = {
        "tools": [
            {
                "toolSpec": {
                    "name": "record_meeting_analysis",
                    "description": "Record the structured meeting summary, key decisions, topics, and Plane ticket action items.",
                    "inputSchema": {"json": ANALYSIS_SCHEMA},
                }
            }
        ],
        "toolChoice": {"tool": {"name": "record_meeting_analysis"}},
    }

    for model_id in models:
        try:
            response = client.converse(
                modelId=model_id,
                system=[{"text": MEETING_SYSTEM_PROMPT}],
                messages=[{"role": "user", "content": [{"text": user_payload}]}],
                toolConfig=tool_config,
                inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
            )
            content_blocks = response.get("output", {}).get("message", {}).get("content", [])
            for block in content_blocks:
                if "toolUse" in block and isinstance(block["toolUse"].get("input"), dict):
                    short_label = model_id.split(".")[-1].split("-202")[0]
                    return block["toolUse"]["input"], f"bedrock:{short_label}"
            # Fallback if a model returned raw JSON text
            for block in content_blocks:
                raw_text = (block.get("text") or "").strip()
                if raw_text.startswith("{"):
                    short_label = model_id.split(".")[-1].split("-202")[0]
                    return json.loads(raw_text), f"bedrock:{short_label}"
        except Exception as exc:
            logger.warning("meeting summary via Bedrock (%s) failed: %s", model_id, exc)
            continue
    return None


def analyze_meeting_transcript(
    title: str,
    transcript: str,
    members: list[dict],
    default_project_id: str | None = None,
) -> tuple[dict, str]:
    """Analyze transcript with Claude (Anthropic API -> AWS Bedrock -> OpenAI -> smart fallback)."""
    cleaned = (transcript or "").strip()
    if not cleaned:
        return _heuristic_fallback(title, cleaned, members, default_project_id), ""

    member_names = [m.get("display_name") or m.get("full_name") or m.get("email") for m in members]
    user_payload = json.dumps(
        {
            "meeting_title": title,
            "today": date.today().isoformat(),
            "team_members": [n for n in member_names if n][:50],
            "transcript": cleaned[:80000],
        },
        ensure_ascii=False,
    )

    # 1. Direct Anthropic API (if ANTHROPIC_API_KEY is configured)
    anthropic_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if anthropic_key:
        try:
            import anthropic

            client = anthropic.Anthropic(api_key=anthropic_key, timeout=90.0)
            response = client.beta.messages.create(
                model=DEFAULT_ANTHROPIC_MODEL,
                max_tokens=8000,
                system=MEETING_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_payload}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": ANALYSIS_SCHEMA}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            text = next((block.text for block in response.content if block.type == "text"), "")
            parsed = json.loads(text)
            return _normalize_analysis(parsed, title, members, default_project_id), getattr(
                response, "model", DEFAULT_ANTHROPIC_MODEL
            )
        except Exception as exc:
            logger.warning("meeting summary via Anthropic failed, trying next provider: %s", exc)

    # 2. Amazon Bedrock Claude Sonnet 4.5 / Nova via EC2 IAM role (zero API keys needed on AWS!)
    bedrock_res = _analyze_via_bedrock(user_payload)
    if bedrock_res is not None:
        parsed, model_label = bedrock_res
        return _normalize_analysis(parsed, title, members, default_project_id), model_label

    # 3. OpenAI API fallback (if OPENAI_API_KEY is configured)
    openai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if openai_key:
        try:
            import openai

            client = openai.OpenAI(api_key=openai_key, timeout=90.0)
            resp = client.chat.completions.create(
                model=os.environ.get("MEETING_OPENAI_MODEL", "gpt-4o-mini"),
                messages=[
                    {"role": "system", "content": MEETING_SYSTEM_PROMPT + "\nReturn valid JSON matching the schema."},
                    {"role": "user", "content": user_payload},
                ],
                response_format={"type": "json_object"},
            )
            text = resp.choices[0].message.content or "{}"
            parsed = json.loads(text)
            return _normalize_analysis(parsed, title, members, default_project_id), getattr(
                resp, "model", "gpt-4o-mini"
            )
        except Exception as exc:
            logger.warning("meeting summary via OpenAI failed, falling back: %s", exc)

    return _heuristic_fallback(title, cleaned, members, default_project_id), "heuristic"
