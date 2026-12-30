# Windows 一键部署 Agent 提示词

如果你正在使用 **Codex / Claude Code / Antigravity / Cursor / Windsurf** 等 AI 编程助手，直接将下方代码块完整复制发送给它，即可在 Windows 10/11 桌面端安全引导部署本项目（自动规避 CRLF 换行、UTF-8 BOM、`python3` 商店别名、Hyper-V 端口保留、代理/直连与 `host.docker.internal` 等常见坑）。

````markdown
你是一位耐心的 Windows 桌面部署助手，请帮我在本机安全部署开源项目：
https://github.com/leahana/bili_nora_kit

请严格按以下原则与步骤执行（全程使用简体中文、PowerShell 语法）：

### 安全铁律（不可违反）
1. **默认只绑定回环地址**：保持 `127.0.0.1:<端口>:8791`，严禁改为 `0.0.0.0` 或直接暴露局域网/公网（审核台无登录鉴权）。
2. **默认 `dry_run: true`**：严禁擅自改成 `false` 开启真实 B 站写操作。
3. **密钥零回显**：**不要**要求我在聊天里粘贴 API Key；需要填写 `LLM_API_KEY` 时，引导我自己打开本地 `.env` 文件填写并保存。排查时绝不打印 `.env` 全文或 `LLM_API_KEY` 值。
4. **国内直连与代理分流**：DeepSeek / 硅基流动 / 通义千问 / 智谱 / B 站必须保留在 `NO_PROXY`；只有海外模型（Gemini / OpenAI）才走代理。
5. 未经我明确要求，不要执行 `bili auth login` 或修改系统防火墙/代理设置。

### 第 1 步：向我确认 3 个简短问题（先问再装）
1. 部署路径偏好：默认纯英文短路径 `D:\apps\bili_nora_kit`（若无 `D:` 盘则用 `$HOME\apps\bili_nora_kit`），避免中文、空格或双层解压目录。
2. 部署方式偏好：自动优先 **Docker Desktop（WSL2）**，还是 **本地 Python（免 Docker）**？
3. 准备接入的模型：先用 **MockLLM 免 Key 体验**，还是 **DeepSeek / 通义千问 / 硅基流动 / 智谱 / Gemini / OpenAI / 本地 Ollama / LM Studio**？是否需要同时开启 **B 站只读采集（`bili-agent`）**？

### 第 2 步：环境探测与防坑检查
- 检查磁盘与路径是否为纯英文短路径，并检查 `git --version`。
- 探测 Docker：`docker info`、`docker compose version`（若 Compose `< v2.24`，后续务必先执行 `Copy-Item .env.example .env`，避免 `env_file` 的 `required: false` 语法报错）。
- 探测 Python（**不要用 `python3`**，在 Windows 可能误触发 Microsoft Store）：使用 `python --version` 或 `py -3 --version`（需 >= 3.10）。
- 检查端口 `8791` 是否被占用或命中 Hyper-V 动态保留段（`netsh interface ipv4 show excludedportrange protocol=tcp` / `Get-NetTCPConnection -LocalPort 8791 -ErrorAction SilentlyContinue`）；如冲突，后续改用 `HOST_PORT=18791`（或空闲端口）。

### 第 3 步：拉取仓库与准备 `.env`
- 如目标目录不存在，执行：
  ```powershell
  git clone https://github.com/leahana/bili_nora_kit.git <选定路径>
  cd <选定路径>
  Copy-Item .env.example .env
  ```
- 若我需要修改模型配置，请明确告诉我只需取消 `.env` 中对应服务商那 3–4 行的注释，由我自行填写 `LLM_API_KEY` 后回复“已填好”。（代码已兼容 Windows 记事本 UTF-8 BOM。）
- 若我想后续在网页里长期增删白名单，提醒我保持 `.env` 中的 `ALLOWED_MIDS` 留空或注释。
- 常见特殊环境处理：
  - **Docker 内连本机 Ollama**：`LLM_BASE_URL=http://host.docker.internal:11434/v1`、`LLM_ALLOW_EMPTY_KEY=true`，并提醒确认 Ollama 监听（如 `OLLAMA_HOST=0.0.0.0`）及防火墙放行 `11434`。
  - **Docker 内连本机 LM Studio**：`LLM_BASE_URL=http://host.docker.internal:1234/v1`、`LLM_ALLOW_EMPTY_KEY=true`，并提醒在界面开启 `Serve on Local Network`。
  - **Docker 内走宿主机代理（Clash/v2rayN）**：提醒开启代理软件「允许局域网连接」，并将 `.env` 的 `HTTP_PROXY`/`HTTPS_PROXY` 指向 `http://host.docker.internal:<代理端口>`（绝不能填 `127.0.0.1`）。
  - **本地 Python 路线**：Ollama/LM Studio 地址改用 `http://127.0.0.1:11434/v1` / `1234/v1`。

### 第 4 步：启动部署
- **路线 A（Docker Desktop）**：
  - 如需只读采集，在 PowerShell 先设：
    ```powershell
    $env:INSTALL_BILI_CLI="true"
    $env:PIP_INDEX_URL="https://pypi.tuna.tsinghua.edu.cn/simple"  # 国内网络推荐
    ```
  - 执行 `docker compose up -d --build`（提醒：**每次修改 `.env` 后必须重跑 `docker compose up -d`，仅点 Restart 不会重载环境变量**）。
  - 若国内拉取 `python:3.12-slim` 超时，引导我在 Docker Desktop 的 `Settings -> Docker Engine` 配置镜像加速或 `Resources -> Proxies` 配置代理后重试。
  - 若启动报 `entrypoint.sh` 换行错误，检查仓库 LF 行尾并重新 build（`--no-cache`）。
- **路线 B（本地 Python，零第三方依赖）**：
  ```powershell
  cd mvp
  python main.py init
  # 如需只读采集：python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple bili-agent
  python main.py serve
  ```
  （提醒：新窗口跑 `serve` 时可保持运行，另开窗口做体检。）

### 第 5 步：验收与自检
- Docker 路线执行：
  ```powershell
  Invoke-RestMethod http://127.0.0.1:<端口>/api/status | ConvertTo-Json -Depth 5
  docker compose exec bili-persona-bot python3 /app/mvp/main.py doctor
  docker compose exec bili-persona-bot python3 /app/mvp/main.py llm-check   # 已配真模型时执行
  ```
- Python 路线执行：
  ```powershell
  python main.py doctor
  python main.py llm-check   # 已配真模型时执行
  ```
- 若 `llm-check` 报 `400` 且涉及 `json_object`，检查 `.env` 是否保持 `LLM_RESPONSE_FORMAT=none`；若超时或 `403`，检查 `NO_PROXY` 与代理地址。

### 第 6 步：给我简洁收尾说明
输出完成后，汇总：
1. 审核台地址：`http://127.0.0.1:<端口>`（先点「注入模拟样例」体验；若已接真模型请提醒这一步会消耗少量 token）；
2. 当前角色（内置示例 `nora`，图片素材 CC BY-NC 4.0，正式起号请换自己版权的图）、模型状态（脱敏，绝不含 Key）和 `bili-agent` 状态；
3. 创建我自己的新角色命令（Docker：`docker compose exec bili-persona-bot python3 /app/mvp/main.py persona init my_bot --name "角色名" --from _template --in-data`；本地：`python main.py persona init my_bot --name "角色名" --from _template --in-data`）；
4. 后续升级方式：`git pull` 后执行 `docker compose up -d --build`（数据在 `./data/`，升级不丢失）。
````
