from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PERSONA_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ALLOWED_IMAGE_EXTS: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

DEFAULT_THEME: dict[str, str] = {
    "bg": "#eef7f4",
    "accent": "#89cfc0",
    "accent_soft": "#d9f1eb",
    "ink": "#3c262d",
}


def validate_persona_id(raw: str, *, allow_template: bool = False) -> str:
    pid = str(raw or "").strip()
    if allow_template and pid == "_template":
        return pid
    if not PERSONA_ID_RE.match(pid):
        raise ValueError(
            f"非法角色 ID：{raw!r}（仅允许小写字母、数字、下划线或连字符，长度 1–32，且以字母或数字开头）"
        )
    return pid


def _safe_theme(raw: Any) -> dict[str, str]:
    theme = dict(DEFAULT_THEME)
    if isinstance(raw, dict):
        for k in DEFAULT_THEME:
            val = str(raw.get(k) or "").strip()
            if HEX_COLOR_RE.match(val):
                theme[k] = val
    return theme


def _resolve_child_safe(base_dir: Path, raw_rel: str) -> Path | None:
    rel = str(raw_rel or "").strip()
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return None
    base_resolved = base_dir.resolve()
    target = (base_resolved / p).resolve()
    try:
        if not target.is_relative_to(base_resolved):
            return None
    except ValueError:
        return None
    return target


@dataclass
class PersonaProfile:
    id: str
    display_name: str
    short_name: str
    tagline: str = ""
    nickname_candidates: list[str] = field(default_factory=list)
    bio: str = ""
    ai_disclosure_reply: str = "对呀，我是协助运营这个账号的 AI 助手，偶尔会看岔眼，有说错的地方请轻拍～"
    generic_reply_template: str = "收到啦～关于「{excerpt}」我先记下来，运营者稍后也会来看的。"
    dynamic_draft_prefix: str = "今天逛 B 站记了个小笔记：{excerpt}"
    soul_path: Path | None = None
    avatar_path: Path | None = None
    avatar_download_name: str = "avatar.jpg"
    avatar_crop_tip: str = "建议上传 1:1 正方图，主体居中偏上以便适配 B 站圆形头像裁剪。"
    stickers_dir: Path | None = None
    theme: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_THEME))
    demo_candidates: list[dict[str, Any]] = field(default_factory=list)
    root_dir: Path | None = None
    is_legacy: bool = False
    is_custom: bool = False

    def read_soul_text(self) -> str:
        if self.soul_path is not None and self.soul_path.is_file():
            return self.soul_path.read_text(encoding="utf-8-sig")
        return f"你是 B 站账号「{self.display_name}」的克制型 AI 助手，只输出合法 JSON。"

    def list_stickers(self) -> list[dict[str, Any]]:
        if self.stickers_dir is None or not self.stickers_dir.is_dir():
            return []
        base = self.stickers_dir.resolve()
        items: list[dict[str, Any]] = []
        for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file():
                continue
            ext = entry.suffix.lower()
            if ext not in ALLOWED_IMAGE_EXTS:
                continue
            try:
                resolved = entry.resolve()
                if not resolved.is_relative_to(base):
                    continue
            except ValueError:
                continue
            items.append(
                {
                    "name": entry.name,
                    "url": f"/stickers/{entry.name}",
                    "size_bytes": entry.stat().st_size,
                }
            )
        return items

    def safe_sticker_path(self, filename: str) -> tuple[Path, str] | None:
        if self.stickers_dir is None or not self.stickers_dir.is_dir():
            return None
        name = str(filename or "").strip()
        if not name or "/" in name or "\\" in name or name.startswith("."):
            return None
        ext = Path(name).suffix.lower()
        mime = ALLOWED_IMAGE_EXTS.get(ext)
        if not mime:
            return None
        target = _resolve_child_safe(self.stickers_dir, name)
        if target is None or not target.is_file():
            return None
        return target, mime

    def avatar_mime(self) -> str:
        if self.avatar_path is None:
            return "image/jpeg"
        return ALLOWED_IMAGE_EXTS.get(self.avatar_path.suffix.lower(), "image/jpeg")

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "short_name": self.short_name,
            "tagline": self.tagline,
            "nickname_candidates": list(self.nickname_candidates),
            "bio": self.bio,
            "avatar_url": "/api/persona/avatar" if (self.avatar_path and self.avatar_path.is_file()) else "",
            "avatar_download_name": self.avatar_download_name,
            "avatar_crop_tip": self.avatar_crop_tip,
            "stickers": self.list_stickers(),
            "theme": dict(self.theme),
            "is_legacy": self.is_legacy,
            "is_custom": self.is_custom,
            "has_soul": bool(self.soul_path and self.soul_path.is_file()),
        }


def read_composed_system_prompt(persona: PersonaProfile, core_safety_path: Path | None = None) -> str:
    """Compose non-negotiable core safety rules with the active persona's SOUL.md."""
    parts: list[str] = []
    if core_safety_path is not None and core_safety_path.is_file():
        safety_text = core_safety_path.read_text(encoding="utf-8-sig").strip()
        if safety_text:
            parts.append(safety_text)
    soul_text = persona.read_soul_text().strip()
    if soul_text:
        parts.append(soul_text)
    return "\n\n---\n\n".join(parts)


def load_persona_dir(persona_dir: Path, *, is_custom: bool = False) -> PersonaProfile:
    root = persona_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"角色目录不存在：{root}")

    meta_path = root / "persona.json"
    raw: dict[str, Any] = {}
    if meta_path.is_file():
        parsed = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        if not isinstance(parsed, dict):
            raise ValueError(f"persona.json 必须是 JSON 对象：{meta_path}")
        raw = parsed

    pid_raw = str(raw.get("id") or root.name)
    pid = validate_persona_id(pid_raw, allow_template=(root.name == "_template"))
    display_name = str(raw.get("display_name") or pid).strip()[:60]
    short_name = str(raw.get("short_name") or display_name).strip()[:24]

    soul_rel = str(raw.get("soul_file") or "SOUL.md")
    soul_path = _resolve_child_safe(root, soul_rel)

    avatar_rel = str(raw.get("avatar_file") or "avatar.jpg")
    avatar_path = _resolve_child_safe(root, avatar_rel)
    if avatar_path is None or not avatar_path.is_file():
        avatar_path = None
        for fallback_name in ("avatar.jpg", "avatar.png", "avatar.webp", "avatar.jpeg"):
            cand = root / fallback_name
            if cand.is_file():
                avatar_path = cand.resolve()
                break

    stickers_rel = str(raw.get("stickers_dir") or "stickers")
    stickers_dir = _resolve_child_safe(root, stickers_rel)
    if stickers_dir is not None and not stickers_dir.is_dir():
        stickers_dir = None

    raw_nicks = raw.get("nickname_candidates") or []
    nicks = [str(n).strip()[:40] for n in raw_nicks if str(n).strip()][:8]
    raw_demo = raw.get("demo_candidates") or []
    demo_candidates = [item for item in raw_demo if isinstance(item, dict)]

    dl_name = str(raw.get("avatar_download_name") or (avatar_path.name if avatar_path else f"avatar_{pid}.jpg")).strip()
    dl_name = Path(dl_name).name or f"avatar_{pid}.jpg"

    return PersonaProfile(
        id=pid,
        display_name=display_name,
        short_name=short_name,
        tagline=str(raw.get("tagline") or "").strip()[:120],
        nickname_candidates=nicks,
        bio=str(raw.get("bio") or "").strip()[:240],
        ai_disclosure_reply=str(
            raw.get("ai_disclosure_reply")
            or f"对呀，我是协助运营「{display_name}」的 AI 助手，偶尔会看岔眼，有说错的地方请轻拍～"
        ).strip()[:200],
        generic_reply_template=str(
            raw.get("generic_reply_template") or "收到啦～关于「{excerpt}」我先记下来，运营者稍后也会来看的。"
        ).strip()[:200],
        dynamic_draft_prefix=str(raw.get("dynamic_draft_prefix") or "今天逛 B 站记了个小笔记：{excerpt}").strip()[:120],
        soul_path=soul_path if (soul_path and soul_path.is_file()) else None,
        avatar_path=avatar_path,
        avatar_download_name=dl_name,
        avatar_crop_tip=str(
            raw.get("avatar_crop_tip") or "建议上传 1:1 清晰正方图，主体居中偏上以便适配 B 站圆形头像裁剪。"
        ).strip()[:200],
        stickers_dir=stickers_dir,
        theme=_safe_theme(raw.get("theme")),
        demo_candidates=demo_candidates,
        root_dir=root,
        is_legacy=False,
        is_custom=is_custom,
    )


def make_legacy_persona(soul_path: Path, repo_dir: Path | None = None) -> PersonaProfile:
    """Fallback profile when an old config.json only specifies `soul_path`."""
    resolved_soul = soul_path.resolve()
    avatar_path = None
    if repo_dir is not None:
        for cand in (
            repo_dir / "personas" / "nora" / "avatar.jpg",
            repo_dir / "avatar_nora_cream_hug_sheep.jpg",
        ):
            if cand.is_file():
                avatar_path = cand.resolve()
                break
    return PersonaProfile(
        id="legacy",
        display_name="B站 AI 托管助手",
        short_name="助手",
        tagline="兼容模式（来自旧版 soul_path 配置）",
        bio="本号由 AI 托管实验测试中，发言翻车请轻拍，重要私信运营者会亲看。",
        soul_path=resolved_soul if resolved_soul.is_file() else None,
        avatar_path=avatar_path,
        avatar_download_name=avatar_path.name if avatar_path else "avatar.jpg",
        root_dir=resolved_soul.parent,
        is_legacy=True,
        is_custom=True,
    )


def discover_personas(search_dirs: list[Path], builtin_dir: Path | None = None) -> list[dict[str, Any]]:
    builtin_resolved = builtin_dir.resolve() if builtin_dir else None
    seen: set[str] = set()
    results: list[dict[str, Any]] = []
    for d in search_dirs:
        if not d.is_dir():
            continue
        d_resolved = d.resolve()
        is_custom_dir = builtin_resolved is None or d_resolved != builtin_resolved
        for child in sorted(d_resolved.iterdir(), key=lambda p: p.name.lower()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if child.name == "_template":
                continue
            if not ((child / "persona.json").is_file() or (child / "SOUL.md").is_file()):
                continue
            try:
                p = load_persona_dir(child, is_custom=is_custom_dir)
            except Exception:
                continue
            if p.id in seen:
                continue
            seen.add(p.id)
            results.append(
                {
                    "id": p.id,
                    "display_name": p.display_name,
                    "short_name": p.short_name,
                    "tagline": p.tagline,
                    "is_custom": p.is_custom,
                    "has_avatar": p.avatar_path is not None,
                    "path": str(child),
                }
            )
    return results


def resolve_persona(
    *,
    persona_id: str | None,
    persona_dir_override: Path | None,
    legacy_soul_path: Path | None,
    search_dirs: list[Path],
    builtin_dir: Path | None = None,
) -> PersonaProfile:
    builtin_resolved = builtin_dir.resolve() if builtin_dir else None

    if persona_dir_override is not None:
        resolved = persona_dir_override.resolve()
        is_custom = builtin_resolved is None or not resolved.is_relative_to(builtin_resolved)
        return load_persona_dir(resolved, is_custom=is_custom)

    if persona_id:
        pid = validate_persona_id(persona_id)
        for base in search_dirs:
            if not base.is_dir():
                continue
            base_resolved = base.resolve()
            cand = (base_resolved / pid).resolve()
            try:
                if not cand.is_relative_to(base_resolved):
                    continue
            except ValueError:
                continue
            if cand.is_dir() and ((cand / "persona.json").is_file() or (cand / "SOUL.md").is_file()):
                is_custom = builtin_resolved is None or base_resolved != builtin_resolved
                return load_persona_dir(cand, is_custom=is_custom)
        searched = ", ".join(str(d) for d in search_dirs)
        raise FileNotFoundError(f"未找到角色包 `{pid}`（已搜索：{searched}）")

    if legacy_soul_path is not None and legacy_soul_path.is_file():
        return make_legacy_persona(legacy_soul_path, repo_dir=builtin_resolved.parent if builtin_resolved else None)

    if builtin_resolved is not None and (builtin_resolved / "nora").is_dir():
        return load_persona_dir(builtin_resolved / "nora", is_custom=False)

    raise FileNotFoundError("未找到任何可用角色包，请设置 PERSONA 或 PERSONA_DIR")


def find_persona_source_dir(name: str, search_dirs: list[Path], builtin_dir: Path | None = None) -> Path:
    pid = validate_persona_id(name, allow_template=True)
    candidates = list(search_dirs)
    if builtin_dir is not None and builtin_dir not in candidates:
        candidates.append(builtin_dir)
    for base in candidates:
        if not base.is_dir():
            continue
        base_resolved = base.resolve()
        cand = (base_resolved / pid).resolve()
        try:
            if not cand.is_relative_to(base_resolved):
                continue
        except ValueError:
            continue
        if cand.is_dir():
            return cand
    raise FileNotFoundError(f"未找到来源模板或角色：{name}")


def init_persona(
    *,
    target_parent_dir: Path,
    persona_id: str,
    display_name: str,
    short_name: str = "",
    from_dir: Path,
) -> Path:
    pid = validate_persona_id(persona_id)
    name = str(display_name or "").strip()
    if not name:
        raise ValueError("角色显示名称（--name）不能为空")
    short = (str(short_name or "").strip() or name)[:24]

    parent_resolved = target_parent_dir.resolve()
    parent_resolved.mkdir(parents=True, exist_ok=True)
    dst = (parent_resolved / pid).resolve()
    if not dst.is_relative_to(parent_resolved):
        raise ValueError("非法目标目录")
    if dst.exists():
        raise FileExistsError(f"目标角色目录已存在：{dst}")

    src = from_dir.resolve()
    if not src.is_dir():
        raise FileNotFoundError(f"模板目录不存在：{src}")

    shutil.copytree(src, dst, symlinks=False, ignore_dangling_symlinks=True)

    meta_path = dst / "persona.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    old_display = str(meta.get("display_name") or "").strip()
    old_short = str(meta.get("short_name") or "").strip()

    meta["schema_version"] = 1
    meta["id"] = pid
    meta["display_name"] = name
    meta["short_name"] = short
    meta["nickname_candidates"] = [name]
    if meta.get("avatar_download_name", "").startswith("avatar_template"):
        meta["avatar_download_name"] = f"avatar_{pid}.jpg"
    meta["demo_candidates"] = []
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    soul_path = dst / str(meta.get("soul_file") or "SOUL.md")
    if soul_path.is_file():
        text = soul_path.read_text(encoding="utf-8-sig")
        if old_display:
            text = text.replace(old_display, name)
        if old_short and old_short != old_display:
            text = text.replace(old_short, short)
        text = text.replace("<你的角色id>", pid)
        soul_path.write_text(text, encoding="utf-8")

    return dst


def validate_persona_dir(persona_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    root = persona_dir.resolve()
    if not root.is_dir():
        return {"ok": False, "path": str(root), "errors": ["目录不存在"], "warnings": []}

    meta_path = root / "persona.json"
    if not meta_path.is_file():
        errors.append("缺少 persona.json")
    try:
        profile = load_persona_dir(root)
    except Exception as exc:
        return {"ok": False, "path": str(root), "errors": [str(exc)], "warnings": []}

    if profile.soul_path is None or not profile.soul_path.is_file():
        errors.append("缺少 SOUL.md（或 soul_file 路径越界/不存在）")
    else:
        soul_text = profile.soul_path.read_text(encoding="utf-8-sig").strip()
        if len(soul_text) < 40:
            warnings.append("SOUL.md 内容偏短（<40 字），建议补充性格与 Few-Shot 示例")
        if "你的角色全称" in soul_text or "替换成符合你角色语气" in soul_text:
            warnings.append("SOUL.md 仍含模板占位文字，上线前请替换为真实人设")

    if profile.avatar_path is None:
        warnings.append("未找到头像文件（avatar.jpg / .png / .webp），审核台将不显示头像")
    if not profile.bio:
        warnings.append("persona.json 的 bio 为空，建议补充透明 AI 身份签名")
    if "你的角色全称" in profile.display_name:
        warnings.append("persona.json 的 display_name 仍为默认占位符")

    return {
        "ok": not errors,
        "id": profile.id,
        "display_name": profile.display_name,
        "path": str(root),
        "has_avatar": profile.avatar_path is not None,
        "sticker_count": len(profile.list_stickers()),
        "errors": errors,
        "warnings": warnings,
    }
