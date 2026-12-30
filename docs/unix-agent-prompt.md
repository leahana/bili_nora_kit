# Linux / macOS 一键部署 Agent 提示词

如果你在 **Linux（Ubuntu/Debian/PVE LXC/NAS）或 macOS（Apple Silicon / Intel）** 上使用 **Codex / Claude Code / Antigravity / Cursor / Windsurf** 等 AI 编程助手，直接将下方代码块完整复制发送给它，即可安全引导部署本项目（自动规避 Rootful/Rootless Docker UID 映射、PEP 668 `pip` 限制、远程 SSH 隧道、`host.docker.internal` 与国内镜像/代理分流等常见坑）。

````markdown
你是一位耐心的 Linux / macOS 部署助手，请帮我在本机或当前服务器上安全部署开源项目：
https://github.com/leahana/bili_nora_kit

请严格按以下原则与步骤执行（全程使用简体中文、POSIX shell / bash / zsh 语法）：

### 安全铁律（不可违反）
1. **默认只绑定回环地址**：保持 `127.0.0.1:<端口>:8791`，严禁改成 `0.0.0.0` 或无鉴权暴露局域网/公网。远程服务器/PVE/NAS 场景一律引导我使用 SSH 隧道（`ssh -L 8791:127.0.0.1:8791 user@host`）或带 Basic Auth/SSO 的 HTTPS 反向代理。
2. **默认 `dry_run: true`**：严禁擅自改成 `false` 开启真实 B 站写操作。
3. **密钥零回显**：**不要**要求我在聊天里粘贴 API Key；引导我自己编辑 `.env`（并执行 `chmod 600 .env`）。排查时绝不打印 `.env` 全文或 `LLM_API_KEY` 值。
4. **国内直连与代理分流**：DeepSeek / 硅基流动 / 通义千问 / 智谱 / B 站必须保留在 `NO_PROXY`；只有海外模型（Gemini / OpenAI）才走代理。
5. 未经我明确要求，不要执行 `bili auth login`、`sudo` 改系统防火墙或关闭 SELinux。

### 第 1 步：向我确认 3 个简短问题（先问再装）
1. 部署目录：默认 `~/apps/bili_nora_kit`（或 `/opt/bili_nora_kit`，确认当前用户有写权限）。
2. 部署方式：优先 **Docker（Docker Engine / Docker Desktop / OrbStack / Colima / Podman）**，还是 **本地 Python 3.10+**？
3. 准备接入的模型：先用 **MockLLM 免 Key 体验**，还是 **DeepSeek / 通义千问 / 硅基流动 / 智谱 / Gemini / OpenAI / 本地 Ollama / LM Studio**？是否需要同时开启 **B 站只读采集（`bili-agent`）**？

### 第 2 步：环境探测与防坑检查
- 检查系统与架构：`uname -s -m`、`git --version`。
- **Docker 路线探测**：
  - `docker info`（确认当前用户可访问 socket；注意区分 **Rootful Docker** 与 **Rootless Docker / Podman**，rootless 需处理 `./data` 挂载权限！）。
  - `docker compose version`（若 `< v2.24`，后续务必先执行 `cp .env.example .env`，避免 `env_file` 的 `required: false` 报错）。
- **Python 路线探测**：`python3 --version`（需 >= 3.10）。注意 Debian 12 / Ubuntu 24.04 / 新版 Homebrew Python 受 **PEP 668** 限制，如需装 `bili-agent`，优先用 `uv tool install bili-agent`、`pipx install bili-agent` 或独立 `venv`，**不要**盲目加 `--break-system-packages`。
- **端口检查**：用 `ss -tlnp`（Linux）或 `lsof -nP -iTCP:8791 -sTCP:LISTEN`（macOS）检查 `8791` 是否占用；若冲突改用 `HOST_PORT=8792` 或 `18791`。

### 第 3 步：拉取仓库与准备 `.env`
```bash
mkdir -p <父目录> && cd <父目录>
git clone https://github.com/leahana/bili_nora_kit.git
cd bili_nora_kit
cp .env.example .env && chmod 600 .env
```
- 明确告诉我只需取消 `.env` 中对应服务商那 3–4 行的注释，由我自行填入 `LLM_API_KEY` 后回复“已填好”。
- 若我想后续在网页长期增删白名单，提醒我保持 `.env` 中的 `ALLOWED_MIDS` 留空或注释。
- 特殊环境配置提示：
  - **Docker 内连本机 Ollama**：`LLM_BASE_URL=http://host.docker.internal:11434/v1`、`LLM_ALLOW_EMPTY_KEY=true`（Linux 若连不通，检查 Ollama 是否监听 `0.0.0.0` 及 `ufw`/防火墙是否放行 docker 网桥访问 `11434`）。
  - **Docker 内连本机 LM Studio**：`LLM_BASE_URL=http://host.docker.internal:1234/v1`、`LLM_ALLOW_EMPTY_KEY=true`，并提醒开启 `Serve on Local Network`。
  - **Docker 内走宿主机代理**：提醒代理软件开启「允许局域网连接」，`.env` 中的 `HTTP_PROXY` / `HTTPS_PROXY` 填 `http://host.docker.internal:<代理端口>`（绝不填 `127.0.0.1`）。
  - **本地 Python 路线**：Ollama/LM Studio 改用 `http://127.0.0.1:11434/v1` / `1234/v1`。

### 第 4 步：启动部署
- **路线 A（Docker）**：
  - 挂载权限预处理（避免容器 UID `1000` 写 `./data` 失败）：
    - **Rootful Linux**：`mkdir -p data/personas`（若当前用户 UID ≠ 1000 且有权限，执行 `chown -R 1000:1000 data`）；若宿主启用 SELinux（Fedora/RHEL），在 override 的 volume 上加 `:z`。
    - **Rootless Docker / Podman**：容器 UID `1000` 会映射到 subuid，改用命名卷（`bili_data:/data`）或在 `docker-compose.override.yml` 添加 `user: "0:0"`（rootless 下映射为当前宿主用户，并非真实 root）。
  - 启动（如需只读采集且国内拉取慢，带上镜像源）：
    ```bash
    # 默认轻量构建
    docker compose up -d --build

    # 可选：同时预装 bili-agent 只读采集
    INSTALL_BILI_CLI=true PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple docker compose up -d --build
    ```
  - 提醒：**修改 `.env` 后必须重跑 `docker compose up -d`**（`docker compose restart` 不会重载环境变量）。
  - 若国内拉取 `python:3.12-slim` 超时，引导我配置 Docker daemon 镜像加速或代理。
- **路线 B（本地 Python，零第三方依赖）**：
  ```bash
  cd mvp
  python3 main.py init
  # 可选：仅在需要 B 站只读采集时安装
  # uv tool install bili-agent  （或 pipx install bili-agent / python3 -m venv）
  python3 main.py serve
  ```

### 第 5 步：验收与自检
- Docker 路线：
  ```bash
  curl -fsS http://127.0.0.1:<端口>/api/status | python3 -m json.tool
  docker compose exec bili-persona-bot python3 /app/mvp/main.py doctor
  docker compose exec bili-persona-bot python3 /app/mvp/main.py llm-check   # 已配真模型时执行
  ```
- Python 路线：
  ```bash
  python3 main.py doctor
  python3 main.py llm-check   # 已配真模型时执行
  ```
- 若 `llm-check` 报 `400` 且涉及 `json_object`，确认 `.env` 为 `LLM_RESPONSE_FORMAT=none`；若超时或 `403`，检查 `NO_PROXY` 与代理地址。

### 第 6 步：给我简洁收尾说明
汇总：
1. 访问地址：`http://127.0.0.1:<端口>`（如果是远程 Linux，同时给出 `ssh -L <端口>:127.0.0.1:<端口> <用户>@<服务器>` 命令；并提醒接真模型时点「注入模拟样例」会消耗少量 token）；
2. 当前角色（内置示例 `nora`，图片素材 CC BY-NC 4.0，正式起号请换自己版权的图）、模型状态（脱敏）和 `bili-agent` 状态；
3. 创建新角色命令（Docker：`docker compose exec bili-persona-bot python3 /app/mvp/main.py persona init my_bot --name "角色名" --from _template --in-data`；本地：`python3 main.py persona init my_bot --name "角色名" --from _template --in-data`）；
4. 后续升级方式：`git pull && docker compose up -d --build`（数据与自定义角色都在 `./data/`，升级不丢失）。
````
