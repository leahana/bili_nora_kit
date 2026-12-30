from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .persona import (
    PersonaProfile,
    read_composed_system_prompt,
    resolve_persona,
)


ROOT_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = ROOT_DIR.parent
BUILTIN_PERSONAS_DIR = REPO_DIR / "personas"
DEFAULT_CORE_SAFETY_PATH = REPO_DIR / "prompts" / "core_safety.md"


def load_dotenv(path: Path) -> None:
    """Minimal .env loader (strips Windows UTF-8 BOM and does not overwrite existing env vars)."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_mids_env(raw: str) -> set[int]:
    mids: set[int] = set()
    for token in raw.replace(";", ",").replace(" ", ",").split(","):
        s = token.strip()
        if not s:
            continue
        if s.isdigit() and int(s) > 0:
            mids.add(int(s))
    return mids


@dataclass
class AppConfig:
    dry_run: bool = True
    persona: PersonaProfile = field(
        default_factory=lambda: PersonaProfile(
            id="nora",
            display_name="在放电子羊的诺儿菈",
            short_name="诺儿菈",
            soul_path=(BUILTIN_PERSONAS_DIR / "nora" / "SOUL.md").resolve(),
            avatar_path=(BUILTIN_PERSONAS_DIR / "nora" / "avatar.jpg").resolve(),
            stickers_dir=(BUILTIN_PERSONAS_DIR / "nora" / "stickers").resolve(),
            root_dir=(BUILTIN_PERSONAS_DIR / "nora").resolve(),
        )
    )
    soul_path: Path = field(default_factory=lambda: (BUILTIN_PERSONAS_DIR / "nora" / "SOUL.md").resolve())
    core_safety_path: Path = field(default_factory=lambda: DEFAULT_CORE_SAFETY_PATH.resolve())
    data_dir: Path = field(default_factory=lambda: (ROOT_DIR / "data").resolve())
    personas_dirs: list[Path] = field(default_factory=lambda: [BUILTIN_PERSONAS_DIR.resolve()])
    db_path: Path = field(default_factory=lambda: (ROOT_DIR / "data" / "nora_queue.db").resolve())
    host: str = "127.0.0.1"
    port: int = 8791

    own_mid: int = 0
    allowed_mids: set[int] = field(default_factory=set)
    whitelist_env_locked: bool = False
    allowed_source_types: set[str] = field(
        default_factory=lambda: {
            "own_video_reply",
            "mention",
            "whitelist_mid_video",
            "scheduled_dynamic",
            "manual_bvid_preview",
        }
    )

    comment_per_hour: int = 3
    comment_per_day: int = 8
    dynamic_per_day: int = 2
    jitter_seconds_min: float = 8.0
    jitter_seconds_max: float = 25.0

    max_chars_comment: int = 80
    max_chars_dynamic: int = 220
    dedup_window: int = 30
    dedup_jaccard_threshold: float = 0.65
    shadowban_check_delay_seconds: int = 90
    shadowban_trip_count: int = 2
    circuit_base_cooldown_minutes: int = 60
    banned_keywords: list[str] = field(default_factory=list)
    ai_cliche_phrases: list[str] = field(default_factory=list)

    llm_provider: str = "openai_compatible"  # openai_compatible | agy_cli | mock
    agy_binary: str = "agy"
    agy_model: str = "gemini-helium-high"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: int = 60
    llm_temperature: float = 0.6
    llm_allow_empty_key: bool = False
    llm_response_format: str = "none"  # none | json_object

    bili_binary: str = "bili"
    bili_reply_command: list[str] = field(default_factory=list)
    bili_comment_command: list[str] = field(default_factory=list)
    bili_dynamic_command: list[str] = field(default_factory=list)
    enable_frame_preview: bool = True
    frame_count: int = 6
    enable_diff_memory: bool = True
    diff_memory_limit: int = 3

    @property
    def persona_id(self) -> str:
        return self.persona.id

    def read_soul_prompt(self) -> str:
        return read_composed_system_prompt(self.persona, self.core_safety_path)


def _resolve_path(base: Path, raw: str) -> Path:
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (base / p).resolve()


ALLOWED_AGY_MODELS: tuple[str, ...] = (
    "gemini-helium-high",
    "gemini-helium-medium",
    "gemini-helium-low",
    "gemini-carbon-high",
    "gemini-neon-high",
)


def default_data_dir() -> Path:
    env_data = os.environ.get("DATA_DIR", "").strip()
    if env_data:
        return Path(env_data).resolve()
    return (ROOT_DIR / "data").resolve()


def active_config_path(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return config_path
    env_cfg = os.environ.get("CONFIG_PATH", "").strip()
    if env_cfg:
        p = Path(env_cfg).resolve()
        return p if p.is_file() else (ROOT_DIR / "config.example.json")
    env_data = os.environ.get("DATA_DIR", "").strip()
    if env_data:
        p = Path(env_data).resolve() / "config.json"
        return p if p.is_file() else (ROOT_DIR / "config.example.json")
    local = ROOT_DIR / "config.json"
    return local if local.is_file() else (ROOT_DIR / "config.example.json")


def writable_config_path(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return config_path
    env_cfg = os.environ.get("CONFIG_PATH", "").strip()
    if env_cfg:
        return Path(env_cfg).resolve()
    env_data = os.environ.get("DATA_DIR", "").strip()
    if env_data:
        return Path(env_data).resolve() / "config.json"
    return ROOT_DIR / "config.json"


def ensure_runtime_config(
    *,
    config_path: Path | None = None,
    persona: str | None = None,
    provider: str | None = None,
) -> tuple[Path, bool]:
    """Initialize config.json from config.example.json on first run without overwriting existing files."""
    target = writable_config_path(config_path)
    if target.is_file():
        return target, False

    raw: dict[str, Any] = json.loads((ROOT_DIR / "config.example.json").read_text(encoding="utf-8-sig"))
    if persona:
        raw["persona"] = persona.strip().lower()
    if provider and provider.strip().lower() in {"openai_compatible", "agy_cli", "mock"}:
        raw.setdefault("llm", {})["provider"] = provider.strip().lower()

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return target, True


def compute_persona_search_dirs(data_dir: Path) -> list[Path]:
    dirs: list[Path] = []
    env_dirs = os.environ.get("PERSONAS_DIR", "").strip()
    if env_dirs:
        for raw_d in env_dirs.split(os.pathsep):
            s = raw_d.strip()
            if s:
                dirs.append(Path(s).resolve())
    custom_data_personas = (data_dir / "personas").resolve()
    if custom_data_personas not in dirs:
        dirs.append(custom_data_personas)
    builtin_resolved = BUILTIN_PERSONAS_DIR.resolve()
    if builtin_resolved not in dirs:
        dirs.append(builtin_resolved)
    return dirs


def save_runtime_settings(
    cfg: AppConfig,
    *,
    config_path: Path | None = None,
    allowed_mids: list[int] | None = None,
    agy_model: str | None = None,
    enable_frame_preview: bool | None = None,
    frame_count: int | None = None,
    enable_diff_memory: bool | None = None,
) -> Path:
    """
    Safely persist non-privileged UI settings into config.json.
    Never modifies `dry_run`, `host`, `port`, `persona`, `bili_cli.*_command`, or secret env settings.
    """
    target = writable_config_path(config_path)
    base_src = target if target.is_file() else (ROOT_DIR / "config.example.json")
    raw: dict[str, Any] = json.loads(base_src.read_text(encoding="utf-8-sig"))

    wl = raw.setdefault("whitelist", {})
    if allowed_mids is not None:
        clean_mids = sorted({int(m) for m in allowed_mids if int(m) > 0})
        wl["allowed_mids"] = clean_mids
        cfg.allowed_mids = set(clean_mids)

    llm = raw.setdefault("llm", {})
    if agy_model is not None:
        model_s = str(agy_model).strip()
        if model_s not in ALLOWED_AGY_MODELS:
            raise ValueError(f"不支持的模型选项: {model_s}")
        llm["agy_model"] = model_s
        cfg.agy_model = model_s

    bili = raw.setdefault("bili_cli", {})
    if enable_frame_preview is not None:
        flag = bool(enable_frame_preview)
        bili["enable_frame_preview"] = flag
        cfg.enable_frame_preview = flag
    if frame_count is not None:
        cnt = max(2, min(int(frame_count), 12))
        bili["frame_count"] = cnt
        cfg.frame_count = cnt

    if enable_diff_memory is not None:
        sf = raw.setdefault("safety", {})
        flag = bool(enable_diff_memory)
        sf["enable_diff_memory"] = flag
        cfg.enable_diff_memory = flag

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return target


def load_config(config_path: Path | None = None) -> AppConfig:
    resolved_cfg_path = active_config_path(config_path)
    load_dotenv(resolved_cfg_path.parent / ".env")
    load_dotenv(ROOT_DIR / ".env")
    load_dotenv(REPO_DIR / ".env")

    raw: dict[str, Any] = json.loads(resolved_cfg_path.read_text(encoding="utf-8-sig"))
    base = resolved_cfg_path.parent
    wl = raw.get("whitelist", {})
    rl = raw.get("rate_limits", {})
    sf = raw.get("safety", {})
    llm = raw.get("llm", {})
    bili = raw.get("bili_cli", {})

    env_data_dir = os.environ.get("DATA_DIR", "").strip()
    if env_data_dir:
        data_dir = Path(env_data_dir).resolve()
    elif raw.get("data_dir"):
        data_dir = _resolve_path(base, str(raw["data_dir"]))
    else:
        data_dir = (ROOT_DIR / "data").resolve()

    search_dirs = compute_persona_search_dirs(data_dir)

    env_persona_dir = os.environ.get("PERSONA_DIR", "").strip()
    persona_dir_override = Path(env_persona_dir).resolve() if env_persona_dir else None
    env_persona_id = os.environ.get("PERSONA", "").strip()
    raw_persona_id = str(raw.get("persona") or "").strip()
    selected_persona_id = env_persona_id or raw_persona_id or None

    raw_soul = str(raw.get("soul_path") or "").strip()
    legacy_soul_path = _resolve_path(base, raw_soul) if raw_soul else None

    persona = resolve_persona(
        persona_id=selected_persona_id,
        persona_dir_override=persona_dir_override,
        legacy_soul_path=legacy_soul_path if not selected_persona_id else None,
        search_dirs=search_dirs,
        builtin_dir=BUILTIN_PERSONAS_DIR,
    )

    env_core_safety = os.environ.get("CORE_SAFETY_PATH", "").strip()
    core_safety_path = Path(env_core_safety).resolve() if env_core_safety else DEFAULT_CORE_SAFETY_PATH.resolve()

    env_db_path = os.environ.get("DB_PATH", "").strip()
    raw_db_path = str(raw.get("db_path") or "").strip()
    if env_db_path:
        db_path = _resolve_path(base, env_db_path)
    elif raw_db_path and raw_db_path.lower() != "auto":
        is_legacy_nora_db = raw_db_path.replace("\\", "/") in {"data/nora_queue.db", "nora_queue.db"}
        if (env_persona_id or env_persona_dir) and persona.id != "nora" and is_legacy_nora_db:
            db_path = (data_dir / f"{persona.id}_queue.db").resolve()
        else:
            db_path = _resolve_path(base, raw_db_path)
    elif persona.id == "nora" and (data_dir / "nora_queue.db").is_file():
        db_path = (data_dir / "nora_queue.db").resolve()
    else:
        db_path = (data_dir / f"{persona.id}_queue.db").resolve()

    host = os.environ.get("HOST", "").strip() or str(raw.get("host", "127.0.0.1"))
    raw_port = os.environ.get("PORT", "").strip()
    port = int(raw_port) if raw_port.isdigit() else int(raw.get("port", 8791))
    dry_run = _parse_bool_env("DRY_RUN", bool(raw.get("dry_run", True)))

    allowed_mids = {int(m) for m in wl.get("allowed_mids", [])}
    env_mids = os.environ.get("ALLOWED_MIDS", "").strip()
    whitelist_env_locked = bool(env_mids)
    if env_mids:
        allowed_mids = _parse_mids_env(env_mids)

    provider = os.environ.get(llm.get("provider_env", "LLM_PROVIDER"), llm.get("provider", "openai_compatible")).strip().lower()
    if provider not in {"agy_cli", "openai_compatible", "mock"}:
        provider = "openai_compatible"
    agy_binary = os.environ.get("AGY_BINARY", llm.get("agy_binary", "agy")).strip() or "agy"
    agy_model = os.environ.get("AGY_MODEL", llm.get("agy_model", "gemini-helium-high")).strip() or "gemini-helium-high"

    base_url = os.environ.get(llm.get("base_url_env", "LLM_BASE_URL"), str(llm.get("base_url", ""))).strip()
    api_key = os.environ.get(llm.get("api_key_env", "LLM_API_KEY"), "").strip()
    model = os.environ.get(llm.get("model_env", "LLM_MODEL"), str(llm.get("default_model", "deepseek-chat"))).strip()

    raw_timeout = os.environ.get("LLM_TIMEOUT_SECONDS", "").strip()
    timeout_sec = int(raw_timeout) if raw_timeout.isdigit() else int(llm.get("timeout_seconds", 60))

    raw_temp = os.environ.get("LLM_TEMPERATURE", "").strip()
    try:
        temperature = float(raw_temp) if raw_temp else float(llm.get("temperature", 0.6))
    except ValueError:
        temperature = 0.6
    temperature = max(0.0, min(temperature, 2.0))

    allow_empty_key = _parse_bool_env("LLM_ALLOW_EMPTY_KEY", bool(llm.get("allow_empty_key", False)))
    response_format = (
        os.environ.get("LLM_RESPONSE_FORMAT", str(llm.get("response_format", "none"))).strip().lower()
    )
    if response_format not in {"none", "json_object"}:
        response_format = "none"

    bili_binary = os.environ.get("BILI_BINARY", "").strip() or str(bili.get("binary", "bili"))

    return AppConfig(
        dry_run=dry_run,
        persona=persona,
        soul_path=persona.soul_path or (legacy_soul_path if legacy_soul_path else (BUILTIN_PERSONAS_DIR / "nora" / "SOUL.md").resolve()),
        core_safety_path=core_safety_path,
        data_dir=data_dir,
        personas_dirs=search_dirs,
        db_path=db_path,
        host=host,
        port=port,
        own_mid=int(wl.get("own_mid", 0)),
        allowed_mids=allowed_mids,
        whitelist_env_locked=whitelist_env_locked,
        allowed_source_types={str(s) for s in wl.get("allowed_source_types", [])} | {"manual_bvid_preview"},
        comment_per_hour=int(rl.get("comment_per_hour", 3)),
        comment_per_day=int(rl.get("comment_per_day", 8)),
        dynamic_per_day=int(rl.get("dynamic_per_day", 2)),
        jitter_seconds_min=float(rl.get("jitter_seconds_min", 8)),
        jitter_seconds_max=float(rl.get("jitter_seconds_max", 25)),
        max_chars_comment=int(sf.get("max_chars_comment", 80)),
        max_chars_dynamic=int(sf.get("max_chars_dynamic", 220)),
        dedup_window=int(sf.get("dedup_window", 30)),
        dedup_jaccard_threshold=float(sf.get("dedup_jaccard_threshold", 0.65)),
        shadowban_check_delay_seconds=int(sf.get("shadowban_check_delay_seconds", 90)),
        shadowban_trip_count=int(sf.get("shadowban_trip_count", 2)),
        circuit_base_cooldown_minutes=int(sf.get("circuit_base_cooldown_minutes", 60)),
        banned_keywords=[str(w) for w in sf.get("banned_keywords", [])],
        ai_cliche_phrases=[str(w) for w in sf.get("ai_cliche_phrases", [])],
        llm_provider=provider,
        agy_binary=agy_binary,
        agy_model=agy_model,
        llm_base_url=base_url,
        llm_api_key=api_key,
        llm_model=model or "deepseek-chat",
        llm_timeout_seconds=max(10, timeout_sec),
        llm_temperature=temperature,
        llm_allow_empty_key=allow_empty_key,
        llm_response_format=response_format,
        bili_binary=bili_binary,
        bili_reply_command=[str(x) for x in bili.get("reply_command", [])],
        bili_comment_command=[str(x) for x in bili.get("comment_command", [])],
        bili_dynamic_command=[str(x) for x in bili.get("dynamic_command", [])],
        enable_frame_preview=bool(bili.get("enable_frame_preview", True)),
        frame_count=max(2, min(int(bili.get("frame_count", 6)), 12)),
        enable_diff_memory=bool(sf.get("enable_diff_memory", True)),
        diff_memory_limit=max(1, min(int(sf.get("diff_memory_limit", 3)), 6)),
    )
