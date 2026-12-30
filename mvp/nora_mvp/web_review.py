from __future__ import annotations

import html as html_lib
import json
import secrets
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .collector import BiliReadOnlyCollector
from .config import BUILTIN_PERSONAS_DIR, save_runtime_settings
from .persona import discover_personas
from .pipeline import NoraPipeline


HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>__PAGE_TITLE__</title>
<style>
  :root {
    --bg: __THEME_BG__;
    --panel: #fffdf7;
    --ink: __THEME_INK__;
    --muted: #766066;
    --mint: __THEME_ACCENT__;
    --mint-soft: __THEME_ACCENT_SOFT__;
    --amber: #e2b857;
    --danger: #c85c5c;
    --danger-soft: #fbe8e8;
    --ok: #3a8f73;
    --ok-soft: #e2f5ee;
    --border: #4a2d36;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.5;
  }
  header {
    background: var(--panel);
    border-bottom: 3px solid var(--border);
    padding: 14px 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand img, .avatar-fallback {
    width: 48px; height: 48px; border-radius: 50%;
    border: 2px solid var(--border); background: var(--mint-soft);
  }
  .brand img { image-rendering: pixelated; }
  .avatar-fallback {
    display: flex; align-items: center; justify-content: center;
    font-size: 20px; font-weight: 700; color: var(--ink);
  }
  .hint-bar {
    display: none; margin: -8px 0 16px; padding: 8px 12px;
    background: #fdf3d7; border: 1.5px solid #d4a644; border-radius: 8px;
    font-size: 12px; color: #6a4c10;
  }
  .brand h1 { margin: 0; font-size: 18px; }
  .brand p { margin: 0; font-size: 12px; color: var(--muted); }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  button {
    font: inherit; font-size: 13px; font-weight: 600;
    border: 2px solid var(--border); border-radius: 8px;
    padding: 6px 12px; cursor: pointer;
    background: var(--panel); color: var(--ink);
    box-shadow: 0 2px 0 var(--border);
    transition: transform .05s;
  }
  button:active { transform: translateY(1px); box-shadow: 0 1px 0 var(--border); }
  button.primary { background: var(--mint); }
  button.ok { background: var(--ok-soft); color: var(--ok); }
  button.warn { background: #fdf3d7; color: #7a5812; }
  button.danger { background: var(--danger-soft); color: var(--danger); }
  main { max-width: 1080px; margin: 20px auto; padding: 0 20px 40px; }
  .stats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: 12px; margin-bottom: 18px;
  }
  .stat {
    background: var(--panel); border: 2px solid var(--border);
    border-radius: 10px; padding: 12px 14px;
    box-shadow: 0 3px 0 rgba(60,38,45,0.12);
  }
  .stat .label { font-size: 12px; color: var(--muted); }
  .stat .val { font-size: 20px; font-weight: 700; margin-top: 2px; }
  .badge {
    display: inline-block; font-size: 11px; font-weight: 700;
    padding: 2px 8px; border-radius: 999px; border: 1.5px solid var(--border);
    margin-right: 6px;
  }
  .badge.dry { background: #fdf3d7; }
  .badge.live { background: var(--danger-soft); color: var(--danger); }
  .badge.COMMENT { background: #e3f0ff; }
  .badge.REPLY { background: var(--mint-soft); }
  .badge.DYNAMIC { background: #f3e8ff; }
  .badge.low { background: var(--ok-soft); color: var(--ok); }
  .badge.medium { background: #fdf3d7; }
  .badge.high { background: var(--danger-soft); color: var(--danger); }
  .badge.SHADOWBANNED, .badge.SEND_FAILED { background: var(--danger-soft); color: var(--danger); }
  .badge.SENT { background: var(--ok-soft); color: var(--ok); }
  .badge.APPROVED { background: #e3f0ff; }
  .circuit-banner {
    background: var(--danger-soft); border: 2px solid var(--danger);
    color: var(--danger); border-radius: 10px; padding: 10px 14px;
    margin-bottom: 16px; display: none; justify-content: space-between;
    align-items: center; gap: 12px;
  }
  .collect-bar {
    background: var(--panel); border: 2px solid var(--border);
    border-radius: 12px; padding: 12px 14px; margin-bottom: 16px;
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
    box-shadow: 0 3px 0 rgba(60,38,45,0.1);
  }
  .collect-bar input {
    flex: 1 1 280px; font: inherit; font-size: 13px;
    border: 2px solid var(--border); border-radius: 8px; padding: 6px 10px;
    background: #fff; color: var(--ink);
  }
  .settings-panel {
    display: none; background: var(--panel); border: 2px solid var(--border);
    border-radius: 12px; padding: 14px 16px; margin-bottom: 16px;
    box-shadow: 0 3px 0 rgba(60,38,45,0.1);
  }
  .settings-panel.open { display: block; }
  .settings-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 12px; margin-top: 10px;
  }
  .settings-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 8px; }
  .settings-panel input[type="text"], .settings-panel input[type="number"], .settings-panel select {
    font: inherit; font-size: 13px; border: 2px solid var(--border);
    border-radius: 8px; padding: 5px 8px; background: #fff; color: var(--ink);
  }
  .chip {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12px; font-weight: 600; background: var(--mint-soft);
    border: 1.5px solid var(--border); border-radius: 999px; padding: 2px 10px;
  }
  .chip button {
    border: none; box-shadow: none; background: transparent; padding: 0 2px;
    font-size: 14px; line-height: 1; color: var(--danger);
  }
  .bv-link { color: #2b6cb0; text-decoration: none; font-weight: 700; }
  .bv-link:hover { text-decoration: underline; }
  details.summary-fold { margin-top: 4px; }
  details.summary-fold summary { cursor: pointer; font-size: 13px; list-style: none; }
  details.summary-fold summary::-webkit-details-marker { display: none; }
  .char-count { font-size: 12px; color: var(--muted); text-align: right; margin-top: 4px; }
  .char-count.warn { color: #9a6b12; font-weight: 700; }
  .char-count.over { color: var(--danger); font-weight: 700; }
  .regen-bar {
    display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
    margin-top: 8px; padding-top: 8px; border-top: 1px dashed #d8d0cd;
  }
  .regen-bar input {
    flex: 1 1 260px; font: inherit; font-size: 12px;
    border: 1.5px solid #bfaead; border-radius: 6px; padding: 5px 8px;
    background: #fff; color: var(--ink);
  }
  .mem-item {
    border: 1.5px solid #d4c6c2; border-radius: 8px; padding: 8px 10px;
    margin-top: 8px; background: #fff; font-size: 12px;
  }
  .mem-item.disabled { opacity: 0.55; }
  .mem-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .sticker-grid {
    display: flex; flex-wrap: wrap; gap: 10px; margin-top: 8px;
  }
  .sticker-card {
    background: #fff; border: 1.5px solid #d4c6c2; border-radius: 8px;
    padding: 6px; text-align: center; width: 104px; font-size: 11px;
  }
  .sticker-card img {
    width: 88px; height: 88px; object-fit: cover; border-radius: 6px;
    display: block; margin: 0 auto 4px;
  }
  .code-line {
    background: #f4f7f5; border: 1.5px solid #d4c6c2; border-radius: 6px;
    padding: 6px 8px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px; word-break: break-all; margin-top: 6px;
  }
  .tabs { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
  .tab.active { background: var(--ink); color: var(--panel); }
  .card {
    background: var(--panel); border: 2px solid var(--border);
    border-radius: 12px; padding: 14px 16px; margin-bottom: 12px;
    box-shadow: 0 3px 0 rgba(60,38,45,0.1);
  }
  .card-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; align-items: center; }
  .meta { font-size: 12px; color: var(--muted); }
  .context {
    margin: 8px 0; padding: 8px 10px; background: #f4f7f5;
    border-left: 3px solid var(--mint); border-radius: 4px; font-size: 13px;
  }
  .warn-box {
    margin: 6px 0; padding: 6px 10px; background: #fdf3d7;
    border: 1.5px solid #d4a644; border-radius: 6px; font-size: 12px;
  }
  textarea {
    width: 100%; min-height: 68px; font: inherit; font-size: 14px;
    border: 2px solid var(--border); border-radius: 8px; padding: 8px 10px;
    background: #fff; color: var(--ink); margin-top: 8px; resize: vertical;
  }
  .card-foot { display: flex; justify-content: space-between; align-items: center; margin-top: 10px; gap: 8px; flex-wrap: wrap; }
  .toast {
    position: fixed; right: 20px; bottom: 20px;
    background: var(--ink); color: var(--panel);
    padding: 10px 14px; border-radius: 8px; font-size: 13px;
    opacity: 0; pointer-events: none; transition: opacity .2s;
  }
  .toast.show { opacity: 1; }
  .events {
    margin-top: 24px; background: var(--panel); border: 2px solid var(--border);
    border-radius: 12px; padding: 14px 16px;
  }
  .event-row { font-size: 12px; padding: 5px 0; border-bottom: 1px dashed #d8d0cd; display: flex; gap: 10px; }
  .event-row:last-child { border-bottom: none; }
  .empty { text-align: center; padding: 28px; color: var(--muted); background: var(--panel); border: 2px dashed #c8bcbd; border-radius: 12px; }
</style>
</head>
<body>
<header>
  <div class="brand">
    __AVATAR_HTML__
    <div>
      <h1 id="brandTitle">__SHORT_NAME__・B站 AI 审核台</h1>
      <p id="modeDesc">加载中...</p>
    </div>
  </div>
  <div class="actions">
    <button type="button" onclick="togglePersona()">🪪 角色卡</button>
    __AVATAR_DL_HTML__
    <button type="button" onclick="copyBio()">📋 复制标准签名</button>
    <button type="button" onclick="toggleSettings()">⚙ 白名单与模型</button>
    <button type="button" onclick="toggleMemory()">🧠 校准记忆</button>
    <button title="若已接入真实模型，会调用模型生成示例草稿（消耗少量 token）" onclick="seedDemo()">注入模拟样例</button>
    <button class="primary" onclick="dispatchNow()">模拟归档已批 (DryRun)</button>
    <button class="warn" onclick="verifyNow()">匿名回查</button>
    <button onclick="refreshAll()">刷新</button>
  </div>
</header>
<main>
  <div id="circuitBanner" class="circuit-banner">
    <span id="circuitText"></span>
    <button class="danger" onclick="resetCircuit()">重置熔断</button>
  </div>
  <div class="collect-bar">
    <strong style="font-size:13px;">📡 B站只读采集 (bili-cli)：</strong>
    <input id="bvidInput" type="text" placeholder="粘贴任意 B站 BV 号或视频链接，只读拉取标题/热评并生成 __SHORT_NAME__ 草稿..." onkeydown="if(event.key==='Enter')collectBvid()" />
    <button class="primary" id="btnCollectBv" onclick="collectBvid()">只读试采 BV</button>
    <button onclick="collectMode('whitelist')">巡检白名单 UP</button>
    <button onclick="collectMode('inbox')">拉取收件箱</button>
  </div>
  <div id="biliMissingHint" class="hint-bar">
    当前环境尚未安装 <code>bili-agent</code>（<code>bili</code> 命令），B 站只读采集暂不可用。可先点右上角「注入模拟样例」体验完整流程；如需开启采集，请使用 <code>INSTALL_BILI_CLI=true</code> 重新构建镜像或本机运行 <code>pip install bili-agent</code>。
  </div>
  <section id="personaPanel" class="settings-panel">
    <div class="card-head">
      <strong>🪪 当前角色卡与开号素材</strong>
      <span id="personaBadge" class="badge dry">加载中</span>
    </div>
    <div id="personaBody" class="meta" style="margin-top:8px;">正在读取角色包信息...</div>
  </section>
  <section id="settingsPanel" class="settings-panel">
    <div class="card-head">
      <strong>⚙ 白名单与模型设置</strong>
      <span class="badge dry">写操作已锁定只读 (dry_run: true · Web 不可解锁)</span>
    </div>
    <div class="settings-grid">
      <div>
        <div class="meta">限定 UP 主白名单 (`allowed_mids`)：</div>
        <div id="midEnvWarn" class="warn-box" style="display:none;">⚠ 当前白名单受环境变量 <code>ALLOWED_MIDS</code> 覆盖：网页保存仅在本次运行生效，重启后将恢复为环境变量值（清空或注释 <code>ALLOWED_MIDS</code> 后可长期由网页维护）。</div>
        <div id="midChips" class="settings-row"></div>
        <div class="settings-row">
          <input id="newMidInput" type="text" placeholder="输入 UP 主数字 UID..." style="width:170px;" onkeydown="if(event.key==='Enter')addMidChip()" />
          <button type="button" onclick="addMidChip()">+ 添加</button>
          <button type="button" class="primary" onclick="syncFollowing()">🔄 从 B站关注同步</button>
        </div>
        <div id="syncNote" class="meta" style="margin-top:6px;"></div>
      </div>
      <div>
        <div class="meta">当前模型后端（API Key 与 Base URL 仅通过 `.env` / 容器环境变量配置）：</div>
        <div id="llmStatusBox" class="code-line" style="margin-top:6px;">加载中...</div>
        <div class="settings-row" style="margin-top:8px;">
          <button type="button" id="btnTestLlm" onclick="testLlmConnection()">🔌 测试模型连通性</button>
          <span id="llmTestResult" class="meta"></span>
        </div>
        <div id="agyModelWrap" style="margin-top:10px;display:none;">
          <div class="meta">沙箱 `agy` 模型选择：</div>
          <div class="settings-row">
            <select id="modelSelect"></select>
          </div>
        </div>
        <div class="settings-row" style="margin-top:10px;">
          <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;">
            <input id="frameToggle" type="checkbox" /> 缺字幕时自动稀疏抽帧看图（当前仅 agy_cli 支持）
          </label>
          <label style="font-size:13px;display:inline-flex;align-items:center;gap:4px;">
            帧数 <input id="frameCountInput" type="number" min="2" max="12" style="width:62px;" />
          </label>
        </div>
        <div class="settings-row" style="margin-top:8px;">
          <label style="font-size:13px;display:inline-flex;align-items:center;gap:6px;">
            <input id="diffMemToggle" type="checkbox" /> 启用 Diff 校准记忆（生成时注入最多 3 条近期经验）
          </label>
        </div>
      </div>
    </div>
    <div class="settings-row" style="justify-content:flex-end;margin-top:12px;">
      <button type="button" class="ok" onclick="saveSettings()">💾 保存设置</button>
    </div>
  </section>
  <section id="memoryPanel" class="settings-panel">
    <div class="card-head">
      <strong>🧠 校准记忆（Diff 反馈闭环）</strong>
      <span class="meta">仅记录主人改稿/驳回/手动经验，绝不存外部评论原文（防记忆投毒）</span>
    </div>
    <div class="settings-row">
      <select id="memKindSelect">
        <option value="COMMENT">COMMENT</option>
        <option value="REPLY">REPLY</option>
      </select>
      <input id="memTagInput" type="text" placeholder="标签（例：事实不准）" style="width:130px;" />
      <input id="memNoteInput" type="text" placeholder="新增一条校准经验法则（例：别凭稀疏抽帧臆测单次数量）..." style="flex:1 1 280px;" onkeydown="if(event.key==='Enter')addManualMemory()" />
      <button type="button" class="primary" onclick="addManualMemory()">+ 添加记忆</button>
    </div>
    <div id="memoryList" style="margin-top:8px;"></div>
  </section>
  <section id="stats" class="stats"></section>
  <div class="tabs">
    <button class="tab active" data-filter="PENDING" onclick="setFilter(this, 'PENDING')">待审</button>
    <button class="tab" data-filter="APPROVED" onclick="setFilter(this, 'APPROVED')">已批准待发</button>
    <button class="tab" data-filter="SENT,SHADOWBANNED" onclick="setFilter(this, 'SENT,SHADOWBANNED')">已发送/回查</button>
    <button class="tab" data-filter="REJECTED,SKIPPED,SEND_FAILED" onclick="setFilter(this, 'REJECTED,SKIPPED,SEND_FAILED')">已跳过/拦截/失败</button>
    <button class="tab" data-filter="" onclick="setFilter(this, '')">全部</button>
  </div>
  <section id="taskList"></section>
  <section class="events">
    <h3 style="margin:0 0 8px;font-size:14px;">最近审计日志</h3>
    <div id="eventList"></div>
  </section>
</main>
<div id="toast" class="toast"></div>
<script>
const CSRF_TOKEN = "__CSRF_TOKEN__";
let currentPersona = __PERSONA_JSON__;
let currentFilter = "PENDING";
let uiState = { whitelistMids: [], settings: { max_chars_comment: 80, max_chars_dynamic: 220 }, llm: {} };
let midNames = {};

function esc(str) {
  return String(str ?? "").replace(/[&<>"']/g, s => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
  }[s]));
}

function safeBvidLink(bvid) {
  const s = String(bvid || "").trim();
  if (/^BV1[0-9A-Za-z]{9}$/.test(s)) {
    return `<a class="bv-link" href="https://www.bilibili.com/video/${esc(s)}" target="_blank" rel="noopener noreferrer">${esc(s)} ↗</a>`;
  }
  return s ? esc(s) : "";
}

function togglePersona() {
  const panel = document.getElementById("personaPanel");
  panel.classList.toggle("open");
  if (panel.classList.contains("open")) {
    loadPersonaPanel();
  }
}

async function loadPersonaPanel() {
  const body = document.getElementById("personaBody");
  const badge = document.getElementById("personaBadge");
  try {
    const data = await (await fetch("/api/persona")).json();
    const p = data.active || currentPersona;
    currentPersona = p;
    badge.textContent = `${p.id} · ${p.is_legacy ? "旧版兼容" : (p.is_custom ? "自定义角色" : "内置示例")}`;
    const nicks = (p.nickname_candidates || []).map(n => `<span class="chip">${esc(n)}</span>`).join(" ") || '<span class="meta">未设置</span>';
    const stickers = (p.stickers || []).map(st => `
      <div class="sticker-card">
        <img src="${esc(st.url)}" alt="${esc(st.name)}" />
        <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(st.name)}</div>
        <a href="${esc(st.url)}" download="${esc(st.name)}" style="font-size:11px;">下载</a>
      </div>
    `).join("");
    const discovered = (data.personas || []).map(it =>
      `<span class="chip">${esc(it.display_name)} (${esc(it.id)}${it.id === p.id ? " · 当前" : ""})</span>`
    ).join(" ");
    const cmds = data.commands || {};
    body.innerHTML = `
      <div class="settings-grid">
        <div>
          <div><strong>显示名：</strong>${esc(p.display_name)} <span class="meta">(${esc(p.tagline || "")})</span></div>
          <div style="margin-top:6px;"><strong>候选昵称：</strong><div class="settings-row" style="margin-top:4px;">${nicks}</div></div>
          <div style="margin-top:8px;"><strong>标准透明签名：</strong><div class="code-line">${esc(p.bio || "（未配置）")}</div></div>
          <div style="margin-top:6px;"><strong>头像裁剪提示：</strong>${esc(p.avatar_crop_tip || "")}</div>
        </div>
        <div>
          <div><strong>已发现角色包（通过 <code>PERSONA=&lt;id&gt;</code> 切换）：</strong><div class="settings-row" style="margin-top:4px;">${discovered || '<span class="meta">无</span>'}</div></div>
          <div style="margin-top:8px;"><strong>一键创建新角色：</strong><div class="code-line">${esc(cmds.init || "")}</div></div>
          <div style="margin-top:6px;"><strong>导出合并版 System Prompt（供 OpenClaw / MCP）：</strong><div class="code-line">${esc(cmds.export || "")}</div></div>
        </div>
      </div>
      ${stickers ? `<div style="margin-top:10px;"><strong>角色贴纸 / 配图（${(p.stickers || []).length} 张）：</strong><div class="sticker-grid">${stickers}</div></div>` : ""}
    `;
  } catch (e) {
    body.innerHTML = `<div class="meta">角色信息加载失败: ${esc(e.message)}</div>`;
  }
}

function toggleSettings() {
  document.getElementById("settingsPanel").classList.toggle("open");
}

function toggleMemory() {
  const panel = document.getElementById("memoryPanel");
  panel.classList.toggle("open");
  if (panel.classList.contains("open")) {
    loadMemories();
  }
}

async function loadMemories() {
  const box = document.getElementById("memoryList");
  try {
    const data = await (await fetch("/api/memory")).json();
    const items = data.items || [];
    if (!items.length) {
      box.innerHTML = '<div class="meta">暂无校准记忆。你修改草稿后点批准/手动发，或驳回填写原因时会自动沉淀到这里～</div>';
      return;
    }
    box.innerHTML = items.map(m => `
      <div class="mem-item ${m.enabled ? "" : "disabled"}">
        <div class="mem-head">
          <div>
            <span class="badge ${esc(m.kind)}">${esc(m.kind)}</span>
            <span class="badge dry">${esc(m.feedback_type)}${m.reason_tag ? " · " + esc(m.reason_tag) : ""}</span>
            <strong>#${m.id}</strong>
            ${m.source_mid ? `<span class="meta">MID:${m.source_mid}</span>` : ""}
            <span class="meta">${fmtTime(m.created_at)}</span>
          </div>
          <div class="actions">
            <button type="button" onclick="toggleMemoryItem(${m.id}, ${m.enabled ? "false" : "true"})">${m.enabled ? "停用" : "启用"}</button>
            <button type="button" class="danger" onclick="deleteMemoryItem(${m.id})">删除</button>
          </div>
        </div>
        ${m.original_draft ? `<div style="margin-top:4px;"><span class="meta">原稿：</span>${esc(m.original_draft)}</div>` : ""}
        ${m.final_draft ? `<div style="margin-top:2px;"><span class="meta">终稿：</span>${esc(m.final_draft)}</div>` : ""}
        ${m.note ? `<div style="margin-top:2px;"><strong>要点：</strong>${esc(m.note)}</div>` : ""}
      </div>
    `).join("");
  } catch (e) {
    box.innerHTML = `<div class="meta">加载失败: ${esc(e.message)}</div>`;
  }
}

async function addManualMemory() {
  const noteInp = document.getElementById("memNoteInput");
  const tagInp = document.getElementById("memTagInput");
  const kind = document.getElementById("memKindSelect").value;
  const note = (noteInp.value || "").trim();
  if (!note) {
    toast("请先填写经验法则内容");
    return;
  }
  try {
    await apiPost("/api/memory", { kind, reason_tag: (tagInp.value || "").trim(), note });
    noteInp.value = "";
    tagInp.value = "";
    toast("已新增校准记忆");
    await Promise.all([loadMemories(), loadStatus()]);
  } catch (e) {
    toast("添加失败: " + e.message);
  }
}

async function toggleMemoryItem(id, enabled) {
  try {
    await apiPost(`/api/memory/${id}/toggle`, { enabled });
    toast(`记忆 #${id} 已${enabled ? "启用" : "停用"}`);
    await Promise.all([loadMemories(), loadStatus()]);
  } catch (e) {
    toast("操作失败: " + e.message);
  }
}

async function deleteMemoryItem(id) {
  try {
    await apiPost(`/api/memory/${id}/delete`);
    toast(`已删除记忆 #${id}`);
    await Promise.all([loadMemories(), loadStatus()]);
  } catch (e) {
    toast("删除失败: " + e.message);
  }
}

function renderSettingsPanel() {
  const chips = document.getElementById("midChips");
  const mids = uiState.whitelistMids || [];
  chips.innerHTML = mids.length
    ? mids.map(m => {
        const label = midNames[m] ? `${esc(midNames[m])} (${m})` : String(m);
        return `<span class="chip">${label}<button type="button" title="移除" onclick="removeMidChip(${m})">×</button></span>`;
      }).join("")
    : '<span class="meta">当前为空（将拦截所有白名单视频）</span>';

  const envWarn = document.getElementById("midEnvWarn");
  if (envWarn) envWarn.style.display = uiState.whitelistEnvLocked ? "block" : "none";
  const biliHint = document.getElementById("biliMissingHint");
  if (biliHint) biliHint.style.display = (uiState.biliCli && uiState.biliCli.installed === false) ? "block" : "none";
  const agyWrap = document.getElementById("agyModelWrap");
  const llm = uiState.llm || {};
  const isAgy = llm.provider === "agy_cli";
  if (agyWrap) agyWrap.style.display = isAgy ? "block" : "none";
  const llmBox = document.getElementById("llmStatusBox");
  if (llmBox) {
    const keyState = isAgy
      ? "本机 CLI 登录"
      : (llm.key_configured ? "API Key 已配置" : (llm.allow_empty_key ? "本地免 Key" : "未配置 Key（回退 MockLLM）"));
    const hostPart = llm.base_url_host ? ` · ${llm.base_url_host}` : "";
    llmBox.textContent = `${llm.provider || "unknown"} / ${llm.model || "-"}${hostPart} · ${keyState}`;
  }

  const sel = document.getElementById("modelSelect");
  const allowed = (uiState.settings && uiState.settings.allowed_agy_models) || ["gemini-helium-high"];
  const curModel = (uiState.settings && uiState.settings.agy_model) || allowed[0];
  sel.innerHTML = allowed.map(m => `<option value="${esc(m)}" ${m === curModel ? "selected" : ""}>${esc(m)}</option>`).join("");
  document.getElementById("frameToggle").checked = !!(uiState.settings && uiState.settings.enable_frame_preview);
  document.getElementById("frameCountInput").value = (uiState.settings && uiState.settings.frame_count) || 6;
  document.getElementById("diffMemToggle").checked = !!(uiState.settings && uiState.settings.enable_diff_memory !== false);
}

async function testLlmConnection() {
  const btn = document.getElementById("btnTestLlm");
  const out = document.getElementById("llmTestResult");
  if (btn) btn.disabled = true;
  if (out) out.textContent = "正在发送合成测试请求...";
  try {
    const r = await apiPost("/api/llm/test");
    if (out) out.textContent = r.ok ? `✅ ${r.message}` : `⚠ ${r.message}`;
    toast(r.ok ? `模型连通正常 (${r.latency_ms} ms)` : `模型未就绪：${r.message}`);
  } catch (e) {
    if (out) out.textContent = `❌ ${e.message}`;
    toast("测试失败: " + e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function addMidChip() {
  const inp = document.getElementById("newMidInput");
  const raw = (inp.value || "").trim();
  if (!/^\\d{3,20}$/.test(raw)) {
    toast("请输入纯数字 UP 主 UID");
    return;
  }
  const num = Number(raw);
  if (!uiState.whitelistMids.includes(num)) {
    uiState.whitelistMids.push(num);
    uiState.whitelistMids.sort((a, b) => a - b);
    renderSettingsPanel();
  }
  inp.value = "";
}

function removeMidChip(mid) {
  uiState.whitelistMids = (uiState.whitelistMids || []).filter(m => m !== mid);
  renderSettingsPanel();
}

async function saveSettings() {
  try {
    const payload = {
      allowed_mids: uiState.whitelistMids,
      enable_frame_preview: document.getElementById("frameToggle").checked,
      frame_count: Number(document.getElementById("frameCountInput").value || 6),
      enable_diff_memory: document.getElementById("diffMemToggle").checked,
    };
    if ((uiState.llm || {}).provider === "agy_cli") {
      payload.agy_model = document.getElementById("modelSelect").value;
    }
    const r = await apiPost("/api/settings", payload);
    toast(`设置已保存：白名单 ${r.whitelist_mids.length} 位`);
    await refreshAll();
  } catch (e) {
    toast("保存失败: " + e.message);
  }
}

async function syncFollowing() {
  const note = document.getElementById("syncNote");
  note.textContent = "正在只读拉取 B 站关注列表...";
  try {
    const r = await apiPost("/api/whitelist/sync");
    (r.items || []).forEach(it => { midNames[it.mid] = it.name; });
    uiState.whitelistMids = r.whitelist_mids || [];
    renderSettingsPanel();
    const names = (r.items || []).map(it => `${it.name}(${it.mid})`).join("、");
    note.textContent = names ? `已同步 ${r.total} 位：${names}` : "关注列表为空";
    toast(`已从 B 站关注同步 ${r.total} 位 UP 主`);
    await refreshAll();
  } catch (e) {
    note.textContent = "同步失败: " + e.message;
    toast("同步失败: " + e.message);
  }
}

function updateCharCount(id, kind) {
  const ta = document.getElementById("txt-" + id);
  const cc = document.getElementById("cc-" + id);
  if (!ta || !cc) return;
  const len = ta.value.trim().length;
  const hardMax = kind === "DYNAMIC"
    ? ((uiState.settings && uiState.settings.max_chars_dynamic) || 220)
    : ((uiState.settings && uiState.settings.max_chars_comment) || 80);
  const softMax = kind === "DYNAMIC" ? 180 : 60;
  cc.textContent = `${len} / ${softMax} 字（硬上限 ${hardMax}）`;
  cc.className = "char-count" + (len > hardMax ? " over" : (len > softMax ? " warn" : ""));
}

function fmtTime(ts) {
  if (!ts) return "-";
  return new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false });
}

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2600);
}

async function apiPost(path, body = {}) {
  const resp = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF_TOKEN },
    body: JSON.stringify(body),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || ("HTTP " + resp.status));
  return data;
}

function setFilter(btn, filter) {
  currentFilter = filter;
  document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  loadTasks();
}

async function refreshAll() {
  await Promise.all([loadStatus(), loadTasks(), loadEvents()]);
}

async function loadStatus() {
  const s = await (await fetch("/api/status")).json();
  const modeBadge = s.dry_run
    ? '<span class="badge dry">只读采集 + 手动发布模式 (DRY-RUN 零自动写B站)</span>'
    : '<span class="badge live">LIVE 真实写模式</span>';
  const llmTag = s.llm_provider || (s.llm_configured ? "LLM 已连接" : "MockLLM 占位");
  const biliTag = s.bili_cli ? ` · bili-cli: ${s.bili_cli.mode}` : "";
  document.getElementById("modeDesc").innerHTML = `${modeBadge} ${esc(llmTag + biliTag)} · 白名单 MID: ${esc((s.whitelist_mids || []).join(", ") || "无")}`;

  const cb = document.getElementById("circuitBanner");
  if (s.circuit && s.circuit.is_open) {
    cb.style.display = "flex";
    document.getElementById("circuitText").textContent =
      `熔断开启中（剩余 ${s.circuit.remaining_seconds}s）：${s.circuit.reason}`;
  } else {
    cb.style.display = "none";
  }

  if (s.persona) {
    currentPersona = s.persona;
  }
  uiState.llm = s.llm || uiState.llm;
  const c = s.counts || {};
  const q = s.quotas || {};
  uiState.whitelistMids = [...(s.whitelist_mids || [])];
  uiState.whitelistEnvLocked = !!s.whitelist_env_locked;
  uiState.biliCli = s.bili_cli || null;
  uiState.settings = s.settings || uiState.settings;
  renderSettingsPanel();
  document.getElementById("stats").innerHTML = `
    <div class="stat"><div class="label">待审 / 已批待发</div><div class="val">${c.PENDING || 0} / ${c.APPROVED || 0}</div></div>
    <div class="stat"><div class="label">本小时评论配额</div><div class="val">${q.comment_hour_used || 0} / ${q.comment_hour_limit || 0}</div></div>
    <div class="stat"><div class="label">今日评论配额</div><div class="val">${q.comment_day_used || 0} / ${q.comment_day_limit || 0}</div></div>
    <div class="stat"><div class="label">今日动态配额</div><div class="val">${q.dynamic_day_used || 0} / ${q.dynamic_day_limit || 0}</div></div>
    <div class="stat"><div class="label">疑似吞评 / 连续</div><div class="val">${c.SHADOWBANNED || 0} / ${s.circuit.shadowban_streak || 0}</div></div>
  `;
}

async function loadTasks() {
  const qs = currentFilter ? `?statuses=${encodeURIComponent(currentFilter)}` : "";
  const data = await (await fetch("/api/tasks" + qs)).json();
  const list = document.getElementById("taskList");
  if (!data.tasks.length) {
    list.innerHTML = '<div class="empty">当前筛选下没有任务～可点击右上角「注入模拟样例」体验完整流程。</div>';
    return;
  }
  const bvidCount = {};
  data.tasks.forEach(t => {
    if (t.bvid && (t.status === "PENDING" || t.status === "APPROVED")) {
      bvidCount[t.bvid] = (bvidCount[t.bvid] || 0) + 1;
    }
  });
  list.innerHTML = data.tasks.map(t => {
    const editable = t.status === "PENDING" || t.status === "APPROVED";
    const dupCount = t.bvid ? (bvidCount[t.bvid] || 0) : 0;
    const warnings = (t.guard_warnings || []).map(w => `<div class="warn-box">⚠ ${esc(w)}</div>`).join("");
    const err = t.error_msg ? `<div class="warn-box" style="background:#fbe8e8;border-color:#c85c5c;">${esc(t.error_msg)}</div>` : "";
    const sb = t.shadowban_status ? `<span class="meta">回查: ${esc(t.shadowban_status)}</span>` : "";
    const rawSum = String(t.context_summary || "");
    const shortSum = rawSum.length > 90 ? rawSum.slice(0, 90) + "…" : rawSum;
    const sumHtml = rawSum.length > 90
      ? `<details class="summary-fold"><summary><strong>摘要：</strong>${esc(shortSum)} <span class="meta">（点击展开全文）</span></summary><div style="margin-top:4px;">${esc(rawSum)}</div></details>`
      : (rawSum ? `<div><strong>摘要：</strong>${esc(rawSum)}</div>` : "");
    const curLen = String(t.final_text || "").trim().length;
    const hardMax = t.kind === "DYNAMIC" ? ((uiState.settings && uiState.settings.max_chars_dynamic) || 220) : ((uiState.settings && uiState.settings.max_chars_comment) || 80);
    const softMax = t.kind === "DYNAMIC" ? 180 : 60;
    const ccCls = curLen > hardMax ? " over" : (curLen > softMax ? " warn" : "");
    return `
      <div class="card">
        <div class="card-head">
          <div>
            <span class="badge ${esc(t.kind)}">${esc(t.kind)}</span>
            <span class="badge ${esc(t.risk_level)}">风险:${esc(t.risk_level)}</span>
            <span class="badge ${esc(t.status)}">${esc(t.status)}</span>
            <strong>#${t.id}</strong>
            <span class="meta">${esc(t.source_type)} · ${esc(t.source_name || "")} ${t.source_mid ? `(MID:${t.source_mid})` : ""} ${t.bvid ? `· ${safeBvidLink(t.bvid)}` : ""}</span>
          </div>
          <div class="meta">${fmtTime(t.created_at)} ${sb}</div>
        </div>
        <div class="context">
          ${t.parent_text ? `<div><strong>原评：</strong>${esc(t.parent_text)}</div>` : ""}
          ${sumHtml}
          <div class="meta" style="margin-top:4px;"><strong>AI理由：</strong>${esc(t.llm_reason)}</div>
        </div>
        ${warnings}
        ${err}
        ${editable
          ? `<textarea id="txt-${t.id}" oninput="updateCharCount(${t.id}, '${esc(t.kind)}')">${esc(t.final_text)}</textarea><div id="cc-${t.id}" class="char-count${ccCls}">${curLen} / ${softMax} 字（硬上限 ${hardMax}）</div>`
          : `<div style="padding:8px 2px;font-size:14px;">${esc(t.final_text || "（无草稿内容）")}</div>`
        }
        <div class="card-foot">
          <span class="meta">${t.remote_id ? `remote_id: ${esc(t.remote_id)}` : ""}</span>
          <div class="actions">
            ${(editable || t.final_text) ? `<button type="button" onclick="copyDraft(${t.id})">📋 复制草稿去手动发</button>` : ""}
            ${editable ? `
              <button type="button" class="primary" onclick="markManualSent(${t.id})">✅ 标记已手动发</button>
              <button class="ok" onclick="review(${t.id}, 'approve')">批准待发</button>
              ${dupCount > 1 ? `<button type="button" class="warn" onclick="dedupBvid(${t.id})">🧹 跳过同BV旧稿</button>` : ""}
              <button onclick="review(${t.id}, 'skip')">跳过</button>
              <button class="danger" onclick="review(${t.id}, 'reject')">驳回</button>
            ` : ""}
          </div>
        </div>
        <div class="regen-bar">
          <input id="note-${t.id}" type="text" placeholder="补录事实/纠正细节（例：放了四次不是一次4杀，地点在尽头房间），点右侧重生成..." onkeydown="if(event.key==='Enter')regenerate(${t.id})" />
          <button type="button" id="btn-regen-${t.id}" onclick="regenerate(${t.id})">🔄 补录重生成</button>
        </div>
      </div>
    `;
  }).join("");
}

async function loadEvents() {
  const data = await (await fetch("/api/events")).json();
  document.getElementById("eventList").innerHTML = data.events.map(e =>
    `<div class="event-row">
      <span class="meta" style="min-width:130px;">${fmtTime(e.created_at)}</span>
      <strong style="min-width:110px;">${esc(e.event_type)}</strong>
      <span>${esc(e.message)}</span>
    </div>`
  ).join("") || '<div class="meta">暂无日志</div>';
}

async function copyTextSafe(text, okMsg, sourceEl = null) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      toast(okMsg);
      return;
    } catch (_) {
      // Embedded webview / non-HTTPS may deny Clipboard API; fall through to execCommand.
    }
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.left = "-9999px";
  ta.style.top = "0";
  document.body.appendChild(ta);
  let ok = false;
  try {
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, text.length);
    ok = document.execCommand("copy");
  } catch (_) {
    ok = false;
  } finally {
    document.body.removeChild(ta);
  }
  if (ok) {
    toast(okMsg);
    return;
  }
  if (sourceEl && typeof sourceEl.select === "function") {
    sourceEl.focus();
    sourceEl.select();
    toast("已自动选中文本，直接按 Ctrl+C 即可复制～");
  } else {
    window.prompt("当前浏览器限制自动写入剪贴板，请按 Ctrl+C 复制：", text);
  }
}

function copyBio() {
  const bio = (currentPersona && currentPersona.bio) || "";
  if (!bio) {
    toast("当前角色尚未配置 bio 签名");
    return;
  }
  const name = (currentPersona && currentPersona.short_name) || "当前角色";
  copyTextSafe(bio, `已复制${name}标准透明签名，可直接粘贴到 B 站个人简介～`);
}

function copyDraft(id) {
  const el = document.getElementById("txt-" + id);
  const val = el ? el.value.trim() : "";
  if (!val) {
    toast("当前草稿为空，无法复制");
    return;
  }
  copyTextSafe(val, `已复制任务 #${id} 草稿，可切到 B 站手动粘贴发布～`, el);
}

async function review(id, action) {
  const el = document.getElementById("txt-" + id);
  const edited_text = el ? el.value : null;
  let reason_tag = "";
  let reason_note = "";
  if (action === "reject") {
    const raw = window.prompt("可选：填写驳回标签（事实不准 / AI味重 / 语气太跳 / 太长啰嗦 / 复读标题，留空跳过记录记忆）", "");
    if (raw === null) return;
    reason_tag = raw.trim().slice(0, 24);
  }
  try {
    const r = await apiPost(`/api/tasks/${id}/review`, { action, edited_text, reason_tag, reason_note });
    const memMsg = r.memory_recorded ? "（已沉淀校准记忆）" : "";
    toast(`任务 #${id} 已执行 ${action}${memMsg}`);
    await refreshAll();
    if (document.getElementById("memoryPanel").classList.contains("open")) {
      await loadMemories();
    }
  } catch (e) { toast("操作失败: " + e.message); }
}

async function regenerate(id) {
  const inp = document.getElementById("note-" + id);
  const note = (inp ? inp.value : "").trim();
  if (!note) {
    toast("请先填写补充事实或纠正提示");
    return;
  }
  const btn = document.getElementById("btn-regen-" + id);
  if (btn) btn.disabled = true;
  toast(`正在结合补充事实为 #${id} 重新生成草稿...`);
  try {
    const r = await apiPost(`/api/tasks/${id}/regenerate`, { note });
    if (inp) inp.value = "";
    const st = r.stats || {};
    toast(`重生成完成：待审+${st.enqueued || 0} / 跳过${st.skipped || 0} / 拦截${st.blocked || 0}`);
    await refreshAll();
  } catch (e) {
    toast("重生成失败: " + e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function markManualSent(id) {
  const el = document.getElementById("txt-" + id);
  const edited_text = el ? el.value : null;
  const rpid = window.prompt("可选：粘贴你刚在 B 站发出评论的数字 rpid（留空也可直接标记已手动发，以便计入配额）", "");
  if (rpid === null) return;
  try {
    const r = await apiPost(`/api/tasks/${id}/manual-sent`, { remote_id: rpid.trim(), edited_text });
    const memMsg = r.memory_recorded ? "（改稿已沉淀校准记忆）" : "";
    toast(`已标记任务 #${id} 为手动发布${memMsg}`);
    await refreshAll();
    if (document.getElementById("memoryPanel").classList.contains("open")) {
      await loadMemories();
    }
  } catch (e) {
    toast("标记失败: " + e.message);
  }
}

async function dedupBvid(id) {
  try {
    const r = await apiPost(`/api/tasks/${id}/dedup-bvid`);
    toast(`已跳过同视频下 ${r.skipped || 0} 条旧草稿`);
    await refreshAll();
  } catch (e) {
    toast("清理失败: " + e.message);
  }
}

async function seedDemo() {
  try {
    const r = await apiPost("/api/seed");
    toast(`注入完成：待审 ${r.enqueued} / 跳过 ${r.skipped} / 拦截 ${r.blocked} / 重复 ${r.duplicate}`);
    await refreshAll();
  } catch (e) { toast("注入失败: " + e.message); }
}

async function dispatchNow() {
  try {
    const r = await apiPost("/api/dispatch", { max_items: 1 });
    toast(r.messages.join("；") || "没有已批准待发的任务");
    await refreshAll();
  } catch (e) { toast("执行失败: " + e.message); }
}

async function verifyNow() {
  try {
    const r = await apiPost("/api/verify", { force_all: true });
    toast(`匿名回查：检查 ${r.checked} / 可见 ${r.visible} / 疑似吞评 ${r.hidden}${r.tripped ? "（已触发熔断！）" : ""}`);
    await refreshAll();
  } catch (e) { toast("回查失败: " + e.message); }
}

async function resetCircuit() {
  try {
    await apiPost("/api/circuit/reset");
    toast("熔断已重置");
    await refreshAll();
  } catch (e) { toast("重置失败: " + e.message); }
}

async function collectBvid() {
  const inp = document.getElementById("bvidInput");
  const raw = (inp.value || "").trim();
  if (!raw) { toast("请先输入 BV 号或 B 站视频链接"); return; }
  const btn = document.getElementById("btnCollectBv");
  btn.disabled = true;
  toast(`正在通过 bili-cli 只读拉取并生成${(currentPersona && currentPersona.short_name) || "角色"}草稿...`);
  try {
    const r = await apiPost("/api/collect", { mode: "bvid", bvid: raw });
    inp.value = "";
    const st = r.stats || {};
    toast(`采集成功 (${r.bvid})：待审+${st.enqueued || 0} / 跳过${st.skipped || 0} / 拦截${st.blocked || 0} / 重复${st.duplicate || 0}`);
    await refreshAll();
  } catch (e) {
    toast("只读采集提示: " + e.message);
  } finally {
    btn.disabled = false;
  }
}

async function collectMode(mode) {
  toast("正在执行只读采集...");
  try {
    const r = await apiPost("/api/collect", { mode });
    const st = r.stats || {};
    toast(`采集完成：新拉取 ${r.fetched || 0} 条，待审+${st.enqueued || 0} / 跳过${st.skipped || 0}`);
    await refreshAll();
  } catch (e) {
    toast(e.message);
  }
}

refreshAll();
</script>
</body>
</html>
"""


def _render_index_html(pipeline: NoraPipeline, csrf_token: str) -> bytes:
    persona = pipeline.cfg.persona
    pub = persona.to_public_dict()
    short_escaped = html_lib.escape(persona.short_name or persona.display_name, quote=True)
    title_escaped = html_lib.escape(f"{persona.short_name or persona.display_name} B站 AI 审核台 (MVP)", quote=True)
    avatar_url = html_lib.escape(pub["avatar_url"], quote=True) if pub["avatar_url"] else ""
    dl_name = html_lib.escape(persona.avatar_download_name, quote=True)
    initial_char = html_lib.escape((persona.short_name or persona.display_name or "?")[:1], quote=True)
    if avatar_url:
        avatar_html = f'<img id="brandAvatar" src="{avatar_url}" alt="{short_escaped}" onerror="this.style.display=\'none\'" />'
        avatar_dl_html = f'<a id="avatarDlLink" href="{avatar_url}" download="{dl_name}" style="text-decoration:none;"><button type="button">⬇ 下载头像原图</button></a>'
    else:
        avatar_html = f'<div class="avatar-fallback" title="{short_escaped}">{initial_char}</div>'
        avatar_dl_html = ""
    theme = pub["theme"]
    persona_json = json.dumps(pub, ensure_ascii=False).replace("</", "<\\/")
    rendered = (
        HTML_TEMPLATE
        .replace("__CSRF_TOKEN__", csrf_token)
        .replace("__PAGE_TITLE__", title_escaped)
        .replace("__SHORT_NAME__", short_escaped)
        .replace("__AVATAR_HTML__", avatar_html)
        .replace("__AVATAR_DL_HTML__", avatar_dl_html)
        .replace("__THEME_BG__", theme["bg"])
        .replace("__THEME_INK__", theme["ink"])
        .replace("__THEME_ACCENT__", theme["accent"])
        .replace("__THEME_ACCENT_SOFT__", theme["accent_soft"])
        .replace("__PERSONA_JSON__", persona_json)
    )
    return rendered.encode("utf-8")


def make_handler(
    pipeline: NoraPipeline,
    csrf_token: str,
    config_path: Path | None = None,
) -> type[BaseHTTPRequestHandler]:
    collector = BiliReadOnlyCollector(pipeline.cfg)
    cli_status_cache: dict[str, Any] = {"ts": 0.0, "val": None}

    def cached_cli_status() -> dict[str, Any]:
        now = time.monotonic()
        if cli_status_cache["val"] is None or (now - cli_status_cache["ts"]) > 30.0:
            cli_status_cache["val"] = collector.probe_cli_status()
            cli_status_cache["ts"] = now
        return cli_status_cache["val"]

    class ReviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 1024 * 1024:
                raise ValueError("Payload too large")
            if length == 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def _check_csrf(self) -> bool:
            return self.headers.get("X-CSRF-Token", "") == csrf_token

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                html = _render_index_html(pipeline, csrf_token)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                    "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
                )
                self.end_headers()
                self.wfile.write(html)
                return

            if parsed.path in {"/avatar.jpg", "/api/persona/avatar"}:
                ap = pipeline.cfg.persona.avatar_path
                if ap and ap.is_file():
                    data = ap.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", pipeline.cfg.persona.avatar_mime())
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Avatar not found"})
                return

            if parsed.path.startswith("/stickers/"):
                raw_name = unquote(parsed.path[len("/stickers/"):])
                found = pipeline.cfg.persona.safe_sticker_path(raw_name)
                if found is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Sticker not found"})
                    return
                sticker_path, mime = found
                data = sticker_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path == "/api/persona":
                discovered = discover_personas(pipeline.cfg.personas_dirs, builtin_dir=BUILTIN_PERSONAS_DIR)
                pid = pipeline.cfg.persona.id
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "active": pipeline.cfg.persona.to_public_dict(),
                        "personas": discovered,
                        "commands": {
                            "init": 'python3 main.py persona init my_bot --name "新角色名" --from _template',
                            "export": f"python3 main.py persona export-prompt {pid}",
                        },
                    },
                )
                return

            if parsed.path == "/api/status":
                snap = pipeline.status_snapshot()
                snap["bili_cli"] = cached_cli_status()
                self._send_json(HTTPStatus.OK, snap)
                return

            if parsed.path == "/api/tasks":
                qs = parse_qs(parsed.query)
                raw_statuses = qs.get("statuses", [""])[0].strip()
                statuses = [s.strip() for s in raw_statuses.split(",") if s.strip()] if raw_statuses else None
                tasks = [t.to_dict() for t in pipeline.db.list_tasks(statuses=statuses, limit=100)]
                self._send_json(HTTPStatus.OK, {"tasks": tasks})
                return

            if parsed.path == "/api/events":
                self._send_json(HTTPStatus.OK, {"events": pipeline.db.list_events(limit=40)})
                return

            if parsed.path == "/api/memory":
                self._send_json(HTTPStatus.OK, {"items": pipeline.db.list_feedback_memory(limit=100)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            if not self._check_csrf():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid CSRF token"})
                return

            parsed = urlparse(self.path)
            try:
                body = self._read_json()
                if parsed.path == "/api/seed":
                    self._send_json(HTTPStatus.OK, pipeline.seed_demo())
                    return

                if parsed.path == "/api/dispatch":
                    max_items = int(body.get("max_items", 1))
                    self._send_json(HTTPStatus.OK, pipeline.dispatch_approved(max_items=max_items))
                    return

                if parsed.path == "/api/verify":
                    force_all = bool(body.get("force_all", False))
                    self._send_json(HTTPStatus.OK, pipeline.verify_due_shadowbans(force_all=force_all))
                    return

                if parsed.path == "/api/circuit/reset":
                    pipeline.db.reset_circuit()
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if parsed.path == "/api/collect":
                    mode = str(body.get("mode", "whitelist")).strip()
                    if mode == "bvid":
                        res = collector.collect_bvid(pipeline, str(body.get("bvid", "")))
                    elif mode == "inbox":
                        res = collector.collect_inbox(pipeline, limit=int(body.get("limit", 5)))
                    else:
                        res = collector.collect_whitelist(pipeline, per_mid=int(body.get("per_mid", 2)))
                    if not res.get("ok"):
                        self._send_json(HTTPStatus.BAD_REQUEST, res)
                    else:
                        self._send_json(HTTPStatus.OK, res)
                    return

                if parsed.path == "/api/llm/test":
                    self._send_json(HTTPStatus.OK, pipeline.llm.probe_connection())
                    return

                if parsed.path == "/api/settings":
                    save_runtime_settings(
                        pipeline.cfg,
                        config_path=config_path,
                        allowed_mids=body.get("allowed_mids"),
                        agy_model=body.get("agy_model"),
                        enable_frame_preview=body.get("enable_frame_preview"),
                        frame_count=body.get("frame_count"),
                        enable_diff_memory=body.get("enable_diff_memory"),
                    )
                    pipeline.db.log_event(
                        "SETTINGS_UPDATE",
                        f"更新白名单({len(pipeline.cfg.allowed_mids)}位)与模型({pipeline.cfg.agy_model})",
                    )
                    snap = pipeline.status_snapshot()
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "whitelist_mids": snap["whitelist_mids"], "settings": snap["settings"]},
                    )
                    return

                if parsed.path == "/api/whitelist/sync":
                    synced = collector.fetch_following_list()
                    if not synced.get("ok"):
                        self._send_json(HTTPStatus.BAD_REQUEST, synced)
                        return
                    mids = [int(it["mid"]) for it in synced.get("items") or []]
                    save_runtime_settings(pipeline.cfg, config_path=config_path, allowed_mids=mids)
                    pipeline.db.log_event("WHITELIST_SYNC", f"从 B 站关注列表只读同步 {len(mids)} 位白名单 UP 主")
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "total": len(mids),
                            "items": synced.get("items") or [],
                            "whitelist_mids": sorted(pipeline.cfg.allowed_mids),
                        },
                    )
                    return

                if parsed.path.startswith("/api/tasks/") and parsed.path.endswith("/regenerate"):
                    parts = parsed.path.split("/")
                    task_id = int(parts[3])
                    note = str(body.get("note", "")).strip()
                    res = pipeline.regenerate_with_note(task_id, note)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if parsed.path == "/api/memory":
                    item = pipeline.add_manual_memory(
                        kind=str(body.get("kind", "COMMENT")),
                        reason_tag=str(body.get("reason_tag", "")),
                        note=str(body.get("note", "")),
                        source_mid=int(body.get("source_mid", 0) or 0),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "item": item})
                    return

                if parsed.path.startswith("/api/memory/") and parsed.path.endswith("/toggle"):
                    mid_id = int(parsed.path.split("/")[3])
                    enabled = bool(body.get("enabled", True))
                    item = pipeline.db.toggle_feedback_memory(mid_id, enabled)
                    self._send_json(HTTPStatus.OK, {"ok": True, "item": item})
                    return

                if parsed.path.startswith("/api/memory/") and parsed.path.endswith("/delete"):
                    mid_id = int(parsed.path.split("/")[3])
                    pipeline.db.delete_feedback_memory(mid_id)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if parsed.path.startswith("/api/tasks/") and parsed.path.endswith("/manual-sent"):
                    parts = parsed.path.split("/")
                    task_id = int(parts[3])
                    remote_id = str(body.get("remote_id", "")).strip()
                    edited = body.get("edited_text")
                    memory_recorded = False
                    if edited is not None:
                        cand_text = str(edited).strip()
                        task = pipeline.db.get_task(task_id)
                        if task and cand_text and cand_text != task.final_text:
                            excl = pipeline.db.recent_texts(pipeline.cfg.dedup_window)
                            if task.final_text in excl:
                                excl.remove(task.final_text)
                            check = pipeline.guard.check_draft(task.kind, cand_text, existing_texts=excl)
                            if not check.allowed:
                                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "；".join(check.reasons)})
                                return
                            mem = pipeline.record_edit_feedback(task_id, cand_text)
                            memory_recorded = mem is not None
                            pipeline.db.transition_review(task_id, "approve", edited_text=cand_text, guard_warnings=check.warnings)
                    updated = pipeline.db.mark_manual_sent(
                        task_id,
                        remote_id=remote_id,
                        shadowban_delay_seconds=pipeline.cfg.shadowban_check_delay_seconds,
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "task": updated.to_dict(), "memory_recorded": memory_recorded})
                    return

                if parsed.path.startswith("/api/tasks/") and parsed.path.endswith("/dedup-bvid"):
                    parts = parsed.path.split("/")
                    task_id = int(parts[3])
                    task = pipeline.db.get_task(task_id)
                    if not task:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Task not found"})
                        return
                    skipped = pipeline.db.skip_same_bvid_duplicates(task.bvid, keep_task_id=task.id)
                    self._send_json(HTTPStatus.OK, {"ok": True, "skipped": skipped})
                    return

                if parsed.path.startswith("/api/tasks/") and parsed.path.endswith("/review"):
                    parts = parsed.path.split("/")
                    task_id = int(parts[3])
                    action = str(body.get("action", "")).strip()
                    edited = body.get("edited_text")
                    task = pipeline.db.get_task(task_id)
                    if not task:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Task not found"})
                        return

                    warnings: list[str] | None = None
                    if action == "approve":
                        candidate_text = (edited if edited is not None else task.final_text).strip()
                        excl = pipeline.db.recent_texts(pipeline.cfg.dedup_window)
                        if task.final_text in excl:
                            excl.remove(task.final_text)
                        check = pipeline.guard.check_draft(task.kind, candidate_text, existing_texts=excl)
                        if not check.allowed:
                            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "；".join(check.reasons)})
                            return
                        warnings = check.warnings

                    memory_recorded = False
                    if action == "approve" and edited is not None:
                        mem = pipeline.record_edit_feedback(task_id, str(edited))
                        memory_recorded = mem is not None
                    elif action == "reject":
                        mem = pipeline.record_reject_feedback(
                            task_id,
                            reason_tag=str(body.get("reason_tag", "")),
                            note=str(body.get("reason_note", "")),
                        )
                        memory_recorded = mem is not None

                    updated = pipeline.db.transition_review(task_id, action, edited_text=edited, guard_warnings=warnings)
                    self._send_json(HTTPStatus.OK, {"task": updated.to_dict(), "memory_recorded": memory_recorded})
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    return ReviewHandler


def create_server(
    pipeline: NoraPipeline,
    host: str | None = None,
    port: int | None = None,
    config_path: Path | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    bind_host = host or pipeline.cfg.host
    bind_port = port if port is not None else pipeline.cfg.port
    csrf_token = secrets.token_urlsafe(24)
    handler = make_handler(pipeline, csrf_token, config_path=config_path)
    server = ThreadingHTTPServer((bind_host, bind_port), handler)
    return server, csrf_token


def run_review_server(pipeline: NoraPipeline, host: str | None = None, port: int | None = None) -> None:
    server, _ = create_server(pipeline, host=host, port=port)
    addr, prt = server.server_address[:2]
    print(
        f"[{pipeline.cfg.persona.short_name} Review UI] 已启动：http://{addr}:{prt}  "
        f"（persona={pipeline.cfg.persona.id}, dry_run={pipeline.cfg.dry_run}）"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Nora Review UI] 已停止。")
    finally:
        server.server_close()
