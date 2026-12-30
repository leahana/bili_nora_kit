# 自有模型接入配置速查

本框架支持任意 **OpenAI 兼容 `/chat/completions` 接口**（默认模式 `openai_compatible`），以及进阶本机无头模式 `agy_cli` 与纯模拟占位 `mock`。

所有密钥仅通过 `.env` 或容器环境变量传入，**绝不在 Web 界面输入、存储或日志中回显**。

---

## 1. 主流模型配置对照表

只需在 `.env`（或 Docker Desktop / 1Panel 环境变量）中填写以下 3–4 项：

| 服务商 | `LLM_BASE_URL` | 推荐 `LLM_MODEL` | 代理建议 | API Key |
| --- | --- | --- | --- | --- |
| **DeepSeek** | `https://api.deepseek.com/v1` | `deepseek-chat` | `NO_PROXY` 直连 | 必填 |
| **硅基流动 SiliconFlow** | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` | `NO_PROXY` 直连 | 必填 |
| **通义千问 DashScope** | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `NO_PROXY` 直连 | 必填 |
| **智谱 GLM** | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `NO_PROXY` 直连 | 必填 |
| **Google Gemini（兼容端点）** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.5-flash` | 海外网络/代理 | 必填 |
| **OpenAI 官方** | `https://api.openai.com/v1` | `gpt-4o-mini` | 海外网络/代理 | 必填 |
| **OneAPI / NewAPI / 自建网关** | `https://<你的域名>/v1` | 依渠道而定 | 按域名分流 | 必填 |
| **Ollama（本地）** | Docker：`http://host.docker.internal:11434/v1`<br>本机：`http://127.0.0.1:11434/v1` | `qwen2.5:7b` 等 | `NO_PROXY` 直连 | 免 Key（设 `LLM_ALLOW_EMPTY_KEY=true`） |
| **LM Studio（本地）** | Docker：`http://host.docker.internal:1234/v1`<br>本机：`http://127.0.0.1:1234/v1` | 界面加载的模型名 | `NO_PROXY` 直连 | 免 Key（设 `LLM_ALLOW_EMPTY_KEY=true`） |

> 提示：即使误把 URL 填成 `.../v1/chat/completions`，程序也会自动归一化为 `.../v1`。

---

## 2. 能力矩阵

| 能力 | `openai_compatible` | `agy_cli` | `mock` |
| --- | --- | --- | --- |
| 纯文本草稿生成（标题/简介/AI总结/字幕/热评） | 支持 | 支持 | 确定性占位 |
| 严格 JSON 决策解析 | 支持（自动剥离 Markdown 代码块） | 原生 `--json-schema` | 支持 |
| 缺字幕时稀疏抽帧看图（`sheet.jpg`） | 一期暂未开启（仅文本） | 支持（沙箱只读 `./sheet.jpg`） | 不适用 |
| Docker 开箱即用 | 推荐默认 | 不推荐（需本机已登录 CLI） | 支持（免配置） |
| 联网要求 | 需可达对应 API 或本地服务 | 需本机已登录 Antigravity CLI | 离线可用 |

---

## 3. 可选高级环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `LLM_TEMPERATURE` | `0.6` | 生成随机性（范围 `0.0`–`2.0`） |
| `LLM_TIMEOUT_SECONDS` | `60` | 单次请求超时（秒） |
| `LLM_RESPONSE_FORMAT` | `none` | 默认关闭以兼容所有中转接口；若确认上游支持且经常输出非 JSON 文本，可设为 `json_object` |
| `LLM_ALLOW_EMPTY_KEY` | `false` | 显式允许空 API Key；`localhost` / `127.0.0.1` / `host.docker.internal` 会自动视为可免 Key |
| `NO_PROXY` | 含国内常见 API 与 B 站 | 建议保留 `api.deepseek.com`、`dashscope.aliyuncs.com`、`bilibili.com,.bilibili.com`、`host.docker.internal` |

---

## 4. 验证模型是否接通

配置完成后，任选一种方式验通（**探针仅发送极短合成测试消息，不含任何 B 站数据或密钥**）：

```bash
# Linux / macOS 本地 Python
cd mvp && python3 main.py llm-check

# Docker Compose
docker compose exec bili-persona-bot python3 /app/mvp/main.py llm-check
```

```powershell
# Windows PowerShell 本地 Python
cd mvp; python main.py llm-check
```

或在审核台点击 **「⚙ 白名单与模型」→「🔌 测试模型连通性」**。返回 `ok: true` 及延迟毫秒数即可正常生成草稿。

---

## 5. 进阶：`agy_cli` 本机免 API Key 模式

仅当你在宿主机已安装并登录 Antigravity CLI（`agy`）时适用（例如本项目开发环境），配置如下：

```env
LLM_PROVIDER=agy_cli
AGY_MODEL=gemini-helium-high
```

运行时会自动在独立空临时目录启用 `--sandbox --disable-slash-commands --no-server --json-schema`，并在 `finally` 中自动清理临时会话，严防外部评论注入触碰项目文件。
