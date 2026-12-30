from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import AppConfig
from .guard import detect_prompt_injection, is_suspected_ai_bot_comment, sanitize_untrusted_text
from .pipeline import NoraPipeline


ALLOWED_READONLY_CMDS: frozenset[tuple[str, str]] = frozenset(
    {
        ("auth", "status"),
        ("user", "info"),
        ("user", "videos"),
        ("user", "following"),
        ("video", "info"),
        ("video", "chapters"),
        ("video", "summary"),
        ("video", "subtitle"),
        ("video", "frames"),
        ("comment", "list"),
        ("hot", "popular"),
        ("feed", "inbox"),
    }
)

DEMO_PLACEHOLDER_MIDS: frozenset[int] = frozenset({0, 1000001, 1000002})
_BVID_RE = re.compile(r"(BV1[0-9A-Za-z]{9})")


def extract_bvid(raw: str) -> str:
    m = _BVID_RE.search((raw or "").strip())
    if not m:
        raise ValueError(f"未识别到合法的 BV 号：{raw!r}")
    return m.group(1)


@dataclass
class BiliCallResult:
    ok: bool
    data: Any = None
    error_code: str = ""
    error_msg: str = ""
    risk_control: bool = False


class BiliReadOnlyCollector:
    """
    Strictly read-only Bilibili collector powered by `bili-cli` (`bili-agent`).
    - Hard-blocks any non-read subcommand via ALLOWED_READONLY_CMDS.
    - Forces domestic DIRECT egress (`NO_PROXY=*`) to avoid proxy IP drift / quota waste.
    - Halts immediately without retrying if Bilibili returns `risk_control` / `rate_limited`.
    """

    def __init__(self, cfg: AppConfig, runner=None) -> None:
        self.cfg = cfg
        self._runner = runner

    def resolve_binary(self) -> str:
        raw = self.cfg.bili_binary or "bili"
        found = shutil.which(raw)
        if found:
            return found
        fallback = Path.home() / ".local" / "bin" / "bili"
        if fallback.is_file():
            return str(fallback)
        return raw

    def run_readonly(self, group: str, action: str, *args: str, timeout: int = 30) -> BiliCallResult:
        if (group, action) not in ALLOWED_READONLY_CMDS:
            raise PermissionError(f"安全护栏拦截：只读采集器严禁调用非只读子命令 `bili {group} {action}`")

        if self._runner is not None:
            return self._runner(group, action, *args)

        binary = self.resolve_binary()
        env = dict(os.environ)
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"
        for k in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
            "LLM_API_KEY",
            "OPENAI_API_KEY",
            "GEMINI_API_KEY",
            "DEEPSEEK_API_KEY",
            "ANTHROPIC_API_KEY",
        ):
            env.pop(k, None)

        cmd = [binary, "--compact", group, action, *[str(a) for a in args]]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout, check=False)
        except FileNotFoundError:
            return BiliCallResult(ok=False, error_code="binary_missing", error_msg=f"未找到 bili 可执行文件: {binary}")
        except Exception as exc:
            return BiliCallResult(ok=False, error_code="exec_error", error_msg=str(exc))

        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if not out:
            return BiliCallResult(ok=False, error_code=f"exit_{proc.returncode}", error_msg=err[:300] or "空输出")

        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return BiliCallResult(ok=False, error_code="invalid_json", error_msg=out[:300])

        if payload.get("ok"):
            return BiliCallResult(ok=True, data=payload.get("data"))

        err_obj = payload.get("error") or {}
        code = str(err_obj.get("code") or f"exit_{proc.returncode}")
        msg = str(err_obj.get("message") or err or out)[:300]
        is_rc = code in {"risk_control", "captcha_required", "rate_limited"} or any(
            x in msg for x in ("-352", "412")
        )
        return BiliCallResult(ok=False, error_code=code, error_msg=msg, risk_control=is_rc)

    def probe_cli_status(self) -> dict[str, Any]:
        binary = self.resolve_binary()
        exists = Path(binary).is_file() or shutil.which(binary) is not None
        if not exists:
            return {"installed": False, "logged_in": False, "account": "", "mode": "未安装 bili-cli"}
        st = self.run_readonly("auth", "status", timeout=8)
        if st.ok and isinstance(st.data, dict):
            logged = bool(st.data.get("logged_in", True))
            user = st.data.get("user") or st.data
            uname = str(user.get("name") or user.get("uname") or user.get("mid") or "") if isinstance(user, dict) else ""
            if logged:
                return {"installed": True, "logged_in": True, "account": uname, "mode": f"已登录 ({uname or '账号就绪'})"}
        return {"installed": True, "logged_in": False, "account": "", "mode": "纯匿名只读模式 (零 Cookie 风控)"}

    def fetch_following_list(self, limit: int = 100) -> dict[str, Any]:
        st = self.probe_cli_status()
        if not st.get("logged_in"):
            return {
                "ok": False,
                "error": "当前未登录 B 站账号，无法只读拉取关注列表；请先扫码绑定或手动输入 UP 主 MID。",
            }
        res = self.run_readonly("user", "following")
        if not res.ok or not isinstance(res.data, dict):
            return {"ok": False, "error": f"{res.error_code}: {res.error_msg}", "risk_control": res.risk_control}
        raw_items = res.data.get("items") or []
        items: list[dict[str, Any]] = []
        for it in raw_items[: max(1, min(int(limit), 200))]:
            if not isinstance(it, dict):
                continue
            try:
                mid = int(it.get("mid") or 0)
            except (TypeError, ValueError):
                continue
            if mid <= 0:
                continue
            items.append(
                {
                    "mid": mid,
                    "name": sanitize_untrusted_text(str(it.get("name") or ""), max_len=40),
                    "sign": sanitize_untrusted_text(str(it.get("sign") or ""), max_len=80),
                }
            )
        return {"ok": True, "items": items, "total": len(items)}

    def _fetch_video_summary(self, bvid: str) -> tuple[str, BiliCallResult]:
        res = self.run_readonly("video", "summary", bvid)
        if not res.ok or not isinstance(res.data, dict):
            return "", res
        raw_summary = sanitize_untrusted_text(str(res.data.get("summary") or ""), max_len=300)
        if raw_summary and detect_prompt_injection(raw_summary):
            raw_summary = ""
        outline_titles: list[str] = []
        for seg in (res.data.get("outline") or [])[:5]:
            if not isinstance(seg, dict):
                continue
            t = sanitize_untrusted_text(str(seg.get("title") or ""), max_len=40)
            if t and not detect_prompt_injection(t):
                outline_titles.append(t)
        parts: list[str] = []
        if raw_summary:
            parts.append(raw_summary)
        if outline_titles:
            parts.append("提纲：" + " / ".join(outline_titles))
        return sanitize_untrusted_text("；".join(parts), max_len=360), res

    def _fetch_video_subtitle(self, bvid: str) -> tuple[str, BiliCallResult]:
        res = self.run_readonly("video", "subtitle", bvid, "--text")
        if not res.ok or not isinstance(res.data, dict):
            return "", res
        raw_text = str(res.data.get("text") or "")
        if not raw_text:
            items = res.data.get("items") or []
            raw_text = "\n".join(str(i.get("content") or "") for i in items if isinstance(i, dict))
        safe_lines: list[str] = []
        total_len = 0
        for line in raw_text.splitlines():
            clean = sanitize_untrusted_text(line, max_len=120)
            if not clean or detect_prompt_injection(clean):
                continue
            safe_lines.append(clean)
            total_len += len(clean) + 1
            if total_len >= 420:
                break
        return sanitize_untrusted_text(" ".join(safe_lines), max_len=420), res

    def _fetch_frame_sheet(self, bvid: str) -> tuple[Path | None, BiliCallResult]:
        if not self.cfg.enable_frame_preview:
            return None, BiliCallResult(ok=False, error_code="disabled")
        safe_bvid = extract_bvid(bvid)
        count = max(2, min(int(self.cfg.frame_count), 12))
        work_dir = Path(tempfile.mkdtemp(prefix=f"bili-bot-frames-{safe_bvid}-"))
        res = self.run_readonly(
            "video", "frames", safe_bvid, "-n", str(count), "--quality", "preview", "--out", str(work_dir)
        )
        if not res.ok or not isinstance(res.data, dict):
            shutil.rmtree(work_dir, ignore_errors=True)
            return None, res
        sheet_raw = str(res.data.get("sheet") or "").strip()
        sheet_src = Path(sheet_raw) if sheet_raw else (work_dir / "sheet.jpg")
        if not sheet_src.is_file():
            shutil.rmtree(work_dir, ignore_errors=True)
            return None, BiliCallResult(ok=False, error_code="no_sheet")

        # Keep only the single overview sheet in an ephemeral temp file and delete individual frames immediately.
        fd, tmp_jpg = tempfile.mkstemp(prefix=f"bili-bot-frames-{safe_bvid}-", suffix=".jpg")
        os.close(fd)
        sheet_dst = Path(tmp_jpg)
        try:
            shutil.copy2(sheet_src, sheet_dst)
            os.chmod(sheet_dst, 0o600)
        except Exception:
            sheet_dst.unlink(missing_ok=True)
            return None, BiliCallResult(ok=False, error_code="copy_error")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return sheet_dst, res

    def build_video_candidate(self, bvid: str, source_type: str = "whitelist_mid_video") -> tuple[dict[str, Any] | None, BiliCallResult]:
        info_res = self.run_readonly("video", "info", bvid)
        if not info_res.ok or not isinstance(info_res.data, dict):
            return None, info_res

        v = info_res.data
        owner = v.get("owner") or v.get("author") or {}
        mid = int(owner.get("mid") or v.get("mid") or 0)
        up_name = str(owner.get("name") or "").strip()
        aid = str(v.get("aid") or "")
        title = str(v.get("title") or "").strip()
        desc = sanitize_untrusted_text(str(v.get("desc") or ""), max_len=180)
        if desc and detect_prompt_injection(desc):
            desc = ""

        # Step 1: Try official Bilibili AI summary, else fall back to subtitle text.
        summary_text, sum_res = self._fetch_video_summary(bvid)
        if sum_res.risk_control:
            return None, sum_res
        subtitle_text = ""
        if not summary_text:
            subtitle_text, sub_res = self._fetch_video_subtitle(bvid)
            if sub_res.risk_control:
                return None, sub_res

        # Step 2: Fetch top comments (filtered against ads/URLs/prompt injection).
        hot_snippets: list[str] = []
        cmt_res = self.run_readonly("comment", "list", bvid, "--page", "1")
        if cmt_res.risk_control:
            return None, cmt_res
        if cmt_res.ok and isinstance(cmt_res.data, dict):
            raw_cmts = (cmt_res.data.get("pinned") or [])[:1] + (
                cmt_res.data.get("items") or cmt_res.data.get("replies") or []
            )[:3]
            for c in raw_cmts[:3]:
                if not isinstance(c, dict):
                    continue
                txt = sanitize_untrusted_text(str(c.get("content") or ""), max_len=80)
                # Skip ad/url-heavy, prompt-injected, or suspected AI-bot comments to avoid echo loops.
                if (
                    txt
                    and "http" not in txt.lower()
                    and "邀请码" not in txt
                    and not detect_prompt_injection(txt)
                    and not is_suspected_ai_bot_comment(txt)
                ):
                    hot_snippets.append(txt[:60])

        # Step 3: When text context is still sparse, grab a lightweight preview storyboard sheet.
        frame_sheet_path: Path | None = None
        if not summary_text and not subtitle_text and len(desc) < 80 and self.cfg.enable_frame_preview:
            frame_sheet_path, fr_res = self._fetch_frame_sheet(bvid)
            if fr_res.risk_control:
                if frame_sheet_path:
                    frame_sheet_path.unlink(missing_ok=True)
                return None, fr_res

        parts = [f"视频标题：《{title}》"]
        if up_name:
            parts.append(f"UP主：{up_name}")
        if desc and len(set(desc)) > 3:
            parts.append(f"简介：{desc}")
        if summary_text:
            parts.append(f"AI总结：{summary_text}")
        if subtitle_text:
            parts.append(f"字幕摘录：{subtitle_text}")
        if frame_sheet_path:
            parts.append("画面信息：已附稀疏缩略图总览 ./sheet.jpg")
        if hot_snippets:
            parts.append("评论区氛围：" + " / ".join(hot_snippets))

        candidate: dict[str, Any] = {
            "source_type": source_type,
            "source_mid": mid,
            "source_name": up_name,
            "bvid": str(v.get("bvid") or bvid),
            "oid": aid,
            "rpid": "",
            "parent_text": "",
            "context_summary": "；".join(parts),
        }
        if frame_sheet_path is not None:
            candidate["_frame_sheet_path"] = str(frame_sheet_path)
        return candidate, BiliCallResult(ok=True, data=candidate)

    def collect_bvid(self, pipeline: NoraPipeline, raw_bvid: str) -> dict[str, Any]:
        bvid = extract_bvid(raw_bvid)
        cand, res = self.build_video_candidate(bvid, source_type="manual_bvid_preview")
        if not cand:
            if res.risk_control:
                pipeline.db.log_event("COLLECT_RISK_HOLD", f"只读采集 {bvid} 触发风控退避：{res.error_msg}", level="WARN")
            return {"ok": False, "error": f"{res.error_code}: {res.error_msg}", "risk_control": res.risk_control}
        stats = pipeline.ingest_items([cand])
        pipeline.db.log_event("COLLECT_BVID", f"只读采集单视频 {bvid}（{cand['source_name']}）：入队 {stats['enqueued']} / 跳过 {stats['skipped']} / 拦截 {stats['blocked']} / 重复 {stats['duplicate']}")
        return {"ok": True, "mode": "bvid", "bvid": bvid, "title": cand["context_summary"].split("；")[0], "stats": stats}

    def collect_whitelist(self, pipeline: NoraPipeline, per_mid: int = 2) -> dict[str, Any]:
        real_mids = sorted(m for m in self.cfg.allowed_mids if m not in DEMO_PLACEHOLDER_MIDS)
        if not real_mids:
            return {
                "ok": False,
                "error": "config.json 的 whitelist.allowed_mids 目前仍为示例占位号 (1000001/1000002)；可先用「输入 BV 号只读试采」，或在 config.json 填入真实关注 UP 主的 MID。",
            }

        existing_bvids = {
            t.bvid for t in pipeline.db.list_tasks(limit=300) if t.bvid
        }
        candidates: list[dict[str, Any]] = []
        errors: list[str] = []

        per_mid = max(1, min(int(per_mid), 5))
        for mid in real_mids:
            u_res = self.run_readonly("user", "videos", str(mid), "--size", str(per_mid))
            if not u_res.ok:
                errors.append(f"MID {mid}: {u_res.error_code} ({u_res.error_msg})")
                if u_res.risk_control:
                    pipeline.db.log_event("COLLECT_RISK_HOLD", f"采集白名单 MID {mid} 触发风控暂停：{u_res.error_msg}", level="WARN")
                    break
                continue
            items = (u_res.data or {}).get("items") or []
            for it in items[:per_mid]:
                bv = str(it.get("bvid") or "").strip()
                if not bv or bv in existing_bvids:
                    continue
                cand, v_res = self.build_video_candidate(bv, source_type="whitelist_mid_video")
                if cand:
                    candidates.append(cand)
                    existing_bvids.add(bv)
                elif v_res.risk_control:
                    errors.append(f"{bv}: {v_res.error_msg}")
                    pipeline.db.log_event("COLLECT_RISK_HOLD", f"采集视频 {bv} 触发风控暂停：{v_res.error_msg}", level="WARN")
                    break

        stats = pipeline.ingest_items(candidates) if candidates else {"enqueued": 0, "skipped": 0, "blocked": 0, "duplicate": 0}
        pipeline.db.log_event(
            "COLLECT_WHITELIST",
            f"只读巡检 {len(real_mids)} 个白名单 UP：新增候选 {len(candidates)} 条，待审 {stats['enqueued']} 条",
        )
        return {"ok": True, "mode": "whitelist", "checked_mids": real_mids, "fetched": len(candidates), "stats": stats, "errors": errors}

    def collect_inbox(self, pipeline: NoraPipeline, limit: int = 5) -> dict[str, Any]:
        st = self.probe_cli_status()
        if not st.get("logged_in"):
            return {
                "ok": False,
                "error": "当前处于未登录纯匿名养号模式（零 Cookie 风控），收件箱需待小号养号完成后运行 `bili auth login` 扫码开启。",
            }

        limit = max(1, min(int(limit), 15))
        res = self.run_readonly("feed", "inbox", "--limit", str(limit))
        if not res.ok or not isinstance(res.data, dict):
            return {"ok": False, "error": f"{res.error_code}: {res.error_msg}", "risk_control": res.risk_control}

        candidates: list[dict[str, Any]] = []
        for src_key, src_type in (("replies", "own_video_reply"), ("mentions", "mention")):
            for item in res.data.get(src_key) or []:
                if not isinstance(item, dict):
                    continue
                user = item.get("user") or item.get("author") or {}
                bvid = str(item.get("bvid") or (item.get("target") or {}).get("bvid") or "")
                oid = str(item.get("oid") or (item.get("target") or {}).get("oid") or "")
                rpid = str(item.get("rpid") or item.get("id") or "")
                text = str(item.get("content") or item.get("text") or "").strip()
                title = str(item.get("title") or (item.get("target") or {}).get("title") or "收件箱互动").strip()
                if not text:
                    continue
                candidates.append(
                    {
                        "source_type": src_type,
                        "source_mid": int(self.cfg.own_mid if src_type == "own_video_reply" else (user.get("mid") or 0)),
                        "source_name": str(user.get("name") or "B站观众"),
                        "bvid": bvid,
                        "oid": oid,
                        "rpid": rpid,
                        "parent_text": text,
                        "context_summary": f"来自《{title}》的观众互动",
                    }
                )

        stats = pipeline.ingest_items(candidates) if candidates else {"enqueued": 0, "skipped": 0, "blocked": 0, "duplicate": 0}
        pipeline.db.log_event("COLLECT_INBOX", f"只读拉取收件箱：候选 {len(candidates)} 条，入队 {stats['enqueued']} 条")
        return {"ok": True, "mode": "inbox", "fetched": len(candidates), "stats": stats}
