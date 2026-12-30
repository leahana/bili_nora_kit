# 创建与同步新角色指南（Persona Pack）

本框架将 **公共安全底线** 与 **角色设定资产** 彻底拆分：

- **公共层 `prompts/core_safety.md`**：指令优先级、防间接提示词注入、动作-来源强绑定、绝对红线与严格 JSON 输出契约。升级一次即可保护所有角色。
- **角色层 `personas/<id>/`**：只放该角色自己的 `persona.json`、`SOUL.md`、`avatar.jpg` 与可选 `stickers/`。

仓库自带两个目录：
- `personas/_template/`：新角色空白脚手架；
- `personas/nora/`：**「在放电子羊的诺儿菈」** 官方示例角色包，可直接运行或作为参考复制。

---

## 1. 一键创建新角色

### 本地 Python 环境

```bash
cd mvp

# 方案 A：从空白模板创建（推荐写入自定义目录 ./data/personas/，方便后续 git pull / 升级镜像）
python3 main.py persona init momo --name "深夜读诗的莫莫" --short "莫莫" --from _template --in-data

# 方案 B：参考诺儿菈复制一份再改写人设
python3 main.py persona init momo --name "深夜读诗的莫莫" --short "莫莫" --from nora --in-data

# 查看所有已发现角色
python3 main.py persona list

# 校验角色包完整性
python3 main.py persona validate momo
```

### Docker 环境

```bash
# 直接在容器内生成到宿主机挂载的 ./data/personas/momo/
docker compose exec bili-persona-bot python3 /app/mvp/main.py persona init momo --name "深夜读诗的莫莫" --short "莫莫" --from _template --in-data

# 校验
docker compose exec bili-persona-bot python3 /app/mvp/main.py persona validate momo
```

---

## 2. 角色目录字段说明

`personas/<id>/` 结构如下：

```text
personas/momo/
├── persona.json    # 结构化元信息（UI 标题、签名、候选昵称、主题色、MockLLM 话术、示例候选）
├── SOUL.md         # 角色性格、说话风格、场景口径与正反 Few-Shot 示例
├── avatar.jpg      # 头像原图（支持 .jpg / .jpeg / .png / .webp）
└── stickers/       # 可选：动态配图 / 贴纸目录，Web 角色卡会自动列出供下载
```

### `persona.json` 关键字段

| 字段 | 作用 |
| --- | --- |
| `id` | 角色唯一标识（仅允许小写字母、数字、`_`、`-`，1–32 位） |
| `display_name` | 完整账号名 / 角色名 |
| `short_name` | 审核台标题与提示词简称 |
| `tagline` | 一句话定位 |
| `nickname_candidates` | B 站起号时的备选昵称列表 |
| `bio` | 透明 AI 身份签名（Web 顶部「复制标准签名」直接使用） |
| `ai_disclosure_reply` | 被问“你是 AI 吗”时的占位/参考回复 |
| `generic_reply_template` | `MockLLM` 常规回复模板（支持 `{excerpt}`） |
| `dynamic_draft_prefix` | `MockLLM` 定时动态开头模板（支持 `{excerpt}`） |
| `soul_file` | 相对于角色目录的人设文件路径（默认 `SOUL.md`，禁止越界） |
| `avatar_file` / `avatar_download_name` | 头像文件名与点击下载时的文件名 |
| `avatar_crop_tip` | B 站圆形头像裁剪提示 |
| `stickers_dir` | 贴纸目录（默认 `stickers`） |
| `theme` | 审核台配色 HEX（`bg` / `accent` / `accent_soft` / `ink`） |
| `demo_candidates` | 可选：点「注入模拟样例」时加载的 5 条样例（留空则自动用角色名生成通用样例） |

---

## 3. 编写 `SOUL.md` 的建议

你只需写清 4 件事，安全护栏会自动从 `prompts/core_safety.md` 拼装进来：
1. **身份与视角**：角色是谁、语气距离感如何；
2. **表达习惯（去 AI 味）**：短句（15–60 字）、不复读标题、少用感叹号、信息不足就 `SKIP`；
3. **场景差异**：`COMMENT`（低打扰共鸣）、`REPLY`（接住问题）、`DYNAMIC`（60–180 字剪报）；
4. **正反 Few-Shot**：至少 1 条好评论、1 条好回复、1 条反例。

### 同步导出给 OpenClaw / `bilibili-mcp`

如果你同时在别的工具里使用同一个角色，可一键导出**已合并公共安全底线**的单文件 Prompt：

```bash
# Linux / macOS
cd mvp
python3 main.py persona export-prompt momo -o /tmp/momo_system_prompt.md
```

```powershell
# Windows PowerShell
cd mvp
python main.py persona export-prompt momo -o .\momo_system_prompt.md
```

---

## 4. 启动与多角色数据隔离

通过环境变量 `PERSONA=<id>` 切换角色（支持从 `./data/personas/` 与仓库 `personas/` 自动搜索，自定义目录优先）：

```bash
# Linux / macOS 本地 Python
PERSONA=momo python3 main.py serve --port 8792

# 或指定任意外部绝对路径
PERSONA_DIR=/path/to/my_persona python3 main.py serve --port 8792
```

```powershell
# Windows PowerShell 本地 Python
$env:PERSONA="momo"; python main.py serve --port 8792
```

> 若通过 Docker 切换角色，修改 `.env` 中的 `PERSONA=momo` 后请执行 `docker compose up -d`（在 Docker Desktop 里仅点 Restart 不会重载新环境变量）。

当 `db_path` 为 `"auto"`（默认模板值）时，不同角色自动使用独立数据库文件：
- `nora` → `data/nora_queue.db`
- `momo` → `data/momo_queue.db`

任务队列、配额计数、熔断状态与 **Diff 校准记忆** 彼此完全隔离，互不串台。

Docker 并发跑多个角色只需在 `docker-compose.yml` 中复制一个 service，改 `container_name`、`PERSONA` 与 `HOST_PORT`（如 `127.0.0.1:8792:8791`）即可。
