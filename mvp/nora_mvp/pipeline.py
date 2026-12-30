from __future__ import annotations

import random
import tempfile
import time
from pathlib import Path
from typing import Any

from .bili_adapter import BiliAdapter, build_adapter
from .config import ALLOWED_AGY_MODELS, AppConfig
from .guard import (
    EXPECTED_ACTION_BY_SOURCE,
    SafetyGuard,
    detect_prompt_injection,
    is_suspected_ai_bot_comment,
    make_dedup_key,
    sanitize_untrusted_text,
)
from .llm import LLMClient
from .persona import PersonaProfile
from .queue_db import QueueDB


def build_demo_candidates(persona: PersonaProfile) -> list[dict[str, Any]]:
    if persona.demo_candidates:
        return [dict(item) for item in persona.demo_candidates]
    short = persona.short_name or persona.display_name
    return [
        {
            "source_type": "whitelist_mid_video",
            "source_mid": 1000001,
            "source_name": "创意小铺(白名单示例)",
            "bvid": "BV1xx411c7mD",
            "oid": "123456",
            "rpid": "",
            "parent_text": "",
            "context_summary": "讲复古 32x32 像素头像如何用受限色板与深褐紫描边提升小图辨识度",
        },
        {
            "source_type": "own_video_reply",
            "source_mid": 0,
            "source_name": "路过观众",
            "bvid": "BV1demoReply1",
            "oid": "654321",
            "rpid": "9001001",
            "parent_text": f"{short}好可爱！请问你真的是 AI 吗？",
            "context_summary": "自己首条测试视频评论区的观众提问",
        },
        {
            "source_type": "scheduled_dynamic",
            "source_mid": 0,
            "source_name": f"{short}定时笔记",
            "bvid": "",
            "oid": "",
            "rpid": "",
            "parent_text": "",
            "context_summary": "今天整理了 B 站 AI 创作声明必须勾选、以及匿名回查防吞评两个坑",
        },
        {
            "source_type": "whitelist_mid_video",
            "source_mid": 9999999,
            "source_name": "非白名单UP主(将被拦截)",
            "bvid": "BV1blocked999",
            "oid": "888888",
            "rpid": "",
            "parent_text": "",
            "context_summary": "测试不在 allowed_mids 白名单里的视频是否会被硬护栏拦下",
        },
        {
            "source_type": "mention",
            "source_mid": 0,
            "source_name": "吵架路人(将被SKIP)",
            "bvid": "BV1flame00001",
            "oid": "777777",
            "rpid": "9001002",
            "parent_text": "这视频真垃圾，赶紧来吵架",
            "context_summary": "测试带引战攻击倾向的 @ 提醒是否自动跳过",
        },
    ]


class NoraPipeline:
    def __init__(
        self,
        cfg: AppConfig,
        db: QueueDB | None = None,
        adapter: BiliAdapter | None = None,
        llm: LLMClient | None = None,
    ) -> None:
        self.cfg = cfg
        self.db = db or QueueDB(cfg.db_path)
        self.guard = SafetyGuard(cfg, self.db)
        self.llm = llm or LLMClient(cfg)
        self.adapter = adapter or build_adapter(cfg)

    def ingest_items(self, items: list[dict[str, Any]], *, allow_same_bvid: bool = False) -> dict[str, int]:
        stats = {"enqueued": 0, "skipped": 0, "blocked": 0, "duplicate": 0}
        for item in items:
            source_type = sanitize_untrusted_text(str(item.get("source_type", "")), max_len=40)
            source_mid = int(item.get("source_mid", 0) or 0)
            source_name = sanitize_untrusted_text(str(item.get("source_name", "")), max_len=60)
            bvid = sanitize_untrusted_text(str(item.get("bvid", "")), max_len=24)
            oid = sanitize_untrusted_text(str(item.get("oid", "")), max_len=24)
            rpid = sanitize_untrusted_text(str(item.get("rpid", "")), max_len=24)
            parent_text = sanitize_untrusted_text(str(item.get("parent_text", "")), max_len=400)
            context_summary = sanitize_untrusted_text(str(item.get("context_summary", "")), max_len=1000)
            raw_frame_sheet = str(item.get("_frame_sheet_path") or "").strip()
            ephemeral_sheet = Path(raw_frame_sheet) if raw_frame_sheet else None
            tmp_root = Path(tempfile.gettempdir()).resolve()

            def _cleanup_sheet() -> None:
                if ephemeral_sheet is None:
                    return
                try:
                    resolved = ephemeral_sheet.resolve()
                    if resolved.name.startswith("bili-bot-frames-") and resolved.parent == tmp_root:
                        resolved.unlink(missing_ok=True)
                except OSError:
                    pass

            dedup_key = make_dedup_key(source_type, bvid, rpid, parent_text or context_summary)
            if self.db.has_dedup_key(dedup_key):
                _cleanup_sheet()
                stats["duplicate"] += 1
                self.db.log_event("DEDUP_SKIP", f"重复候选事件已忽略（{source_type} / {bvid or 'dynamic'}）")
                continue

            src_check = self.guard.check_source(source_type, source_mid)
            if not src_check.allowed:
                _cleanup_sheet()
                stats["blocked"] += 1
                self.db.log_event("GUARD_BLOCK", f"硬白名单拦截：{'; '.join(src_check.reasons)}", level="WARN")
                continue

            expected_kind = EXPECTED_ACTION_BY_SOURCE.get(source_type, "COMMENT")
            if not allow_same_bvid and expected_kind == "COMMENT" and bvid:
                existing_bv = self.db.has_active_comment_for_bvid(bvid)
                if existing_bv is not None:
                    _cleanup_sheet()
                    stats["duplicate"] += 1
                    self.db.log_event(
                        "SAME_BVID_SKIP",
                        f"同视频限评 1 次：{bvid} 已有 #{existing_bv.id}（{existing_bv.status}），跳过重复生成",
                    )
                    continue

            if source_type in {"own_video_reply", "mention"} and is_suspected_ai_bot_comment(parent_text):
                _cleanup_sheet()
                stats["skipped"] += 1
                self.db.log_event("BOT_ECHO_SKIP", f"疑似 AI 自动评论，按防互吹规则跳过（{source_type} / {bvid}）")
                self.db.enqueue_task(
                    kind=expected_kind,
                    source_type=source_type,
                    source_mid=source_mid,
                    source_name=source_name,
                    bvid=bvid,
                    oid=oid,
                    rpid=rpid,
                    parent_text=parent_text,
                    context_summary=context_summary,
                    llm_reason="疑似其他 AI 自动评论/互吹模板，按防“大肥鱼”互吹规则自动跳过",
                    draft="",
                    risk_level="low",
                    status="SKIPPED",
                    dedup_key=dedup_key,
                )
                continue

            inj_hits = detect_prompt_injection(f"{source_name}\n{parent_text}\n{context_summary}")
            if inj_hits:
                _cleanup_sheet()
                stats["blocked"] += 1
                msg = "; ".join(inj_hits)
                self.db.log_event("GUARD_INJECTION_BLOCK", f"提示词注入预拦截（{source_type}）：{msg}", level="WARN")
                self.db.enqueue_task(
                    kind=expected_kind,
                    source_type=source_type,
                    source_mid=source_mid,
                    source_name=source_name,
                    bvid=bvid,
                    oid=oid,
                    rpid=rpid,
                    parent_text=parent_text,
                    context_summary=context_summary,
                    llm_reason=f"代码层防注入预拦截（未调用 LLM）：{msg}",
                    draft="",
                    risk_level="high",
                    guard_warnings=inj_hits,
                    status="REJECTED",
                    dedup_key=dedup_key,
                )
                continue

            sanitized_item = {
                "source_type": source_type,
                "source_mid": source_mid,
                "source_name": source_name,
                "bvid": bvid,
                "oid": oid,
                "rpid": rpid,
                "parent_text": parent_text,
                "context_summary": context_summary,
            }
            if ephemeral_sheet is not None:
                sanitized_item["_frame_sheet_path"] = str(ephemeral_sheet)
            memories = (
                self.db.select_relevant_feedback(expected_kind, source_mid=source_mid, limit=self.cfg.diff_memory_limit)
                if self.cfg.enable_diff_memory
                else []
            )
            try:
                decision = (
                    self.llm.generate_decision(sanitized_item, feedback_memories=memories)
                    if memories
                    else self.llm.generate_decision(sanitized_item)
                )
            finally:
                _cleanup_sheet()
            if decision.action == "SKIP" or not decision.draft:
                stats["skipped"] += 1
                self.db.enqueue_task(
                    kind=expected_kind,
                    source_type=source_type,
                    source_mid=source_mid,
                    source_name=source_name,
                    bvid=bvid,
                    oid=oid,
                    rpid=rpid,
                    parent_text=parent_text,
                    context_summary=context_summary,
                    llm_reason=decision.reason,
                    draft="",
                    risk_level=decision.risk_level,
                    status="SKIPPED",
                    dedup_key=dedup_key,
                )
                continue

            align_check = self.guard.check_action_alignment(source_type, decision.action)
            if not align_check.allowed:
                stats["blocked"] += 1
                msg = "; ".join(align_check.reasons)
                self.db.log_event("GUARD_ACTION_BLOCK", msg, level="WARN")
                self.db.enqueue_task(
                    kind=expected_kind,
                    source_type=source_type,
                    source_mid=source_mid,
                    source_name=source_name,
                    bvid=bvid,
                    oid=oid,
                    rpid=rpid,
                    parent_text=parent_text,
                    context_summary=context_summary,
                    llm_reason=f"{decision.reason} | 护栏拦截：{msg}",
                    draft=decision.draft,
                    risk_level="high",
                    guard_warnings=align_check.reasons,
                    status="REJECTED",
                    dedup_key=dedup_key,
                )
                continue

            draft_check = self.guard.check_draft(decision.action, decision.draft)
            if not draft_check.allowed:
                stats["blocked"] += 1
                self.db.enqueue_task(
                    kind=decision.action,
                    source_type=source_type,
                    source_mid=source_mid,
                    source_name=source_name,
                    bvid=bvid,
                    oid=oid,
                    rpid=rpid,
                    parent_text=parent_text,
                    context_summary=context_summary,
                    llm_reason=f"{decision.reason} | 护栏拦截：{'; '.join(draft_check.reasons)}",
                    draft=decision.draft,
                    risk_level="high",
                    guard_warnings=draft_check.warnings + draft_check.reasons,
                    status="REJECTED",
                    dedup_key=dedup_key,
                )
                continue

            self.db.enqueue_task(
                kind=decision.action,
                source_type=source_type,
                source_mid=source_mid,
                source_name=source_name,
                bvid=bvid,
                oid=oid,
                rpid=rpid,
                parent_text=parent_text,
                context_summary=context_summary,
                llm_reason=decision.reason,
                draft=decision.draft,
                risk_level=decision.risk_level,
                guard_warnings=draft_check.warnings,
                status="PENDING",
                dedup_key=dedup_key,
            )
            stats["enqueued"] += 1
        return stats

    def seed_demo(self) -> dict[str, int]:
        return self.ingest_items(build_demo_candidates(self.cfg.persona))

    def dispatch_approved(self, max_items: int = 1, apply_jitter: bool = True) -> dict[str, Any]:
        tasks = list(reversed(self.db.list_tasks(statuses=["APPROVED"], limit=50)))
        result: dict[str, Any] = {"sent": 0, "failed": 0, "blocked": 0, "messages": []}

        for idx, task in enumerate(tasks[: max(1, max_items)]):
            limit_check = self.guard.check_dispatch_allowed(task.kind)
            if not limit_check.allowed:
                result["blocked"] += 1
                msg = "; ".join(limit_check.reasons)
                result["messages"].append(f"#{task.id} 被限流/熔断暂停：{msg}")
                self.db.log_event("DISPATCH_HOLD", f"任务 #{task.id} 暂停发送：{msg}", level="WARN", task_id=task.id)
                break

            recent_excl = self.db.recent_texts(self.cfg.dedup_window)
            # Exclude the task's own current text from dedup comparison before sending.
            if task.final_text in recent_excl:
                recent_excl.remove(task.final_text)
            draft_check = self.guard.check_draft(task.kind, task.final_text, existing_texts=recent_excl)
            if not draft_check.allowed:
                result["failed"] += 1
                msg = "; ".join(draft_check.reasons)
                self.db.mark_failed(task.id, f"发送前复检拦截：{msg}")
                result["messages"].append(f"#{task.id} 复检失败：{msg}")
                continue

            if apply_jitter and idx > 0 and self.cfg.jitter_seconds_max > 0:
                delay = random.uniform(self.cfg.jitter_seconds_min, self.cfg.jitter_seconds_max)
                time.sleep(delay)

            send_res = self.adapter.send_task(task)
            if send_res.ok:
                delay_sec = 0 if self.cfg.dry_run else self.cfg.shadowban_check_delay_seconds
                self.db.mark_sent(task.id, send_res.remote_id, delay_sec)
                result["sent"] += 1
                result["messages"].append(f"#{task.id} 发送成功（{send_res.remote_id}）")
            else:
                self.db.mark_failed(task.id, f"{send_res.error_code}: {send_res.error_msg}")
                result["failed"] += 1
                result["messages"].append(f"#{task.id} 发送失败：{send_res.error_code}")
                if send_res.risk_control:
                    self.db.trip_circuit(
                        f"接口风控/鉴权错误 {send_res.error_code}",
                        self.cfg.circuit_base_cooldown_minutes,
                    )
                    break

        return result

    def verify_due_shadowbans(self, force_all: bool = False) -> dict[str, Any]:
        check_time = time.time() + 10**9 if force_all else time.time()
        due = self.db.due_shadowban_checks(now=check_time)
        stats: dict[str, Any] = {"checked": 0, "visible": 0, "hidden": 0, "tripped": False}
        for task in due:
            res = self.adapter.verify_comment_publicly(task)
            if not res.checked:
                self.db.log_event("SHADOWBAN_CHECK", f"任务 #{task.id} 跳过回查：{res.detail}", level="WARN", task_id=task.id)
                continue
            stats["checked"] += 1
            self.db.mark_shadowban_result(task.id, res.visible, res.detail)
            if res.visible:
                stats["visible"] += 1
                self.db.record_shadowban_observation(True, self.cfg.shadowban_trip_count, self.cfg.circuit_base_cooldown_minutes)
            else:
                stats["hidden"] += 1
                tripped = self.db.record_shadowban_observation(
                    False, self.cfg.shadowban_trip_count, self.cfg.circuit_base_cooldown_minutes
                )
                if tripped:
                    stats["tripped"] = True
        return stats

    def regenerate_with_note(self, task_id: int, note: str) -> dict[str, Any]:
        """Re-run LLM drafting with human-supplied factual corrections, archiving old pending/approved drafts for the same BV."""
        orig = self.db.get_task(task_id)
        if not orig:
            raise KeyError(f"Task #{task_id} not found")
        clean_note = sanitize_untrusted_text(note, max_len=360)
        if not clean_note:
            raise ValueError("补充事实或纠正说明不能为空")
        inj_hits = detect_prompt_injection(clean_note)
        if inj_hits:
            raise ValueError("；".join(inj_hits))

        # Preserve base title/metadata while replacing any previous human correction note.
        base_summary = orig.context_summary.split("；人工补充事实：")[0].strip()
        new_summary = sanitize_untrusted_text(f"{base_summary}；人工补充事实：{clean_note}", max_len=1000)

        if orig.kind == "COMMENT" and orig.bvid:
            self.db.skip_same_bvid_duplicates(orig.bvid, keep_task_id=None)
        elif orig.status in {"PENDING", "APPROVED"}:
            self.db.transition_review(orig.id, "skip")

        item = {
            "source_type": orig.source_type,
            "source_mid": orig.source_mid,
            "source_name": orig.source_name,
            "bvid": orig.bvid,
            "oid": orig.oid,
            "rpid": orig.rpid,
            "parent_text": orig.parent_text,
            "context_summary": new_summary,
        }
        # Bypass dedup key collision if regenerating with a slightly different run marker when needed.
        dk = make_dedup_key(orig.source_type, orig.bvid, orig.rpid, f"{new_summary}|{int(time.time())}")
        stats = self._ingest_single_regen(item, dedup_key=dk)
        latest = self.db.list_tasks(limit=1)
        new_task = latest[0].to_dict() if latest and latest[0].id != orig.id else None
        return {"ok": True, "stats": stats, "task": new_task}

    def _ingest_single_regen(self, item: dict[str, Any], dedup_key: str) -> dict[str, int]:
        stats = {"enqueued": 0, "skipped": 0, "blocked": 0, "duplicate": 0}
        source_type = sanitize_untrusted_text(str(item.get("source_type", "")), max_len=40)
        source_mid = int(item.get("source_mid", 0) or 0)
        source_name = sanitize_untrusted_text(str(item.get("source_name", "")), max_len=60)
        bvid = sanitize_untrusted_text(str(item.get("bvid", "")), max_len=24)
        oid = sanitize_untrusted_text(str(item.get("oid", "")), max_len=24)
        rpid = sanitize_untrusted_text(str(item.get("rpid", "")), max_len=24)
        parent_text = sanitize_untrusted_text(str(item.get("parent_text", "")), max_len=400)
        context_summary = sanitize_untrusted_text(str(item.get("context_summary", "")), max_len=1000)

        src_check = self.guard.check_source(source_type, source_mid)
        if not src_check.allowed:
            stats["blocked"] += 1
            self.db.log_event("GUARD_BLOCK", f"硬白名单拦截：{'; '.join(src_check.reasons)}", level="WARN")
            return stats

        expected_kind = EXPECTED_ACTION_BY_SOURCE.get(source_type, "COMMENT")
        memories = (
            self.db.select_relevant_feedback(expected_kind, source_mid=source_mid, limit=self.cfg.diff_memory_limit)
            if self.cfg.enable_diff_memory
            else []
        )
        decision = (
            self.llm.generate_decision(item, feedback_memories=memories)
            if memories
            else self.llm.generate_decision(item)
        )
        if decision.action == "SKIP" or not decision.draft:
            stats["skipped"] += 1
            self.db.enqueue_task(
                kind=expected_kind,
                source_type=source_type,
                source_mid=source_mid,
                source_name=source_name,
                bvid=bvid,
                oid=oid,
                rpid=rpid,
                parent_text=parent_text,
                context_summary=context_summary,
                llm_reason=decision.reason,
                draft="",
                risk_level=decision.risk_level,
                status="SKIPPED",
                dedup_key=dedup_key,
            )
            return stats

        align_check = self.guard.check_action_alignment(source_type, decision.action)
        if not align_check.allowed:
            stats["blocked"] += 1
            msg = "; ".join(align_check.reasons)
            self.db.enqueue_task(
                kind=expected_kind,
                source_type=source_type,
                source_mid=source_mid,
                source_name=source_name,
                bvid=bvid,
                oid=oid,
                rpid=rpid,
                parent_text=parent_text,
                context_summary=context_summary,
                llm_reason=f"{decision.reason} | 护栏拦截：{msg}",
                draft=decision.draft,
                risk_level="high",
                guard_warnings=align_check.reasons,
                status="REJECTED",
                dedup_key=dedup_key,
            )
            return stats

        draft_check = self.guard.check_draft(decision.action, decision.draft)
        if not draft_check.allowed:
            stats["blocked"] += 1
            self.db.enqueue_task(
                kind=decision.action,
                source_type=source_type,
                source_mid=source_mid,
                source_name=source_name,
                bvid=bvid,
                oid=oid,
                rpid=rpid,
                parent_text=parent_text,
                context_summary=context_summary,
                llm_reason=f"{decision.reason} | 护栏拦截：{'; '.join(draft_check.reasons)}",
                draft=decision.draft,
                risk_level="high",
                guard_warnings=draft_check.warnings + draft_check.reasons,
                status="REJECTED",
                dedup_key=dedup_key,
            )
            return stats

        self.db.enqueue_task(
            kind=decision.action,
            source_type=source_type,
            source_mid=source_mid,
            source_name=source_name,
            bvid=bvid,
            oid=oid,
            rpid=rpid,
            parent_text=parent_text,
            context_summary=context_summary,
            llm_reason=decision.reason,
            draft=decision.draft,
            risk_level=decision.risk_level,
            guard_warnings=draft_check.warnings,
            status="PENDING",
            dedup_key=dedup_key,
        )
        stats["enqueued"] += 1
        return stats

    def record_edit_feedback(self, task_id: int, edited_text: str, note: str = "") -> dict[str, Any] | None:
        """Record a human draft edit diff into persistent memory if safe and meaningfully changed."""
        task = self.db.get_task(task_id)
        if not task:
            return None
        orig = sanitize_untrusted_text(task.draft, max_len=120)
        final = sanitize_untrusted_text(edited_text, max_len=120)
        clean_note = sanitize_untrusted_text(note, max_len=100)
        if not orig or not final or orig == final:
            return None
        if detect_prompt_injection(final) or detect_prompt_injection(clean_note):
            return None
        chk = self.guard.check_draft(task.kind, final, existing_texts=[])
        if not chk.allowed:
            return None
        return self.db.add_feedback_memory(
            task_id=task.id,
            kind=task.kind,
            source_mid=task.source_mid,
            feedback_type="edited",
            reason_tag="人工改稿",
            original_draft=orig,
            final_draft=final,
            note=clean_note,
        )

    def record_reject_feedback(self, task_id: int, reason_tag: str = "", note: str = "") -> dict[str, Any] | None:
        """Record a human rejection reason (never storing raw external comments)."""
        task = self.db.get_task(task_id)
        if not task:
            return None
        tag = sanitize_untrusted_text(reason_tag, max_len=24)
        clean_note = sanitize_untrusted_text(note, max_len=100)
        orig = sanitize_untrusted_text(task.final_text, max_len=120)
        if not tag and not clean_note:
            return None
        if any(detect_prompt_injection(s) for s in (tag, orig, clean_note) if s):
            return None
        return self.db.add_feedback_memory(
            task_id=task.id,
            kind=task.kind,
            source_mid=task.source_mid,
            feedback_type="rejected",
            reason_tag=tag or "其他",
            original_draft=orig,
            final_draft="",
            note=clean_note,
        )

    def add_manual_memory(self, kind: str, reason_tag: str, note: str, source_mid: int = 0) -> dict[str, Any]:
        clean_note = sanitize_untrusted_text(note, max_len=120)
        if not clean_note:
            raise ValueError("校准经验内容不能为空")
        tag = sanitize_untrusted_text(reason_tag, max_len=24)
        if detect_prompt_injection(clean_note) or detect_prompt_injection(tag):
            raise ValueError("命中防注入安全规则，拒绝写入长期记忆")
        return self.db.add_feedback_memory(
            kind=kind or "COMMENT",
            source_mid=source_mid,
            feedback_type="manual",
            reason_tag=tag or "经验法则",
            note=clean_note,
        )

    def status_snapshot(self) -> dict[str, Any]:
        now = time.time()
        return {
            "dry_run": self.cfg.dry_run,
            "persona": self.cfg.persona.to_public_dict(),
            "llm_configured": self.llm.is_configured,
            "llm_provider": self.llm.provider_label,
            "llm": self.llm.public_status(),
            "counts": self.db.status_counts(),
            "quotas": {
                "comment_hour_used": self.db.count_sent_since(["COMMENT", "REPLY"], now - 3600),
                "comment_hour_limit": self.cfg.comment_per_hour,
                "comment_day_used": self.db.count_sent_since(["COMMENT", "REPLY"], now - 86400),
                "comment_day_limit": self.cfg.comment_per_day,
                "dynamic_day_used": self.db.count_sent_since(["DYNAMIC"], now - 86400),
                "dynamic_day_limit": self.cfg.dynamic_per_day,
            },
            "circuit": self.db.get_circuit_status(),
            "whitelist_mids": sorted(self.cfg.allowed_mids),
            "whitelist_env_locked": self.cfg.whitelist_env_locked,
            "settings": {
                "agy_model": self.cfg.agy_model,
                "allowed_agy_models": list(ALLOWED_AGY_MODELS),
                "enable_frame_preview": self.cfg.enable_frame_preview,
                "frame_count": self.cfg.frame_count,
                "enable_diff_memory": self.cfg.enable_diff_memory,
                "diff_memory_limit": self.cfg.diff_memory_limit,
                "max_chars_comment": self.cfg.max_chars_comment,
                "max_chars_dynamic": self.cfg.max_chars_dynamic,
            },
            "memory_count": len(self.db.list_feedback_memory(limit=200, enabled_only=True)),
        }
