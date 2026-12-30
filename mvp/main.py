from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from nora_mvp.collector import BiliReadOnlyCollector
from nora_mvp.config import (
    BUILTIN_PERSONAS_DIR,
    DEFAULT_CORE_SAFETY_PATH,
    compute_persona_search_dirs,
    default_data_dir,
    ensure_runtime_config,
    load_config,
)
from nora_mvp.llm import LLMClient
from nora_mvp.persona import (
    discover_personas,
    find_persona_source_dir,
    init_persona,
    load_persona_dir,
    read_composed_system_prompt,
    validate_persona_dir,
)
from nora_mvp.pipeline import NoraPipeline
from nora_mvp.web_review import run_review_server


def _handle_persona_cmd(args: argparse.Namespace) -> int:
    data_dir = default_data_dir()
    search_dirs = compute_persona_search_dirs(data_dir)
    if args.persona_cmd == "list":
        items = discover_personas(search_dirs, builtin_dir=BUILTIN_PERSONAS_DIR)
        has_tpl = (BUILTIN_PERSONAS_DIR / "_template").is_dir()
        print(
            json.dumps(
                {
                    "personas": items,
                    "template_dir": str(BUILTIN_PERSONAS_DIR / "_template") if has_tpl else "",
                    "search_dirs": [str(d) for d in search_dirs],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.persona_cmd == "init":
        src_dir = find_persona_source_dir(args.from_template, search_dirs, builtin_dir=BUILTIN_PERSONAS_DIR)
        target_parent = (data_dir / "personas") if args.in_data else search_dirs[0]
        created = init_persona(
            target_parent_dir=target_parent,
            persona_id=args.id,
            display_name=args.name,
            short_name=args.short,
            from_dir=src_dir,
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "id": args.id.strip(),
                    "path": str(created),
                    "from": str(src_dir),
                    "next_steps": [
                        f"编辑 {created / 'persona.json'} 与 {created / 'SOUL.md'}",
                        f"替换头像 {created / 'avatar.jpg'}（及可选 {created / 'stickers'}）",
                        f"校验：python3 main.py persona validate {args.id.strip()}",
                        f"启动：PERSONA={args.id.strip()} python3 main.py serve",
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.persona_cmd == "validate":
        target_id = args.id or ""
        if target_id:
            src_dir = find_persona_source_dir(target_id, search_dirs, builtin_dir=BUILTIN_PERSONAS_DIR)
            res = validate_persona_dir(src_dir)
        else:
            cfg = load_config(args.config)
            res = validate_persona_dir(cfg.persona.root_dir) if cfg.persona.root_dir else {"ok": False, "errors": ["未找到角色目录"]}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1

    if args.persona_cmd == "export-prompt":
        if args.id:
            src_dir = find_persona_source_dir(args.id, search_dirs, builtin_dir=BUILTIN_PERSONAS_DIR)
            profile = load_persona_dir(src_dir)
        else:
            cfg = load_config(args.config)
            profile = cfg.persona
        merged = read_composed_system_prompt(profile, DEFAULT_CORE_SAFETY_PATH)
        if args.output:
            args.output.write_text(merged + "\n", encoding="utf-8")
            print(json.dumps({"ok": True, "id": profile.id, "output": str(args.output), "chars": len(merged)}, ensure_ascii=False))
        else:
            print(merged)
        return 0

    raise ValueError(f"未知 persona 子命令: {args.persona_cmd}")


def _run_doctor(cfg_path: Path | None) -> int:
    cfg = load_config(cfg_path)
    persona_report = (
        validate_persona_dir(cfg.persona.root_dir)
        if (cfg.persona.root_dir and not cfg.persona.is_legacy)
        else {"ok": bool(cfg.persona.soul_path and cfg.persona.soul_path.is_file()), "legacy": True}
    )
    collector = BiliReadOnlyCollector(cfg)
    llm = LLMClient(cfg)
    db_parent_writable = True
    try:
        cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
        probe = cfg.db_path.parent / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError:
        db_parent_writable = False

    report = {
        "python": sys.version.split()[0],
        "dry_run": cfg.dry_run,
        "bind": f"{cfg.host}:{cfg.port}",
        "data_dir": str(cfg.data_dir),
        "db_path": str(cfg.db_path),
        "db_writable": db_parent_writable,
        "core_safety_exists": cfg.core_safety_path.is_file(),
        "persona": {
            "id": cfg.persona.id,
            "display_name": cfg.persona.display_name,
            "is_custom": cfg.persona.is_custom,
            "is_legacy": cfg.persona.is_legacy,
            "validation": persona_report,
        },
        "llm": llm.public_status(),
        "bili_cli": collector.probe_cli_status(),
        "whitelist_count": len(cfg.allowed_mids),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if db_parent_writable and cfg.core_safety_path.is_file() else 1


def _configure_stdio_utf8() -> None:
    """Avoid UnicodeEncodeError on Windows GBK/cp936 consoles when printing CJK symbols."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> int:
    _configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="B站 AI 托管小号审核台（默认 dry_run 安全模式，内置诺儿菈示例角色）")
    parser.add_argument("--config", type=Path, default=None, help="配置文件路径（默认读取 config.json，不存在则用 config.example.json）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="首次运行初始化 config.json（不覆盖已有文件）")
    p_init.add_argument("--persona", type=str, default="nora", help="初始角色 ID（默认 nora）")
    p_init.add_argument("--provider", type=str, default="", help="可选：openai_compatible | agy_cli | mock")

    sub.add_parser("doctor", help="环境与配置体检（不输出任何密钥）")
    sub.add_parser("llm-check", help="发送合成测试消息验证当前模型连通性与 JSON 解析")

    p_persona = sub.add_parser("persona", help="管理与创建角色包（list / init / validate / export-prompt）")
    p_psub = p_persona.add_subparsers(dest="persona_cmd", required=True)
    p_psub.add_parser("list", help="列出内置角色、自定义角色与空白模板路径")
    p_pinit = p_psub.add_parser("init", help="创建新角色包骨架")
    p_pinit.add_argument("id", type=str, help="角色 ID（小写字母/数字/_/-）")
    p_pinit.add_argument("--name", required=True, type=str, help="角色显示全称")
    p_pinit.add_argument("--short", default="", type=str, help="角色简称（可选）")
    p_pinit.add_argument("--from", dest="from_template", default="_template", type=str, help="复制来源（默认 _template，也可填 nora）")
    p_pinit.add_argument("--in-data", action="store_true", help="显式写入 DATA_DIR/personas/ 目录")
    p_pval = p_psub.add_parser("validate", help="校验角色包完整性")
    p_pval.add_argument("id", nargs="?", default="", help="角色 ID（留空则校验当前激活角色）")
    p_pexp = p_psub.add_parser("export-prompt", help="导出合并了 core_safety.md 的完整 System Prompt")
    p_pexp.add_argument("id", nargs="?", default="", help="角色 ID（留空则导出当前激活角色）")
    p_pexp.add_argument("-o", "--output", type=Path, default=None, help="可选：输出到指定文件")

    sub.add_parser("seed", help="注入 5 条模拟候选事件（含白名单拦截、引战 SKIP 样例）")

    p_ingest = sub.add_parser("ingest", help="从 JSON 文件导入候选事件（白名单/去重/LLM草稿/入队）")
    p_ingest.add_argument("file", type=Path, help="包含事件数组 JSON 的文件路径")

    p_collect = sub.add_parser("collect", help="通过 bili-cli 执行严格只读 B 站采集并生成待审草稿（国内直连）")
    p_collect.add_argument("--bvid", type=str, default="", help="只读试采指定 BV 号或 B 站视频链接")
    p_collect.add_argument("--whitelist", action="store_true", help="只读巡检 whitelist.allowed_mids 中的 UP 主新稿")
    p_collect.add_argument("--per-mid", type=int, default=2, help="每个白名单 UP 主最多检查最近几条投稿（默认 2）")
    p_collect.add_argument("--inbox", action="store_true", help="只读拉取收件箱新回复/@（需已登录小号）")
    p_collect.add_argument("--limit", type=int, default=5, help="收件箱最多拉取条数（默认 5）")
    p_collect.add_argument("--probe", action="store_true", help="仅探测 bili-cli 安装与匿名/登录状态")

    p_dispatch = sub.add_parser("dispatch", help="执行已批准的待发任务（含限流与熔断检查）")
    p_dispatch.add_argument("--max", type=int, default=1, help="本次最多发送条数（默认 1）")
    p_dispatch.add_argument("--no-jitter", action="store_true", help="跳过随机抖动等待（仅本地模拟用）")

    p_verify = sub.add_parser("verify", help="执行到期的匿名回查（防 Shadowban）")
    p_verify.add_argument("--force", action="store_true", help="立刻检查所有待回查评论")

    sub.add_parser("status", help="查看当前配额、队列与熔断状态")
    sub.add_parser("reset-circuit", help="手动重置熔断状态")

    p_serve = sub.add_parser("serve", help="启动本地 Web 审核台（默认 127.0.0.1:8791）")
    p_serve.add_argument("--host", type=str, default=None, help="覆盖监听地址（Docker 内请用 0.0.0.0）")
    p_serve.add_argument("--port", type=int, default=None, help="覆盖端口")

    args = parser.parse_args()

    if args.cmd == "init":
        path, created = ensure_runtime_config(
            config_path=args.config,
            persona=args.persona,
            provider=args.provider or None,
        )
        print(json.dumps({"ok": True, "config_path": str(path), "created": created}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "persona":
        return _handle_persona_cmd(args)

    if args.cmd == "doctor":
        return _run_doctor(args.config)

    cfg = load_config(args.config)
    if args.cmd == "llm-check":
        res = LLMClient(cfg).probe_connection()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1

    pipeline = NoraPipeline(cfg)

    try:
        if args.cmd == "seed":
            print(json.dumps(pipeline.seed_demo(), ensure_ascii=False, indent=2))
        elif args.cmd == "ingest":
            items = json.loads(args.file.read_text(encoding="utf-8-sig"))
            if not isinstance(items, list):
                raise ValueError("输入 JSON 必须是数组")
            print(json.dumps(pipeline.ingest_items(items), ensure_ascii=False, indent=2))
        elif args.cmd == "collect":
            collector = BiliReadOnlyCollector(cfg)
            if args.probe:
                print(json.dumps(collector.probe_cli_status(), ensure_ascii=False, indent=2))
            elif args.bvid:
                print(json.dumps(collector.collect_bvid(pipeline, args.bvid), ensure_ascii=False, indent=2))
            elif args.inbox:
                print(json.dumps(collector.collect_inbox(pipeline, limit=args.limit), ensure_ascii=False, indent=2))
            else:
                print(json.dumps(collector.collect_whitelist(pipeline, per_mid=args.per_mid), ensure_ascii=False, indent=2))
        elif args.cmd == "dispatch":
            res = pipeline.dispatch_approved(max_items=args.max, apply_jitter=not args.no_jitter)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "verify":
            res = pipeline.verify_due_shadowbans(force_all=args.force)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.cmd == "status":
            print(json.dumps(pipeline.status_snapshot(), ensure_ascii=False, indent=2))
        elif args.cmd == "reset-circuit":
            pipeline.db.reset_circuit()
            print(json.dumps({"ok": True}, ensure_ascii=False))
        elif args.cmd == "serve":
            run_review_server(pipeline, host=args.host, port=args.port)
    finally:
        pipeline.db.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
