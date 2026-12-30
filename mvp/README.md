# B站 AI 托管审核台 — MVP 核心说明

**零第三方依赖（仅 Python 标准库）**、默认 **`dry_run: true` 安全模拟模式**，直接跑通：
`候选事件接入 → 硬白名单/去重 → LLM/Mock 草稿生成 → SQLite 审核队列 → 本地 Web 人工审核台 → 限流/熔断执行 → 匿名回查 Shadowban`

> 完整新用户教程请先看仓库根目录 [README.md](../README.md)、[Docker 部署教程](../docs/deploy-docker.md)、[自有模型接入速查](../docs/model-providers.md) 与 [创建新角色指南](../docs/persona-guide.md)。

## 目录结构

```text
mvp/
├── config.example.json   # 配置模板（复制为 config.json 或运行 python3 main.py init）
├── .env.example          # LLM API Key 模板（复制为 .env，已 gitignore）
├── main.py               # 统一命令行入口
├── nora_mvp/             # 核心包（保留历史包名）
│   ├── persona.py        # 角色包加载、校验、模板脚手架、安全底线拼装
│   ├── config.py         # 配置、环境变量覆盖、.env、按角色隔离 DB
│   ├── queue_db.py       # SQLite 队列、状态机、审计日志、熔断器、Diff 校准记忆
│   ├── guard.py          # 白名单 / 频控 / 红线词 / 外链 / 泄密 / AI腔 / Jaccard去重
│   ├── llm.py            # 多后端：openai_compatible（默认）/ agy_cli 沙箱 / MockLLM
│   ├── collector.py      # bili-cli 只读采集（强制 NO_PROXY=* 国内直连）
│   ├── bili_adapter.py   # DryRun 适配器 + 可配置 bili-cli 骨架 + 匿名回查
│   ├── pipeline.py       # 编排：ingest / dispatch / verify / seed / Diff 记忆
│   └── web_review.py     # 127.0.0.1 本地审核台（动态角色主题、CSRF、Strict CSP）
└── tests/
    └── test_mvp.py       # 端到端单元测试
```

## 本地体验（纯模拟，绝不触碰真实 B 站账号）

```bash
# Linux / macOS（Windows PowerShell 请将 python3 替换为 python）
cd mvp
python3 main.py init            # 首次生成 config.json（默认角色 nora，dry_run=true）
python3 main.py doctor          # 环境与角色包体检
python3 main.py seed            # 注入 5 条模拟候选（若已接入真实模型会调用模型生成草稿）
python3 main.py serve           # 启动审核台：http://127.0.0.1:8791
```

## 常用 CLI 命令

```bash
# 角色管理（内置示例：nora；空白脚手架：_template）
python3 main.py persona list
python3 main.py persona init momo --name "深夜读诗的莫莫" --short "莫莫" --from _template --in-data
python3 main.py persona validate momo
python3 main.py persona export-prompt momo -o /tmp/momo_prompt.md

# 模型连通性自检（合成测试消息，不含业务数据与密钥）
python3 main.py llm-check

# 只读采集真实 B 站候选（需已安装 bili-agent，国内直连）
python3 main.py collect --probe
python3 main.py collect --bvid BV1DemoVid01
python3 main.py collect --whitelist --per-mid 2
python3 main.py collect --inbox --limit 5

# 队列与熔断管理
python3 main.py status
python3 main.py dispatch --max 1
python3 main.py verify --force
python3 main.py reset-circuit
```

## 安全说明

- `config.json`、`.env`、`cookies.json`、`data/` 已全部加入 `.gitignore`。
- 所有非 `nora` 角色在 `db_path: "auto"` 下自动使用独立 SQLite 文件 `data/<persona_id>_queue.db`。
- Web 审核台默认仅监听 `127.0.0.1`，所有 POST 接口均校验启动时生成的随机 `X-CSRF-Token`。
- 遇 `-352` / `-101` / `412` 或连续 Shadowban 自动指数退避熔断，**禁止无限重试**。
