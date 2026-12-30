from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import AppConfig
from .queue_db import TaskRecord


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_]+$")
_SECRET_ENV_KEYS = (
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "DEEPSEEK_API_KEY",
    "ANTHROPIC_API_KEY",
)


@dataclass
class SendResult:
    ok: bool
    remote_id: str = ""
    error_code: str = ""
    error_msg: str = ""
    risk_control: bool = False  # True for -352 / 412 / -101 etc.


@dataclass
class VisibilityResult:
    checked: bool
    visible: bool
    detail: str


class BiliAdapter:
    def send_task(self, task: TaskRecord) -> SendResult:
        raise NotImplementedError

    def verify_comment_publicly(self, task: TaskRecord) -> VisibilityResult:
        raise NotImplementedError


class DryRunBiliAdapter(BiliAdapter):
    """Safe default adapter: never touches Bilibili write APIs."""

    def send_task(self, task: TaskRecord) -> SendResult:
        fake_id = f"dry-{task.kind.lower()}-{task.id}"
        return SendResult(ok=True, remote_id=fake_id)

    def verify_comment_publicly(self, task: TaskRecord) -> VisibilityResult:
        # Demo marker: if text contains [SIM_SHADOWBAN], simulate a hidden comment so users can test the breaker.
        if "[SIM_SHADOWBAN]" in task.final_text:
            return VisibilityResult(checked=True, visible=False, detail="模拟匿名回查：仅自己可见")
        return VisibilityResult(checked=True, visible=True, detail="模拟匿名回查：公开列表可见")


class BiliCliAdapter(BiliAdapter):
    """
    Real execution adapter delegating to a configured CLI (e.g. `bili-cli` / `bili-agent`).
    Subcommand arguments are read from config.json `bili_cli.*_command` templates so nothing is hardcoded blindly.
    Supported template placeholders: {binary}, {bvid}, {oid}, {rpid}, {text}
    """

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    def _select_template(self, kind: str) -> list[str]:
        if kind == "REPLY":
            return self.cfg.bili_reply_command
        if kind == "COMMENT":
            return self.cfg.bili_comment_command
        if kind == "DYNAMIC":
            return self.cfg.bili_dynamic_command
        return []

    def send_task(self, task: TaskRecord) -> SendResult:
        tpl = self._select_template(task.kind)
        if not tpl:
            return SendResult(
                ok=False,
                error_code="UNCONFIGURED",
                error_msg=(
                    f"未在 config.json 配置 bili_cli.{task.kind.lower()}_command 模板；"
                    "请先运行 `bili --help` 确认子命令后填入。"
                ),
            )

        for field_name, val in (("bvid", task.bvid), ("oid", task.oid), ("rpid", task.rpid)):
            if val and not _SAFE_ID_RE.match(val):
                return SendResult(
                    ok=False,
                    error_code="INVALID_PARAM",
                    error_msg=f"字段 {field_name} 含非法字符，已阻止子进程调用: {val!r}",
                )
        if task.final_text.lstrip().startswith("-"):
            return SendResult(
                ok=False,
                error_code="INVALID_TEXT",
                error_msg="草稿正文不能以 `-` 开头（防止被 CLI 误解析为命令行选项）",
            )

        ctx = {
            "binary": self.cfg.bili_binary,
            "bvid": task.bvid,
            "oid": task.oid,
            "rpid": task.rpid,
            "text": task.final_text,
        }
        cmd = [part.format(**ctx) for part in tpl]
        env = dict(os.environ)
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy", *_SECRET_ENV_KEYS):
            env.pop(k, None)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60, check=False)
        except Exception as exc:
            return SendResult(ok=False, error_code="EXEC_ERROR", error_msg=str(exc))

        raw_out = (proc.stdout or "").strip()
        raw_err = (proc.stderr or "").strip()
        combined = f"{raw_out} {raw_err}"

        # Detect common Bilibili risk-control / auth error codes to trip the circuit breaker immediately.
        for code in ("-352", "-101", "412"):
            if code in combined and proc.returncode != 0:
                return SendResult(
                    ok=False,
                    error_code=code,
                    error_msg=combined[:300],
                    risk_control=True,
                )

        if proc.returncode != 0:
            return SendResult(ok=False, error_code=str(proc.returncode), error_msg=combined[:300])

        remote_id = ""
        if raw_out:
            try:
                data: dict[str, Any] = json.loads(raw_out)
                if isinstance(data, dict):
                    code_val = data.get("code")
                    if code_val in (-352, -101, 412):
                        return SendResult(
                            ok=False,
                            error_code=str(code_val),
                            error_msg=str(data.get("message", combined))[:300],
                            risk_control=True,
                        )
                    remote_id = str(
                        data.get("rpid")
                        or data.get("dynamic_id")
                        or (data.get("data") or {}).get("rpid")
                        or (data.get("data") or {}).get("dynamic_id_str")
                        or ""
                    )
            except json.JSONDecodeError:
                pass
        return SendResult(ok=True, remote_id=remote_id or f"cli-{task.id}")

    def verify_comment_publicly(self, task: TaskRecord) -> VisibilityResult:
        """
        Anonymous (no Cookie!) read check against Bilibili's public video reply list.
        NOTE: Requires `oid` (numeric aid) and numeric `remote_id` (rpid).
        """
        if not task.oid or not task.remote_id.isdigit():
            return VisibilityResult(
                checked=False,
                visible=True,
                detail="缺少 oid 或数字 rpid，跳过自动匿名回查（请人工无痕核对）",
            )
        query = urllib.parse.urlencode({"type": 1, "oid": task.oid, "sort": 0, "ps": 20, "pn": 1})
        url = f"https://api.bilibili.com/x/v2/reply?{query}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return VisibilityResult(checked=False, visible=True, detail=f"匿名回查请求失败: {exc}")

        if payload.get("code") != 0:
            return VisibilityResult(
                checked=False,
                visible=True,
                detail=f"匿名回查接口返回非 0: code={payload.get('code')}",
            )

        replies = (payload.get("data") or {}).get("replies") or []
        target = task.remote_id
        for item in replies:
            if str(item.get("rpid")) == target:
                return VisibilityResult(checked=True, visible=True, detail="公开接口已找到该评论")
            for sub in item.get("replies") or []:
                if str(sub.get("rpid")) == target:
                    return VisibilityResult(checked=True, visible=True, detail="公开接口楼中楼已找到该评论")

        return VisibilityResult(checked=True, visible=False, detail="未登录公开列表前20条未见该 rpid（疑似吞评或已沉底）")


def build_adapter(cfg: AppConfig) -> BiliAdapter:
    return DryRunBiliAdapter() if cfg.dry_run else BiliCliAdapter(cfg)
