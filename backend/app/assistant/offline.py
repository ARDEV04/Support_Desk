"""Command mode used when no model API key is configured.

A deterministic parser that speaks the same interface as a model: it turns a message into one tool
call and then words the result. It understands a fixed set of phrasings and says so otherwise.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .. import domain
from .llm import ModelResponse, ToolCall

K = r"((?:tkt|iss)-\d+)"
HELP = (
    "I can look things up and make changes. Try:\n"
    "• overview\n• breached tickets / urgent tickets / unassigned / my tickets\n"
    "• find invoice export\n• show TKT-1\n• reply to TKT-1: your message\n• note on TKT-1: your note\n"
    "• set TKT-1 priority high\n• move TKT-1 to in_progress\n• assign TKT-1 to Meera\n"
    "• create issue: title\n• link TKT-1 to ISS-1"
)
FLAGS = re.IGNORECASE | re.DOTALL


def parse(text: str) -> tuple[str, dict] | None:
    t = text.strip().rstrip("?").strip()
    low = t.lower()

    def m(pattern: str):
        return re.fullmatch(pattern, t, FLAGS)

    if r := m(rf"(?:please )?reply (?:to |on )?{K}\s*[:\-]\s*(.+)"):
        return "add_comment", {"key": r[1].upper(), "body": r[2].strip(), "internal": False}
    if r := m(rf"(?:add )?(?:an? )?(?:internal )?note (?:on |to )?{K}\s*[:\-]\s*(.+)"):
        return "add_comment", {"key": r[1].upper(), "body": r[2].strip(), "internal": True}
    priorities = "|".join(domain.PRIORITIES)
    if r := m(rf"(?:set |change )?{K}(?:'s)? priority (?:to )?({priorities})") or m(rf"set {K} to ({priorities})"):
        return "set_priority", {"key": r[1].upper(), "priority": r[2].lower()}
    if r := m(rf"assign {K} to (.+)"):
        return "assign_owner", {"key": r[1].upper(), "owner": r[2].strip()}
    if r := m(rf"(resolve|close|reopen) {K}"):
        status = {"resolve": "resolved", "close": "closed", "reopen": "open"}[r[1].lower()]
        return "set_status", {"key": r[2].upper(), "status": status}
    if r := m(rf"(?:move|set|mark) {K} (?:to |as )?([a-z_ ]+)"):
        return "set_status", {"key": r[1].upper(), "status": r[2].strip().lower().replace(" ", "_")}
    if r := m(r"(?:create|open|new) (ticket|issue)\s*[:\-]\s*(.+)"):
        return "create_item", {"type": r[1].lower(), "title": r[2].strip()[:200]}
    if r := m(rf"link {K} (?:to|with) {K}"):
        return "link_items", {"key": r[1].upper(), "target_key": r[2].upper()}
    if r := m(rf"(?:show|open|get|summari[sz]e|what(?:'s| is) (?:the )?status of)?\s*{K}"):
        return "get_item", {"key": r[1].upper()}
    if re.fullmatch(r"(?:show |give me )?(?:an? )?(overview|stats|summary|dashboard)|how are we doing", low):
        return "desk_stats", {}

    filters: dict[str, Any] = {}
    if "breach" in low:
        filters["sla"] = "breached"
    elif "at risk" in low or "at-risk" in low:
        filters["sla"] = "at_risk"
    if "urgent" in low:
        filters["priority"] = "urgent"
    elif "high priority" in low:
        filters["priority"] = "high"
    if "unassigned" in low:
        filters["owner"] = "none"
    elif re.search(r"\bmy (open )?(tickets|issues|work)\b", low):
        filters["owner"] = "me"
    if re.search(r"\bissues?\b", low):
        filters["type"] = "issue"
    elif re.search(r"\btickets?\b", low):
        filters["type"] = "ticket"
    if r := m(r"(?:find|search(?: for)?|look for)\s+(.+)"):
        return "search_items", {"query": r[1], "include_closed": True}
    if filters and (set(filters) - {"type"} or re.fullmatch(r"(?:show |list )?(?:all )?(?:the )?(?:open )?(tickets|issues)", low)):
        return "search_items", filters
    if r := m(r"(?:any(?:thing)?|tickets?|issues?)\s+(?:about|on|for|with)\s+(.+)"):
        return "search_items", {"query": r[1], "include_closed": True}
    return None


def _line(item: dict) -> str:
    bits = [item["status"].replace("_", " "), item["priority"]]
    if item.get("owner"):
        bits.append(item["owner"])
    if item.get("sla") in ("breached", "at_risk"):
        bits.append("SLA " + item["sla"].replace("_", " "))
    return f"• {item['key']} {item['title']} ({', '.join(bits)})"


def render(name: str, result: dict) -> str:
    if "error" in result:
        return result["error"]
    if result.get("status") == "awaiting_approval":
        return "Ready. Check the details below and press Approve to do it."
    if name == "desk_stats":
        return "\n".join(f"{k.replace('_', ' ').capitalize().replace('Sla', 'SLA')}: {v}" for k, v in result.items())
    if name == "search_items":
        if not result["items"]:
            return "Nothing matches."
        more = result["total"] - len(result["items"])
        return "\n".join([f"{result['total']} found:", *map(_line, result["items"])] + ([f"…and {more} more"] if more else []))
    out = [_line(result)[2:]]
    if result["description"]:
        out.append(result["description"])
    if result["links"]:
        out.append("Links: " + ", ".join(result["links"]))
    for c in result["comments"][-4:]:
        out.append(f"{c['author'] or 'Someone'}{' (internal)' if c['internal'] else ''}: {c['body']}")
    return "\n".join(out)


class OfflineModel:
    name = "command mode"

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelResponse:
        last = messages[-1]
        if last["role"] == "tool":
            return ModelResponse(render(last["name"], json.loads(last["content"])))
        parsed = parse(last["content"])
        if parsed is None:
            return ModelResponse(HELP)
        return ModelResponse(None, [ToolCall("offline_1", parsed[0], parsed[1])])
