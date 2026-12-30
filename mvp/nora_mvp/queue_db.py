from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


VALID_KINDS = {"COMMENT", "REPLY", "DYNAMIC"}
VALID_STATUSES = {
    "PENDING",
    "APPROVED",
    "REJECTED",
    "SENT",
    "SEND_FAILED",
    "SKIPPED",
    "SHADOWBANNED",
}


def now_ts() -> float:
    return time.time()


@dataclass
class TaskRecord:
    id: int
    kind: str
    source_type: str
    source_mid: int
    source_name: str
    bvid: str
    oid: str
    rpid: str
    parent_text: str
    context_summary: str
    llm_reason: str
    draft: str
    edited_text: str
    risk_level: str
    guard_warnings: str
    status: str
    remote_id: str
    shadowban_check_at: float | None
    shadowban_status: str
    error_msg: str
    created_at: float
    updated_at: float
    sent_at: float | None

    @property
    def final_text(self) -> str:
        return (self.edited_text or self.draft).strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "source_type": self.source_type,
            "source_mid": self.source_mid,
            "source_name": self.source_name,
            "bvid": self.bvid,
            "oid": self.oid,
            "rpid": self.rpid,
            "parent_text": self.parent_text,
            "context_summary": self.context_summary,
            "llm_reason": self.llm_reason,
            "draft": self.draft,
            "edited_text": self.edited_text,
            "final_text": self.final_text,
            "risk_level": self.risk_level,
            "guard_warnings": json.loads(self.guard_warnings) if self.guard_warnings else [],
            "status": self.status,
            "remote_id": self.remote_id,
            "shadowban_check_at": self.shadowban_check_at,
            "shadowban_status": self.shadowban_status,
            "error_msg": self.error_msg,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "sent_at": self.sent_at,
        }


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_mid INTEGER NOT NULL DEFAULT 0,
    source_name TEXT NOT NULL DEFAULT '',
    bvid TEXT NOT NULL DEFAULT '',
    oid TEXT NOT NULL DEFAULT '',
    rpid TEXT NOT NULL DEFAULT '',
    parent_text TEXT NOT NULL DEFAULT '',
    context_summary TEXT NOT NULL DEFAULT '',
    llm_reason TEXT NOT NULL DEFAULT '',
    draft TEXT NOT NULL DEFAULT '',
    edited_text TEXT NOT NULL DEFAULT '',
    risk_level TEXT NOT NULL DEFAULT 'medium',
    guard_warnings TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'PENDING',
    remote_id TEXT NOT NULL DEFAULT '',
    shadowban_check_at REAL,
    shadowban_status TEXT NOT NULL DEFAULT '',
    error_msg TEXT NOT NULL DEFAULT '',
    dedup_key TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    sent_at REAL
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tasks_sent_at ON tasks(sent_at);
CREATE INDEX IF NOT EXISTS idx_tasks_dedup_key ON tasks(dedup_key);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    level TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER,
    kind TEXT NOT NULL DEFAULT 'COMMENT',
    source_mid INTEGER NOT NULL DEFAULT 0,
    feedback_type TEXT NOT NULL,
    reason_tag TEXT NOT NULL DEFAULT '',
    original_draft TEXT NOT NULL DEFAULT '',
    final_draft TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_feedback_lookup ON feedback_memory(enabled, kind, created_at DESC);
"""


class QueueDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_task(self, row: sqlite3.Row) -> TaskRecord:
        return TaskRecord(
            id=int(row["id"]),
            kind=str(row["kind"]),
            source_type=str(row["source_type"]),
            source_mid=int(row["source_mid"]),
            source_name=str(row["source_name"]),
            bvid=str(row["bvid"]),
            oid=str(row["oid"]),
            rpid=str(row["rpid"]),
            parent_text=str(row["parent_text"]),
            context_summary=str(row["context_summary"]),
            llm_reason=str(row["llm_reason"]),
            draft=str(row["draft"]),
            edited_text=str(row["edited_text"]),
            risk_level=str(row["risk_level"]),
            guard_warnings=str(row["guard_warnings"]),
            status=str(row["status"]),
            remote_id=str(row["remote_id"]),
            shadowban_check_at=float(row["shadowban_check_at"]) if row["shadowban_check_at"] is not None else None,
            shadowban_status=str(row["shadowban_status"]),
            error_msg=str(row["error_msg"]),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            sent_at=float(row["sent_at"]) if row["sent_at"] is not None else None,
        )

    def log_event(self, event_type: str, message: str, level: str = "INFO", task_id: int | None = None) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO events (task_id, level, event_type, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (task_id, level, event_type, message, now_ts()),
            )
            self._conn.commit()

    def list_events(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, task_id, level, event_type, message, created_at FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def has_dedup_key(self, dedup_key: str) -> bool:
        if not dedup_key:
            return False
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM tasks WHERE dedup_key = ? LIMIT 1", (dedup_key,)).fetchone()
        return row is not None

    def has_active_comment_for_bvid(self, bvid: str, exclude_task_id: int | None = None) -> TaskRecord | None:
        clean_bv = (bvid or "").strip()
        if not clean_bv:
            return None
        with self._lock:
            if exclude_task_id is not None:
                row = self._conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE bvid = ? AND kind = 'COMMENT' AND status IN ('PENDING', 'APPROVED', 'SENT') AND id != ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (clean_bv, exclude_task_id),
                ).fetchone()
            else:
                row = self._conn.execute(
                    """
                    SELECT * FROM tasks
                    WHERE bvid = ? AND kind = 'COMMENT' AND status IN ('PENDING', 'APPROVED', 'SENT')
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (clean_bv,),
                ).fetchone()
        return self._row_to_task(row) if row else None

    def skip_same_bvid_duplicates(self, bvid: str, keep_task_id: int | None = None) -> int:
        clean_bv = (bvid or "").strip()
        if not clean_bv:
            return 0
        now = now_ts()
        with self._lock:
            if keep_task_id is not None:
                cur = self._conn.execute(
                    """
                    UPDATE tasks SET status = 'SKIPPED', updated_at = ?
                    WHERE bvid = ? AND kind = 'COMMENT' AND status IN ('PENDING', 'APPROVED') AND id != ?
                    """,
                    (now, clean_bv, keep_task_id),
                )
            else:
                cur = self._conn.execute(
                    """
                    UPDATE tasks SET status = 'SKIPPED', updated_at = ?
                    WHERE bvid = ? AND kind = 'COMMENT' AND status IN ('PENDING', 'APPROVED')
                    """,
                    (now, clean_bv),
                )
            changed = cur.rowcount
            self._conn.commit()
        if changed > 0:
            self.log_event("DEDUP_CLEANUP", f"已跳过 {clean_bv} 下 {changed} 条旧待审/已批评论草稿", task_id=keep_task_id)
        return changed

    def mark_manual_sent(self, task_id: int, remote_id: str = "", shadowban_delay_seconds: int = 90) -> TaskRecord:
        now = now_ts()
        clean_rid = (remote_id or "").strip()[:64] or f"manual-{task_id}"
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise KeyError(f"Task #{task_id} not found")
            current = self._row_to_task(row)
            if current.status not in {"PENDING", "APPROVED"}:
                raise ValueError(f"仅待审或已批任务可标记为已手动发布（当前状态：{current.status}）")
            check_at = now + max(0, shadowban_delay_seconds)
            self._conn.execute(
                """
                UPDATE tasks
                SET status = 'SENT', remote_id = ?, sent_at = ?, shadowban_check_at = ?,
                    shadowban_status = 'PENDING_CHECK', error_msg = '', updated_at = ?
                WHERE id = ?
                """,
                (clean_rid, now, check_at, now, task_id),
            )
            self._conn.commit()
        self.log_event("MANUAL_SENT", f"人工标记任务 #{task_id} 已手动发布（remote_id={clean_rid}）", task_id=task_id)
        updated = self.get_task(task_id)
        assert updated is not None
        return updated

    def enqueue_task(
        self,
        *,
        kind: str,
        source_type: str,
        source_mid: int = 0,
        source_name: str = "",
        bvid: str = "",
        oid: str = "",
        rpid: str = "",
        parent_text: str = "",
        context_summary: str = "",
        llm_reason: str = "",
        draft: str = "",
        risk_level: str = "medium",
        guard_warnings: list[str] | None = None,
        status: str = "PENDING",
        dedup_key: str = "",
    ) -> int:
        if kind not in VALID_KINDS:
            raise ValueError(f"Unsupported task kind: {kind}")
        if status not in VALID_STATUSES:
            raise ValueError(f"Unsupported task status: {status}")

        ts = now_ts()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO tasks (
                    kind, source_type, source_mid, source_name, bvid, oid, rpid,
                    parent_text, context_summary, llm_reason, draft, risk_level,
                    guard_warnings, status, dedup_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    kind,
                    source_type,
                    source_mid,
                    source_name,
                    bvid,
                    oid,
                    rpid,
                    parent_text,
                    context_summary,
                    llm_reason,
                    draft,
                    risk_level,
                    json.dumps(guard_warnings or [], ensure_ascii=False),
                    status,
                    dedup_key,
                    ts,
                    ts,
                ),
            )
            task_id = int(cur.lastrowid)
            self._conn.commit()
        self.log_event("ENQUEUE", f"新增 {kind} 任务 #{task_id}（{source_type}，状态 {status}）", task_id=task_id)
        return task_id

    def get_task(self, task_id: int) -> TaskRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_task(row) if row else None

    def list_tasks(self, statuses: list[str] | None = None, limit: int = 50) -> list[TaskRecord]:
        with self._lock:
            if statuses:
                placeholders = ",".join("?" for _ in statuses)
                rows = self._conn.execute(
                    f"SELECT * FROM tasks WHERE status IN ({placeholders}) ORDER BY id DESC LIMIT ?",
                    (*statuses, limit),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row_to_task(r) for r in rows]

    def recent_texts(self, limit: int = 30) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT COALESCE(NULLIF(edited_text, ''), draft) AS txt
                FROM tasks
                WHERE status IN ('PENDING', 'APPROVED', 'SENT', 'SHADOWBANNED')
                  AND TRIM(COALESCE(NULLIF(edited_text, ''), draft)) != ''
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [str(r["txt"]) for r in rows]

    def transition_review(
        self,
        task_id: int,
        action: str,
        edited_text: str | None = None,
        guard_warnings: list[str] | None = None,
    ) -> TaskRecord:
        """Human review action: approve | reject | skip."""
        mapping = {"approve": "APPROVED", "reject": "REJECTED", "skip": "SKIPPED"}
        if action not in mapping:
            raise ValueError(f"Unsupported review action: {action}")
        new_status = mapping[action]

        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise KeyError(f"Task #{task_id} not found")
            current = str(row["status"])
            if current not in {"PENDING", "APPROVED"}:
                raise ValueError(f"Task #{task_id} in status {current} cannot be {action}ed")

            final_edit = row["edited_text"] if edited_text is None else edited_text.strip()
            warnings_json = row["guard_warnings"] if guard_warnings is None else json.dumps(guard_warnings, ensure_ascii=False)
            self._conn.execute(
                "UPDATE tasks SET status = ?, edited_text = ?, guard_warnings = ?, updated_at = ? WHERE id = ?",
                (new_status, final_edit, warnings_json, now_ts(), task_id),
            )
            self._conn.commit()
            updated = self.get_task(task_id)
            assert updated is not None
        self.log_event("REVIEW", f"人工审核任务 #{task_id} -> {new_status}", task_id=task_id)
        return updated

    def mark_sent(self, task_id: int, remote_id: str, shadowban_delay_seconds: int) -> None:
        ts = now_ts()
        check_at = ts + max(0, shadowban_delay_seconds)
        with self._lock:
            self._conn.execute(
                """
                UPDATE tasks
                SET status = 'SENT', remote_id = ?, sent_at = ?, shadowban_check_at = ?,
                    shadowban_status = 'PENDING_CHECK', error_msg = '', updated_at = ?
                WHERE id = ?
                """,
                (remote_id, ts, check_at, ts, task_id),
            )
            self._conn.commit()
        self.log_event("SENT", f"任务 #{task_id} 已发送（remote_id={remote_id}），已排入匿名回查", task_id=task_id)

    def mark_failed(self, task_id: int, error_msg: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status = 'SEND_FAILED', error_msg = ?, updated_at = ? WHERE id = ?",
                (error_msg, now_ts(), task_id),
            )
            self._conn.commit()
        self.log_event("SEND_FAILED", f"任务 #{task_id} 发送失败：{error_msg}", level="ERROR", task_id=task_id)

    def mark_shadowban_result(self, task_id: int, visible: bool, detail: str) -> None:
        status = "SENT" if visible else "SHADOWBANNED"
        sb_status = "VISIBLE" if visible else "HIDDEN"
        with self._lock:
            self._conn.execute(
                "UPDATE tasks SET status = ?, shadowban_status = ?, error_msg = ?, updated_at = ? WHERE id = ?",
                (status, sb_status, "" if visible else detail, now_ts(), task_id),
            )
            self._conn.commit()
        level = "INFO" if visible else "WARN"
        self.log_event("SHADOWBAN_CHECK", f"任务 #{task_id} 匿名回查：{sb_status}（{detail}）", level=level, task_id=task_id)

    def due_shadowban_checks(self, now: float | None = None) -> list[TaskRecord]:
        ts = now_ts() if now is None else now
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'SENT'
                  AND kind IN ('COMMENT', 'REPLY')
                  AND shadowban_status = 'PENDING_CHECK'
                  AND shadowban_check_at IS NOT NULL
                  AND shadowban_check_at <= ?
                ORDER BY shadowban_check_at ASC
                """,
                (ts,),
            ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def count_sent_since(self, kinds: list[str], since_ts: float) -> int:
        placeholders = ",".join("?" for _ in kinds)
        with self._lock:
            row = self._conn.execute(
                f"""
                SELECT COUNT(*) AS cnt FROM tasks
                WHERE status IN ('SENT', 'SHADOWBANNED')
                  AND kind IN ({placeholders})
                  AND sent_at IS NOT NULL
                  AND sent_at >= ?
                """,
                (*kinds, since_ts),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def status_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute("SELECT status, COUNT(*) AS cnt FROM tasks GROUP BY status").fetchall()
        counts = {s: 0 for s in VALID_STATUSES}
        for r in rows:
            counts[str(r["status"])] = int(r["cnt"])
        return counts

    # --- State & Circuit Breaker ---
    def get_state(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO state (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    def get_circuit_status(self) -> dict[str, Any]:
        until = float(self.get_state("circuit_open_until", "0") or 0)
        reason = self.get_state("circuit_reason", "")
        strikes = int(self.get_state("circuit_strikes", "0") or 0)
        sb_streak = int(self.get_state("shadowban_streak", "0") or 0)
        is_open = until > now_ts()
        return {
            "is_open": is_open,
            "open_until": until if is_open else 0.0,
            "remaining_seconds": max(0, int(until - now_ts())) if is_open else 0,
            "reason": reason if is_open else "",
            "strikes": strikes,
            "shadowban_streak": sb_streak,
        }

    def trip_circuit(self, reason: str, base_cooldown_minutes: int) -> float:
        strikes = int(self.get_state("circuit_strikes", "0") or 0) + 1
        cooldown_seconds = min(24 * 3600, base_cooldown_minutes * 60 * (2 ** (strikes - 1)))
        until = now_ts() + cooldown_seconds
        self.set_state("circuit_strikes", str(strikes))
        self.set_state("circuit_open_until", str(until))
        self.set_state("circuit_reason", reason)
        self.log_event(
            "CIRCUIT_OPEN",
            f"触发熔断（第 {strikes} 次），暂停写操作 {cooldown_seconds // 60} 分钟：{reason}",
            level="ERROR",
        )
        return until

    def reset_circuit(self) -> None:
        self.set_state("circuit_strikes", "0")
        self.set_state("circuit_open_until", "0")
        self.set_state("circuit_reason", "")
        self.set_state("shadowban_streak", "0")
        self.log_event("CIRCUIT_RESET", "已手动重置熔断状态与连续吞评计数", level="INFO")

    def record_shadowban_observation(self, visible: bool, trip_count: int, base_cooldown_minutes: int) -> bool:
        if visible:
            self.set_state("shadowban_streak", "0")
            return False
        streak = int(self.get_state("shadowban_streak", "0") or 0) + 1
        self.set_state("shadowban_streak", str(streak))
        if streak >= trip_count:
            self.trip_circuit(f"连续 {streak} 次匿名回查疑似被 Shadowban", base_cooldown_minutes)
            return True
        return False

    def add_feedback_memory(
        self,
        *,
        kind: str,
        feedback_type: str,
        original_draft: str = "",
        final_draft: str = "",
        reason_tag: str = "",
        note: str = "",
        source_mid: int = 0,
        task_id: int | None = None,
    ) -> dict[str, Any]:
        clean_kind = kind.upper().strip() if kind else "COMMENT"
        if clean_kind not in VALID_KINDS:
            clean_kind = "COMMENT"
        clean_type = feedback_type.lower().strip()
        if clean_type not in {"edited", "rejected", "manual"}:
            raise ValueError(f"Unsupported feedback_type: {feedback_type}")
        now = now_ts()
        orig = original_draft.strip()[:120]
        final = final_draft.strip()[:120]
        tag = reason_tag.strip()[:24]
        clean_note = note.strip()[:120]
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT * FROM feedback_memory
                WHERE kind = ? AND feedback_type = ? AND original_draft = ? AND final_draft = ? AND note = ?
                LIMIT 1
                """,
                (clean_kind, clean_type, orig, final, clean_note),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            cur = self._conn.execute(
                """
                INSERT INTO feedback_memory (
                    task_id, kind, source_mid, feedback_type, reason_tag,
                    original_draft, final_draft, note, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (task_id, clean_kind, int(source_mid or 0), clean_type, tag, orig, final, clean_note, now),
            )
            fid = int(cur.lastrowid)
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM feedback_memory WHERE id = ?", (fid,)).fetchone()
        self.log_event("MEMORY_ADD", f"新增校准记忆 #{fid}（{clean_type}/{tag or '无标签'}）", task_id=task_id)
        return dict(row)

    def list_feedback_memory(self, limit: int = 50, enabled_only: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if enabled_only:
                rows = self._conn.execute(
                    "SELECT * FROM feedback_memory WHERE enabled = 1 ORDER BY created_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM feedback_memory ORDER BY created_at DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def select_relevant_feedback(self, kind: str, source_mid: int = 0, limit: int = 3) -> list[dict[str, Any]]:
        clean_kind = kind.upper().strip() if kind else "COMMENT"
        cap = max(1, min(int(limit), 6))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM feedback_memory
                WHERE enabled = 1 AND kind = ?
                ORDER BY (CASE WHEN source_mid > 0 AND source_mid = ? THEN 0 ELSE 1 END),
                         created_at DESC, id DESC
                LIMIT ?
                """,
                (clean_kind, int(source_mid or 0), cap),
            ).fetchall()
        return [dict(r) for r in rows]

    def toggle_feedback_memory(self, memory_id: int, enabled: bool) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE feedback_memory SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, memory_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Feedback memory #{memory_id} not found")
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM feedback_memory WHERE id = ?", (memory_id,)).fetchone()
        return dict(row)

    def delete_feedback_memory(self, memory_id: int) -> None:
        with self._lock:
            cur = self._conn.execute("DELETE FROM feedback_memory WHERE id = ?", (memory_id,))
            if cur.rowcount == 0:
                raise KeyError(f"Feedback memory #{memory_id} not found")
            self._conn.commit()
        self.log_event("MEMORY_DELETE", f"已删除校准记忆 #{memory_id}")
