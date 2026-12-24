"""Chat assistant for staff. Customers can't reach it."""

import json
import logging
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from .. import services
from ..assistant import agent, tools
from ..assistant.llm import ChatModel, ModelError, OpenAICompatibleChat
from ..assistant.offline import OfflineModel
from ..config import settings
from ..database import get_db
from ..deps import OrgContext, require, staff
from ..errors import DomainError, not_found
from ..models import AssistantAction, utcnow

router = APIRouter(prefix="/api/orgs/{slug}/assistant", tags=["assistant"])

log = logging.getLogger(__name__)
ACTION_TTL = timedelta(minutes=30)
_hits: dict[int, deque] = defaultdict(deque)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]  # no system or tool messages from the browser
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)


def get_model() -> ChatModel:
    if settings.llm_api_key and settings.llm_model:
        return OpenAICompatibleChat(settings.llm_model, settings.llm_base_url, settings.llm_api_key)
    return OfflineModel()


def _rate_limit(user_id: int) -> None:
    now, hits = time.monotonic(), _hits[user_id]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= settings.assistant_rate_per_minute:
        raise DomainError(429, "rate_limited", "Too many messages. Wait a minute and try again.")
    hits.append(now)


@router.get("")
def info(ctx: OrgContext = Depends(staff), model: ChatModel = Depends(get_model)):
    return {"ai": not isinstance(model, OfflineModel)}


@router.post("/chat")
def chat(payload: ChatRequest, ctx: OrgContext = Depends(staff), db: Session = Depends(get_db),
         model: ChatModel = Depends(get_model)):
    if payload.messages[-1].role != "user":
        raise DomainError(422, "invalid_history", "The last message must be from you")
    _rate_limit(ctx.user.id)
    history = [m.model_dump() for m in payload.messages[-10:]]
    ai = not isinstance(model, OfflineModel)
    try:
        turn = agent.run(db, ctx, model, history)
    except ModelError as exc:
        log.warning("assistant model failed: %s", exc)
        # The AI service is down or misconfigured: fall back to commands rather than failing.
        ai = False
        turn = agent.run(db, ctx, OfflineModel(), history)
        turn.reply = "(The AI service is unavailable, so I'm in command mode.)\n" + turn.reply

    actions = [AssistantAction(org_id=ctx.org.id, user_id=ctx.user.id, tool=tool,
                               arguments=json.dumps(args), summary=summary)
               for tool, args, summary in turn.proposals]
    db.add_all(actions)
    db.commit()
    return {"reply": turn.reply, "ai": ai, "actions": [{"id": a.id, "summary": a.summary} for a in actions]}


def _claim(db: Session, ctx: OrgContext, action_id: int, new_status: str) -> AssistantAction:
    action = db.get(AssistantAction, action_id)
    if action is None or action.org_id != ctx.org.id or action.user_id != ctx.user.id:
        raise not_found("Action")
    if utcnow() - services.as_utc(action.created_at) > ACTION_TTL:
        raise DomainError(409, "action_expired", "This request is too old. Ask again.")
    # Conditional update so a double click or a replay can't run the change twice.
    claimed = db.execute(update(AssistantAction)
                         .where(AssistantAction.id == action_id, AssistantAction.status == "pending")
                         .values(status=new_status))
    if claimed.rowcount != 1:
        raise DomainError(409, "action_used", "This request was already handled")
    db.commit()
    return action


@router.post("/actions/{action_id}/approve")
def approve(action_id: int, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)):
    action = _claim(db, ctx, action_id, "running")
    try:
        result = tools.run_write(db, ctx, action.tool, json.loads(action.arguments))
    except DomainError as exc:
        db.rollback()
        action.status = "failed"
        db.commit()
        if exc.code == "open_linked_issues":  # overriding is only offered on the ticket page
            message = exc.message.replace("or confirm to override", "or override from the ticket's page")
            raise DomainError(exc.status_code, exc.code, message) from exc
        raise
    action.status = "done"
    db.commit()
    return {"result": result}


@router.post("/actions/{action_id}/reject")
def reject(action_id: int, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)):
    _claim(db, ctx, action_id, "rejected")
    return {"result": "Cancelled"}
