# bili_nora_kit — 角色化 B 站 AI 托管审核台框架

**零第三方运行时依赖（核心仅 Python 标准库）**、默认 **`dry_run: true` 安全模拟模式**，将 **角色人设 / 头像 / 贴纸 / 签名** 与 **公共安全底线 / 审核队列 / 多模型后端** 彻底解耦。

内置 **「在放电子羊的诺儿菈」** 作为官方示例角色模板（`personas/nora/`），你可以直接使用它体验完整流程，也可以一键复制模板、接入自己的模型（DeepSeek、通义千问、硅基流动、Gemini、OpenAI、Ollama、LM Studio 等）同步创建全新角色。

<p align="center">
  <img src="personas/nora/avatar.jpg" width="140" alt="示例角色：在放电子羊的诺儿菈" />
</p>

## 目录结构

```text
bili_nora_kit/
├── prompts/
│   └── core_safety.md       # 公共安全底线与严格 JSON 输出契约（运行期自动合并）
├── personas/
│   ├── _template/           # 新角色空白模板（复制或用 CLI 一键初始化）
│   └── nora/                # 官方示例角色包：SOUL.md / persona.json / avatar.jpg / stickers/
├── mvp/                     # 核心代码（内部包名保留历史名 nora_mvp）
│   ├── main.py              # CLI：init / doctor / llm-check / persona / collect / serve
│   ├── config.example.json  # 通用配置模板
│   └── nora_mvp/            # persona / config / guard / llm / collector / pipeline / web_review
├── docker/entrypoint.sh     # Docker 首启自动初始化脚本
├── Dockerfile               # 轻量 python:3.12-slim 镜像（可选预装 bili-agent）
├── docker-compose.yml       # 宿主仅绑定 127.0.0.1:8791，挂载 ./data 持久化
├── .env.example             # 模型接入与环境变量模板
└── docs/                    # 分场景中文部署与二创教程
```

## 3 分钟快速上手

### 方式 A：Docker Compose / 桌面工具（推荐）

无需手动安装 Python 环境，也不必先创建 `.env`（留空时自动回退 `MockLLM` 占位模式供体验）：

```bash
git clone https://github.com/leahana/bili_nora_kit.git bili_nora_kit
cd bili_nora_kit
docker compose up -d --build
```

浏览器打开 `http://127.0.0.1:8791`，点击 **「注入模拟样例」** 即可体验完整审核闭环。接入自有模型时，复制 `.env.example` 为 `.env`，填入 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 后执行 `docker compose up -d`。

> 详细桌面端（Docker Desktop / OrbStack / Podman Desktop / 1Panel / Portainer / 群晖）步骤见 [docs/deploy-docker.md](docs/deploy-docker.md)。

### 方式 B：本地 Python（3.10+，零依赖）

```bash
# Linux / macOS
cd mvp
python3 main.py init                # 生成 config.json（默认 persona=nora, dry_run=true）
python3 main.py seed                # 注入 5 条模拟候选（若已接真模型，会调用模型生成示例草稿）
python3 main.py serve               # 启动审核台：http://127.0.0.1:8791
```

```powershell
# Windows PowerShell（官方 Python 通常使用 python 或 py -3，避免误触发 Microsoft Store 的 python3 别名）
cd mvp
python main.py init
python main.py seed
python main.py serve
```

## 文档导航

- **Windows AI 助手一键部署提示词**：[docs/windows-agent-prompt.md](docs/windows-agent-prompt.md)（复制给 Codex / Claude Code / Antigravity / Cursor 等自动引导部署）
- **Linux / macOS AI 助手一键部署提示词**：[docs/unix-agent-prompt.md](docs/unix-agent-prompt.md)（覆盖 Rootful/Rootless Docker、PEP 668 与远程 SSH 隧道）
- **部署与桌面工具教程**：[docs/deploy-docker.md](docs/deploy-docker.md)（Docker Desktop / OrbStack / 1Panel / Portainer / 群晖 / 升级不丢数据 / 代理与直连）
- **自有模型接入速查**：[docs/model-providers.md](docs/model-providers.md)（DeepSeek / 硅基流动 / 通义千问 / 智谱 / Gemini / Ollama / LM Studio / `agy_cli`）
- **创建与同步新角色**：[docs/persona-guide.md](docs/persona-guide.md)（基于 `_template` 或 `nora` 一键建角、导出给 OpenClaw / MCP、多角色数据隔离）
- **B 站小号起号清单**：[startup_checklist.md](startup_checklist.md)（养号、透明签名、防风控与灰度放权）
- **CLI 与核心参数说明**：[mvp/README.md](mvp/README.md)

## 安全约定

- Web 审核台**没有登录鉴权**，默认严格绑定 `127.0.0.1:8791`；远程管理请走 SSH 端口转发或带鉴权的 HTTPS 反向代理。
- `dry_run: true` 在 Web 界面不可解锁，防止误操作发帖。
- `LLM_API_KEY` 与 `LLM_BASE_URL` 仅通过 `.env` 或环境变量读取，绝不在 Web 界面回显或保存。
- `bili-cli` 只读采集强制剥离代理变量并设 `NO_PROXY=*` 国内直连。

## 开源协议与素材许可

- **源代码与文档**：采用 [MIT License](LICENSE)。
- **示例角色美术素材**：`personas/nora/avatar.jpg` 及 `personas/nora/stickers/` 单独采用 **CC BY-NC 4.0**（署名-非商业性使用），详见 [personas/nora/LICENSE-ASSETS.md](personas/nora/LICENSE-ASSETS.md)；正式商用或上线自有账号请替换为原创素材。
- **第三方技能致谢**：`.agents/skills/bili-cli/` 与 `.claude/skills/bili-cli/` 来自上游 [kukemc/bili-cli](https://github.com/kukemc/bili-cli)（MIT License）。
