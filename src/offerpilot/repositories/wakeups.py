from __future__ import annotations

# 业务地图：docs/architecture/code-map/workbench-automation.md（Wakeup 与主动队列的区别）。

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from offerpilot.models import Wakeup


@dataclass
class WakeupCreate:
    kind: str
    due_at: datetime
    payload: dict[str, Any]


class WakeupsRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._session_factory = session_factory

    def create(self, data: WakeupCreate) -> Wakeup:
        wakeup = Wakeup(
            kind=data.kind,
            due_at=_utc_naive(data.due_at),
            payload_json=json.dumps(data.payload, ensure_ascii=False, separators=(",", ":")),
            status="pending",
        )
        with self._session_factory() as session:
            session.add(wakeup)
            session.commit()
            session.refresh(wakeup)
            return wakeup

    def list_wakeups(self, status: str = "") -> list[Wakeup]:
        statement = select(Wakeup)
        if status:
            statement = statement.where(Wakeup.status == status)
        statement = statement.order_by(Wakeup.due_at.asc(), Wakeup.id.asc())
        with self._session_factory() as session:
            return list(session.scalars(statement))

    def dispatch_due(self, now: datetime, limit: int = 25) -> list[Wakeup]:
        # 这里只把到期记录标为 dispatched 并返回；不会在此发送通知、调用模型或执行 payload。
        limit = min(max(limit or 25, 1), 100)
        now_utc = _utc_naive(now)
        with self._session_factory() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            statement = (
                select(Wakeup)
                .where(Wakeup.status == "pending", Wakeup.due_at <= now_utc)
                .order_by(Wakeup.due_at.asc(), Wakeup.id.asc())
                .limit(limit)
            )
            wakeups = list(session.scalars(statement))
            for wakeup in wakeups:
                wakeup.status = "dispatched"
                wakeup.dispatched_at = now_utc
            session.commit()
            for wakeup in wakeups:
                session.refresh(wakeup)
            return wakeups


def wakeup_payload(wakeup: Wakeup) -> dict[str, Any]:
    try:
        payload = json.loads(wakeup.payload_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    return {
        "id": wakeup.id,
        "kind": wakeup.kind,
        "due_at": _format_utc(wakeup.due_at),
        "payload": payload,
        "status": wakeup.status,
        "dispatched_at": _format_utc(wakeup.dispatched_at) if wakeup.dispatched_at else None,
        "created_at": _format_utc(wakeup.created_at),
    }


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _format_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
