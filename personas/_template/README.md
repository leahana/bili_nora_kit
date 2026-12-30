# 新角色模板说明

本目录是创建新 B 站托管角色的空白脚手架。推荐使用 CLI 一键生成：

```bash
cd mvp
# 从空白模板创建（写入仓库 personas/ 或 DATA_DIR/personas/）
python3 main.py persona init my_bot --name "深夜读诗的莫莫" --short "莫莫"

# 或以诺儿菈为参考复制一份再改写
python3 main.py persona init my_bot --name "深夜读诗的莫莫" --from nora

# 校验角色包完整性
python3 main.py persona validate my_bot

# 导出合并了公共安全底线的单文件 System Prompt（供 OpenClaw / MCP 使用）
python3 main.py persona export-prompt my_bot
```

## 必填/推荐替换项

1. `persona.json`：改写 `id`、`display_name`、`short_name`、`bio`、`nickname_candidates`、`ai_disclosure_reply` 与配色 `theme`。
2. `SOUL.md`：只写角色性格、口吻与 Few-Shot 示例；防注入、红线与 JSON 输出契约由 `prompts/core_safety.md` 自动合并。
3. `avatar.jpg`（或 `.png` / `.webp`，同步更新 `avatar_file`）：推荐 `>= 512x512` 1:1 正方图。
4. `stickers/`：放置角色动态配图/贴纸（可选），Web 审核台角色卡面板会自动列出供下载。
