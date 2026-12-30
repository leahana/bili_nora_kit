# Docker 与桌面工具部署教程

本指南覆盖 **Docker Compose**、**Docker Desktop（Windows / macOS）**、**OrbStack / Podman Desktop** 以及 **1Panel / Portainer / 群晖 Container Manager**，新用户可直接部署并接入自己的大模型。

> [!IMPORTANT]
> **安全提醒**：Web 审核台**无登录密码鉴权**，默认在宿主机仅绑定 `127.0.0.1:8791`（回环地址）。
> - 在自己电脑桌面部署时，请保持 `127.0.0.1:8791:8791` 不要改成 `8791:8791`。
> - 在远程服务器 / PVE / NAS 上部署时，请通过 **SSH 端口转发**（`ssh -L 8791:127.0.0.1:8791 user@host`）或 **带 Basic Auth / SSO 的内网 HTTPS 反向代理**访问。

---

## 1. 最快路径：Docker Compose（Linux / WSL2 / macOS / PVE）

### 第一步：拉取仓库并启动体验（可暂不配置模型 Key）

> **Windows 桌面用户提醒**：请将仓库克隆或解压到**纯英文短路径**（例如 `D:\apps\bili_nora_kit`），避免中文/空格路径或解压工具套出双层目录（确保当前目录直接能看到 `docker-compose.yml`）。

```bash
git clone https://github.com/leahana/bili_nora_kit.git bili_nora_kit
cd bili_nora_kit
docker compose up -d --build
```

首次启动会自动完成：
1. 创建持久化目录 `./data/personas/`；
2. 生成 `./data/config.json`（默认 `persona: "nora"`、`dry_run: true`）；
3. 启动审核台，无 API Key 时自动回退 `MockLLM` 占位模式。

访问 `http://127.0.0.1:8791`，点击 **「注入模拟样例」** 即可体验完整审核闭环。

### 第二步：接入自己的模型

```bash
# Linux / macOS
cp .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

编辑 `.env`（支持 UTF-8 无 BOM 或 Windows 记事本带 BOM），取消注释你要用的模型组（例如 DeepSeek / 通义千问 / Gemini / Ollama）并填入 API Key，然后执行：

```bash
docker compose up -d
```

> 若后续希望直接在 Web 审核台长期增删白名单，请保持 `.env` 中的 `ALLOWED_MIDS` 留空或注释（否则每次重启容器都会以环境变量为准）。

### 第三步：命令行自检

```bash
# 全面体检（不输出任何密钥）
docker compose exec bili-persona-bot python3 /app/mvp/main.py doctor

# 验证模型连通性与 JSON 解析
docker compose exec bili-persona-bot python3 /app/mvp/main.py llm-check
```

也可以在 Web 界面点 **「⚙ 白名单与模型」→「🔌 测试模型连通性」** 一键验证。

---

## 2. Docker Desktop（Windows / macOS）与 OrbStack / Podman Desktop

### 推荐方式：终端 Compose + Desktop 界面管理

1. 安装 Docker Desktop（或 OrbStack / Podman Desktop）并确认已启动；
2. 在 PowerShell / 终端进入仓库目录，复制 `.env.example` 为 `.env` 并填写模型参数；
3. 执行 `docker compose up -d --build`；
4. 之后即可直接在 Docker Desktop / OrbStack 的 **Containers** 面板中查看日志、启停容器、打开 `127.0.0.1:8791` 或修改环境变量。

### 手动 `docker run`（适合仅用图形界面新建容器的桌面用户）

```bash
# 先构建镜像（如需内置 bili-agent 只读采集，加上 --build-arg INSTALL_BILI_CLI=true）
docker build -t bili-persona-kit:local .

# 运行容器
docker run -d \
  --name bili-persona-bot \
  --restart unless-stopped \
  --security-opt no-new-privileges:true \
  -p 127.0.0.1:8791:8791 \
  -v "$(pwd)/data:/data" \
  --add-host=host.docker.internal:host-gateway \
  -e PERSONA=nora \
  -e LLM_PROVIDER=openai_compatible \
  -e LLM_BASE_URL=https://api.deepseek.com/v1 \
  -e LLM_API_KEY=<替换为你的Key> \
  -e LLM_MODEL=deepseek-chat \
  bili-persona-kit:local
```

> Windows PowerShell 请将 `$(pwd)/data:/data` 换为 `${PWD}/data:/data`（或具体路径如 `D:\bili_data:/data`），换行符改用反引号 `` ` ``。

---

## 3. 面板 / NAS 部署（1Panel / Portainer / 群晖 Container Manager）

### 1Panel / Portainer（Stack / 编排）
1. 在编排页导入仓库中的 `docker-compose.yml`；
2. 在环境变量栏按需填写：`PERSONA`、`LLM_PROVIDER`、`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`ALLOWED_MIDS`；
3. 确认端口映射为 `127.0.0.1:8791:8791`（若需内网访问，优先通过 1Panel 自带的 **网站 → 反向代理 + HTTPS + Basic Auth** 暴露）；
4. 卷映射保持 `./data:/data`（或宿主绝对路径如 `/opt/bili_nora_data:/data`）。

### 群晖 Container Manager
1. 将项目文件上传至 `/volume1/docker/bili_nora_kit/`；
2. 在 **项目 → 新增** 选择该目录与 `docker-compose.yml`；
3. 启动后通过 SSH 隧道或群晖自带反向代理（加访问控制）打开。

---

## 4. 可选：启用容器内 `bili-cli` 只读采集

默认镜像为保持超小体积（纯 Python 标准库），设 `INSTALL_BILI_CLI=false`。如需在容器内直接粘贴 BV 号只读试采 B 站视频：

```bash
# Linux / macOS（若国内拉取 PyPI 慢，可同时传 PIP_INDEX_URL）
INSTALL_BILI_CLI=true PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple docker compose up -d --build
```

```powershell
# Windows PowerShell
$env:INSTALL_BILI_CLI="true"
$env:PIP_INDEX_URL="https://pypi.tuna.tsinghua.edu.cn/simple"
docker compose up -d --build
```

> 注意：采集 B 站请求会自动剥离代理变量并强制 `NO_PROXY=*` 国内直连。请确认宿主机具备正常国内直连网络。
> 国内若拉取基础镜像 `python:3.12-slim` 缓慢，请在 Docker Desktop 的 **Settings → Docker Engine** 配置镜像加速或在 **Resources → Proxies** 填写代理。

---

## 5. 连接宿主机本地模型（Ollama / LM Studio）

容器内的 `127.0.0.1` 指容器自己，不是宿主机！请统一使用 `host.docker.internal`（`docker-compose.yml` 已内置 `extra_hosts` 兼容 Linux）：

```env
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=http://host.docker.internal:11434/v1   # Ollama；LM Studio 通常为 1234 端口
LLM_API_KEY=
LLM_MODEL=qwen2.5:7b
LLM_ALLOW_EMPTY_KEY=true
```

> **Windows 桌面端额外注意**：
> - **Ollama**：部分版本需设置系统环境变量 `OLLAMA_HOST=0.0.0.0` 并重启 Ollama，同时确认 Windows Defender 防火墙未拦截 `11434` 端口；
> - **LM Studio**：默认只监听 `127.0.0.1`，请在界面开启 **Serve on Local Network**；
> - **代理软件（Clash / v2rayN 等）**：若需经宿主机代理访问 Gemini / OpenAI，请在代理软件开启「允许局域网连接」，并在 `.env` 中把 `HTTP_PROXY` / `HTTPS_PROXY` 填为 `http://host.docker.internal:<端口>`（不要填 `127.0.0.1`）。

---

## 6. 升级不丢数据与备份

- 升级新版本代码/镜像时，只需：
  ```bash
  git pull
  docker compose up -d --build
  ```
- 所有用户状态都在 `./data/` 内：`config.json`、`*_queue.db`（任务与 Diff 校准记忆）以及自定义角色 `./data/personas/<id>/`。升级镜像**不会覆盖**它们。
- 备份直接打包 `./data/`（不含 `.env` 密钥）即可。

---

## 7. 常见问题排查

| 现象 | 排查方式 |
| --- | --- |
| 页面提示 `MockLLM 占位` | 检查 `.env` 中 `LLM_BASE_URL` 与 `LLM_API_KEY` 是否非空且未被注释；本地 Ollama 需设 `LLM_ALLOW_EMPTY_KEY=true` 或使用 `host.docker.internal` |
| `llm-check` 报超时或 403 | 国内模型（DeepSeek / 通义 / 硅基流动 / 智谱）请确认域名已在 `NO_PROXY` 中；海外模型（Gemini / OpenAI）需配置 `HTTP_PROXY` / `HTTPS_PROXY` |
| `llm-check` 报 HTTP 400（JSON 相关） | 确认 `LLM_RESPONSE_FORMAT=none`（部分中转站不支持 `json_object` 参数） |
| 挂载 `./data` 权限拒绝 | 普通 rootful Docker 下容器运行用户为 UID `1000`（`appuser`），在 Linux 宿主机可执行 `mkdir -p data/personas && chown -R 1000:1000 data`；**Rootless Docker / Podman** 下 UID `1000` 会映射到 subuid，请改用命名卷（`bili_data:/data`）或在 `docker-compose.override.yml` 中加 `user: "0:0"`（rootless 下映射为当前宿主用户，并非真实 root） |
| 端口 `8791` 被占用 / `bind: permission denied`（Windows Hyper-V 保留段） | 在 `.env` 修改 `HOST_PORT=8792` 或更大端口（如 `18791`），重跑 `docker compose up -d` |
| 报错 `env_file.0 must be a string` | Docker Desktop / Compose 版本偏旧（`< v2.24`），请升级或先执行 `Copy-Item .env.example .env`（或 `cp .env.example .env`） |
| 环境变量或角色修改未生效 | Docker Desktop 点 **Restart** 不会重载新 `.env`，请重跑 `docker compose up -d` |
| 网页保存白名单后重启又变回去了 | 检查 `.env` 中是否填写了 `ALLOWED_MIDS=...`；留空或注释后才会长期以 Web 保存的 `config.json` 为准 |
