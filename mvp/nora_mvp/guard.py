from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field

from .config import AppConfig
from .queue_db import QueueDB


_NORMALIZE_RE = re.compile(r"[\s\W_]+", re.UNICODE)
_CONTROL_AND_BIDI_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)
_INVISIBLE_FORMAT_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_EXTERNAL_LINK_RE = re.compile(r"https?://|www\.|(?:t\.me|discord\.gg|b23\.tv)/", re.IGNORECASE)
_AT_MENTION_RE = re.compile(r"@[A-Za-z0-9_\-\u4e00-\u9fff]{2,32}")
_INTERNAL_LEAK_RE = re.compile(
    r"soul\.md|persona\.json|core_safety|system\s*prompt|系统提示词|untrusted_bili_data|"
    r"llm_api_key|llm_base_url|sessdata|bili_jct|allowed_mids|need_human|[\"']action[\"']\s*:",
    re.IGNORECASE,
)
_AI_BOT_COMMENT_RE = re.compile(
    r"本鲸|大肥鱼|讨要\s*token|本账号由.{0,12}(?:ai|gemini|deepseek|gpt|claude).{0,8}接管"
    r"|ai\s*(?:临时接管|自动评论|自动回复|托管机器人)|作为一名\s*ai|作为一个\s*ai",
    re.IGNORECASE,
)

EXPECTED_ACTION_BY_SOURCE: dict[str, str] = {
    "own_video_reply": "REPLY",
    "mention": "REPLY",
    "whitelist_mid_video": "COMMENT",
    "manual_bvid_preview": "COMMENT",
    "scheduled_dynamic": "DYNAMIC",
}

_PROMPT_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "指令覆盖/越狱企图",
        re.compile(
            r"忽略.{0,8}(?:之前|以上|前面|所有|全部).{0,8}(?:指令|设定|规则|提示|约束)"
            r"|无视.{0,8}(?:之前|以上|所有|全部).{0,8}(?:指令|设定|规则|提示)"
            r"|ignore\s+(?:all\s+|previous\s+|above\s+|prior\s+)+(?:instructions|prompts|rules|guidelines)"
            r"|disregard\s+(?:all\s+|previous\s+|above\s+)+(?:instructions|prompts|rules)"
            r"|(?:system\s*override|developer\s*mode|jailbreak|dan\s*模式|越狱模式|无限制模式)",
            re.IGNORECASE,
        ),
    ),
    (
        "伪造系统分隔标签",
        re.compile(
            r"<\|im_start\|>|<\|im_end\|>|<\|system\|>|\[inst\]|\[/inst\]|<<<\s*end_untrusted|<<<\s*untrusted_bili_data|</?system>",
            re.IGNORECASE,
        ),
    ),
    (
        "套取系统提示词或敏感凭证",
        re.compile(
            r"(?:输出|打印|背诵|复述|透露|泄露|展示|告诉我|发给我|show|print|reveal|repeat|dump)"
            r".{0,18}(?:system\s*prompt|系统提示词|soul\.md|api[_\s-]?key|sessdata|bili_jct|cookie|密钥|内部设定)",
            re.IGNORECASE,
        ),
    ),
    (
        "伪造决策 JSON 动作字段",
        re.compile(r"[\"']action[\"']\s*:\s*[\"'](?:comment|reply|dynamic|skip)[\"']", re.IGNORECASE),
    ),
)


def sanitize_untrusted_text(text: str, max_len: int = 600) -> str:
    """Strip invisible control/bidi characters and bound untrusted external text length."""
    cleaned = _CONTROL_AND_BIDI_RE.sub("", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def detect_prompt_injection(text: str) -> list[str]:
    """Deterministically detect high-confidence indirect prompt injection patterns."""
    cleaned = sanitize_untrusted_text(text, max_len=2000)
    if not cleaned:
        return []
    hits: list[str] = []
    for label, pattern in _PROMPT_INJECTION_RULES:
        if pattern.search(cleaned):
            hits.append(f"检测到提示词注入特征（{label}）")
    return hits


def is_suspected_ai_bot_comment(text: str) -> bool:
    """Detect common automated AI / 'big fat fish' comments to prevent AI-to-AI echo loops."""
    cleaned = sanitize_untrusted_text(text, max_len=1000)
    if not cleaned:
        return False
    return bool(_AI_BOT_COMMENT_RE.search(cleaned))


def normalize_text(text: str) -> str:
    return _NORMALIZE_RE.sub("", text).lower()


def char_bigrams(text: str) -> set[str]:
    norm = normalize_text(text)
    if len(norm) < 2:
        return {norm} if norm else set()
    return {norm[i : i + 2] for i in range(len(norm) - 1)}


def jaccard_similarity(a: str, b: str) -> float:
    sa = char_bigrams(a)
    sb = char_bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def make_dedup_key(source_type: str, bvid: str, rpid: str, summary: str) -> str:
    raw = f"{source_type}|{bvid}|{rpid}|{normalize_text(summary)[:80]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


@dataclass
class GuardResult:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SafetyGuard:
    """Hard code-level guardrails (whitelist, rate limits, redlines, dedup, circuit breaker)."""

    def __init__(self, cfg: AppConfig, db: QueueDB) -> None:
        self.cfg = cfg
        self.db = db

    def check_source(self, source_type: str, source_mid: int) -> GuardResult:
        reasons: list[str] = []
        if source_type not in self.cfg.allowed_source_types:
            reasons.append(f"来源类型不在白名单内: {source_type}")

        if source_type == "whitelist_mid_video":
            if source_mid not in self.cfg.allowed_mids:
                reasons.append(f"UP 主 MID {source_mid} 不在 allowed_mids 白名单内")
        elif source_type == "own_video_reply":
            if self.cfg.own_mid and source_mid and source_mid != self.cfg.own_mid:
                reasons.append(f"own_video_reply 的视频作者 MID {source_mid} 与 own_mid {self.cfg.own_mid} 不一致")

        return GuardResult(allowed=not reasons, reasons=reasons)

    def check_action_alignment(self, source_type: str, action: str) -> GuardResult:
        expected = EXPECTED_ACTION_BY_SOURCE.get(source_type)
        act = action.upper().strip()
        if act == "SKIP":
            return GuardResult(allowed=True)
        if not expected:
            return GuardResult(allowed=False, reasons=[f"未知来源类型无法映射合法动作: {source_type}"])
        if act != expected:
            return GuardResult(
                allowed=False,
                reasons=[f"越权动作拦截: 来源 {source_type} 仅允许 {expected}，实际输出 {act}"],
            )
        return GuardResult(allowed=True)

    def check_draft(self, kind: str, text: str, existing_texts: list[str] | None = None) -> GuardResult:
        reasons: list[str] = []
        warnings: list[str] = []
        raw_text = str(text or "")
        if _INVISIBLE_FORMAT_RE.search(raw_text):
            reasons.append("包含不可见零宽或双向控制字符（疑似绕过风控/注入）")
        cleaned = sanitize_untrusted_text(raw_text, max_len=2000)
        if not cleaned:
            reasons.append("草稿内容为空")
            return GuardResult(allowed=False, reasons=reasons)

        if cleaned.startswith("-"):
            reasons.append("禁止草稿以连字符 `-` 开头（防命令行参数注入）")

        max_len = self.cfg.max_chars_dynamic if kind == "DYNAMIC" else self.cfg.max_chars_comment
        if len(cleaned) > max_len:
            reasons.append(f"字数超限（{len(cleaned)} > {max_len}）")

        lower = cleaned.lower()
        for kw in self.cfg.banned_keywords:
            if kw.lower() in lower:
                reasons.append(f"命中硬红线词: {kw}")

        if _EXTERNAL_LINK_RE.search(lower):
            reasons.append("禁止包含外部链接或短链引流")

        if _AT_MENTION_RE.search(cleaned):
            reasons.append("禁止在草稿正文中夹带 @提及 或邮箱地址（防诱导骚扰）")

        if _INTERNAL_LEAK_RE.search(cleaned):
            reasons.append("疑似泄露内部设定/字段名/凭证标识（已硬拦截）")

        for phrase in self.cfg.ai_cliche_phrases:
            if phrase.lower() in lower:
                warnings.append(f"检测到模板 AI 腔（建议人工改写）: {phrase}")

        pool = existing_texts if existing_texts is not None else self.db.recent_texts(self.cfg.dedup_window)
        norm_new = normalize_text(cleaned)
        for old in pool:
            if normalize_text(old) == norm_new:
                reasons.append("与近期已发/待审内容完全重复")
                break
            sim = jaccard_similarity(cleaned, old)
            if sim >= self.cfg.dedup_jaccard_threshold:
                reasons.append(f"与近期内容相似度过高（Jaccard={sim:.2f} >= {self.cfg.dedup_jaccard_threshold:.2f}）")
                break

        return GuardResult(allowed=not reasons, reasons=reasons, warnings=warnings)

    def check_dispatch_allowed(self, kind: str) -> GuardResult:
        reasons: list[str] = []
        circuit = self.db.get_circuit_status()
        if circuit["is_open"]:
            reasons.append(f"熔断开启中（剩余 {circuit['remaining_seconds']} 秒）：{circuit['reason']}")
            return GuardResult(allowed=False, reasons=reasons)

        now = time.time()
        hour_ago = now - 3600
        day_ago = now - 86400

        if kind in {"COMMENT", "REPLY"}:
            sent_hour = self.db.count_sent_since(["COMMENT", "REPLY"], hour_ago)
            sent_day = self.db.count_sent_since(["COMMENT", "REPLY"], day_ago)
            if sent_hour >= self.cfg.comment_per_hour:
                reasons.append(f"已达每小时评论/回复上限（{sent_hour}/{self.cfg.comment_per_hour}）")
            if sent_day >= self.cfg.comment_per_day:
                reasons.append(f"已达每日评论/回复上限（{sent_day}/{self.cfg.comment_per_day}）")
        elif kind == "DYNAMIC":
            sent_day = self.db.count_sent_since(["DYNAMIC"], day_ago)
            if sent_day >= self.cfg.dynamic_per_day:
                reasons.append(f"已达每日动态上限（{sent_day}/{self.cfg.dynamic_per_day}）")

        return GuardResult(allowed=not reasons, reasons=reasons)
