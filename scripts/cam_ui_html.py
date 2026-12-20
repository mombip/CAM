#!/usr/bin/env python3
"""Self-contained HTML/CSS/JS frontend for CAM Memory Navigator.

Implements:
- Collapsible Tree Navigator (by Category, Project, or Tag) + pinned INDEX & Handoff
- Interactive Disjoint Force-Directed Graph (Observable D3 Force-Directed + Disjoint
  forceX/forceY + Mobile Patent Suits curved directed arcs with arrowheads & link types,
  plus zero-dependency offline physics fallback when air-gapped)
- Markdown Content Reader with YAML frontmatter chips, line-budget gauge, clickable
  `[[note-id]]` wikilinks, and bidirectional Backlinks / Outgoing links traversal.
"""

from __future__ import annotations

FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#181a1f" stroke="#58a6ff" stroke-width="3"/>
  <circle cx="20" cy="32" r="6" fill="#58a6ff"/>
  <circle cx="44" cy="18" r="6" fill="#d2a8ff"/>
  <circle cx="44" cy="46" r="6" fill="#3fb950"/>
  <path d="M25 29 A24 24 0 0 1 39 20" fill="none" stroke="#8b949e" stroke-width="2.5"/>
  <path d="M25 35 A24 24 0 0 0 39 44" fill="none" stroke="#8b949e" stroke-width="2.5"/>
  <path d="M44 24 A26 26 0 0 1 44 40" fill="none" stroke="#79c0ff" stroke-width="2"/>
</svg>"""


def render_navigator_html() -> str:
    return _HTML_TEMPLATE


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>CAM · Common Agents Memory Navigator</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg"/>
<script src="https://cdn.jsdelivr.net/npm/d3@7/dist/d3.min.js"></script>
<style>
  :root {
    --bg-canvas: #111214;
    --bg-panel: #181a1f;
    --bg-elev: #20232a;
    --bg-hover: #282c35;
    --bg-active: #1f2d42;
    --border: #2b2e37;
    --border-strong: #3a3f4b;
    --text: #e6edf3;
    --text-muted: #9da5b4;
    --text-dim: #6e7681;
    --accent: #58a6ff;
    --c-arch: #58a6ff;
    --c-dec: #d2a8ff;
    --c-con: #3fb950;
    --c-bug: #f85149;
    --c-dom: #e3b341;
    --c-core: #79c0ff;
    --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    --font-mono: "JetBrains Mono", "Cascadia Code", Consolas, ui-monospace, monospace;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; width: 100%;
    background: var(--bg-canvas); color: var(--text);
    font-family: var(--font-sans); font-size: 13px; overflow: hidden;
  }
  button, select, input {
    font-family: inherit; font-size: 12px; color: var(--text);
  }
  /* Top Header Bar */
  .topbar {
    height: 44px; display: flex; align-items: center; justify-content: space-between;
    padding: 0 14px; background: var(--bg-panel); border-bottom: 1px solid var(--border);
    gap: 12px; user-select: none;
  }
  .brand {
    display: flex; align-items: center; gap: 9px; font-weight: 700; font-size: 13.5px;
    letter-spacing: 0.2px; white-space: nowrap;
  }
  .brand-dot {
    width: 10px; height: 10px; border-radius: 50%;
    background: linear-gradient(135deg, var(--c-arch), var(--c-dec));
    box-shadow: 0 0 8px rgba(88, 166, 255, 0.55);
  }
  .vault-badge {
    font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 3px 8px; border-radius: 5px; max-width: 340px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .stats-row {
    display: flex; align-items: center; gap: 10px; font-size: 11.5px; color: var(--text-muted);
  }
  .stat-pill {
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 3px 8px; border-radius: 999px; white-space: nowrap;
  }
  .stat-pill b { color: var(--text); font-weight: 600; }
  .view-modes {
    display: flex; align-items: center; gap: 4px;
    background: var(--bg-canvas); padding: 3px; border-radius: 6px; border: 1px solid var(--border);
  }
  .btn {
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 4px 9px; border-radius: 5px; cursor: pointer; color: var(--text-muted);
    transition: background 0.12s, color 0.12s, border-color 0.12s;
  }
  .btn:hover { background: var(--bg-hover); color: var(--text); }
  .btn.active {
    background: var(--bg-active); color: #fff; border-color: var(--accent);
  }
  .view-modes .btn { border: none; background: transparent; padding: 4px 10px; }
  .view-modes .btn.active { background: var(--bg-active); color: #fff; }

  /* Main 3-Pane Workspace */
  .workspace {
    display: flex; height: calc(100vh - 44px); width: 100%;
  }
  /* Left Tree & Filter Sidebar */
  .sidebar {
    width: 300px; min-width: 230px; max-width: 460px;
    background: var(--bg-panel); border-right: 1px solid var(--border);
    display: flex; flex-direction: column; flex-shrink: 0;
  }
  .search-box {
    padding: 10px 10px 8px; border-bottom: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 7px;
  }
  .search-input-wrap { position: relative; display: flex; align-items: center; }
  .search-input {
    width: 100%; background: var(--bg-canvas); border: 1px solid var(--border);
    border-radius: 6px; padding: 6px 26px 6px 9px; color: var(--text); outline: none;
  }
  .search-input:focus { border-color: var(--accent); }
  .search-clear {
    position: absolute; right: 6px; background: none; border: none;
    color: var(--text-dim); cursor: pointer; font-size: 13px; display: none;
  }
  .filter-pills { display: flex; flex-wrap: wrap; gap: 4px; }
  .fpill {
    font-size: 11px; padding: 2px 7px; border-radius: 999px; cursor: pointer;
    background: var(--bg-elev); border: 1px solid var(--border); color: var(--text-muted);
    display: inline-flex; align-items: center; gap: 4px;
  }
  .fpill.active { border-color: var(--accent); color: #fff; background: var(--bg-active); }
  .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex-shrink: 0; }
  .dot-arch { background: var(--c-arch); }
  .dot-dec  { background: var(--c-dec); }
  .dot-con  { background: var(--c-con); }
  .dot-bug  { background: var(--c-bug); }
  .dot-dom  { background: var(--c-dom); }
  .dot-core { background: var(--c-core); }

  .tree-controls {
    display: flex; align-items: center; justify-content: space-between;
    padding: 6px 10px; border-bottom: 1px solid var(--border); gap: 6px;
    background: rgba(255,255,255,0.01);
  }
  .group-tabs { display: flex; gap: 3px; }
  .gtab {
    font-size: 11px; padding: 2px 7px; border-radius: 4px; cursor: pointer;
    background: transparent; border: 1px solid transparent; color: var(--text-muted);
  }
  .gtab.active { background: var(--bg-elev); border-color: var(--border-strong); color: var(--text); }
  .proj-select {
    background: var(--bg-canvas); border: 1px solid var(--border);
    border-radius: 4px; padding: 2px 5px; font-size: 11px; max-width: 115px;
  }

  .tree-scroll {
    flex: 1; overflow-y: auto; padding: 6px 6px 16px;
  }
  .tree-group { margin-bottom: 5px; }
  .tree-group-hdr {
    display: flex; align-items: center; justify-content: space-between;
    padding: 5px 7px; border-radius: 5px; cursor: pointer;
    color: var(--text-muted); font-weight: 600; font-size: 11.5px;
    user-select: none;
  }
  .tree-group-hdr:hover { background: var(--bg-hover); color: var(--text); }
  .tree-group-left { display: flex; align-items: center; gap: 6px; overflow: hidden; }
  .caret { font-size: 9px; width: 10px; display: inline-block; transition: transform 0.12s; }
  .tree-group.collapsed .caret { transform: rotate(-90deg); }
  .tree-group.collapsed .tree-items { display: none; }
  .tree-count {
    font-family: var(--font-mono); font-size: 10.5px; color: var(--text-dim);
    background: var(--bg-elev); padding: 1px 6px; border-radius: 999px;
  }
  .tree-items { padding-left: 10px; display: flex; flex-direction: column; gap: 1px; }
  .tree-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 5px 8px; border-radius: 5px; cursor: pointer; gap: 6px;
    border: 1px solid transparent;
  }
  .tree-item:hover { background: var(--bg-hover); }
  .tree-item.selected {
    background: var(--bg-active); border-color: rgba(88, 166, 255, 0.45);
  }
  .tree-item.search-hit {
    border-left: 2px solid var(--c-dom);
  }
  .tree-item-main {
    display: flex; flex-direction: column; gap: 2px; overflow: hidden; flex: 1;
  }
  .tree-item-title {
    display: flex; align-items: center; gap: 6px;
    font-size: 12.2px; color: var(--text); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis;
  }
  .tree-item-sub {
    font-size: 10.8px; color: var(--text-dim); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; padding-left: 13px;
  }
  .line-tag {
    font-family: var(--font-mono); font-size: 10px; color: var(--text-dim);
    flex-shrink: 0;
  }
  .line-tag.warn { color: var(--c-dom); }
  .line-tag.over { color: var(--c-bug); font-weight: 700; }

  /* Center Graph Canvas */
  .graph-pane {
    flex: 1.15; position: relative; background: radial-gradient(circle at center, #151820 0%, #101114 100%);
    overflow: hidden; display: flex; flex-direction: column; min-width: 280px;
  }
  .graph-pane.hidden, .reader-pane.hidden { display: none; }
  .graph-toolbar {
    position: absolute; top: 10px; left: 10px; right: 10px; z-index: 10;
    display: flex; align-items: center; justify-content: space-between;
    pointer-events: none; gap: 8px; flex-wrap: wrap;
  }
  .graph-toolbar-group {
    display: flex; align-items: center; gap: 5px; pointer-events: auto;
    background: rgba(24, 26, 31, 0.88); backdrop-filter: blur(6px);
    padding: 4px 7px; border-radius: 7px; border: 1px solid var(--border);
  }
  .graph-legend {
    position: absolute; bottom: 10px; left: 10px; z-index: 10;
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    background: rgba(24, 26, 31, 0.88); backdrop-filter: blur(6px);
    padding: 6px 10px; border-radius: 7px; border: 1px solid var(--border);
    font-size: 11px; color: var(--text-muted); pointer-events: auto;
  }
  .legend-item { display: inline-flex; align-items: center; gap: 5px; }
  .legend-line { width: 18px; height: 0; border-top: 2px solid #a371f7; display: inline-block; }
  .legend-line.wiki { border-top: 2px dashed #8b949e; }
  .legend-line.both { border-top: 2.5px solid #79c0ff; }
  .legend-line.tag  { border-top: 1.5px dotted #555d69; }
  .graph-tooltip {
    position: absolute; pointer-events: none; z-index: 20; display: none;
    background: rgba(20, 22, 27, 0.96); border: 1px solid var(--border-strong);
    border-radius: 7px; padding: 8px 10px; max-width: 310px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5); font-size: 11.5px;
  }
  #graphSvg { width: 100%; height: 100%; cursor: grab; display: block; }
  #graphSvg:active { cursor: grabbing; }
  .node-label {
    font-size: 11px; fill: #d0d7de; pointer-events: none;
    text-shadow: 0 1px 3px #000, 0 0 5px #000; font-family: var(--font-mono);
  }
  .link-path { fill: none; transition: opacity 0.15s; }

  /* Right Content Reader & Backlinks Inspector */
  .reader-pane {
    flex: 1; min-width: 320px; background: var(--bg-panel);
    border-left: 1px solid var(--border); display: flex; flex-direction: column;
    overflow: hidden;
  }
  .reader-header {
    padding: 12px 16px 10px; border-bottom: 1px solid var(--border);
    background: var(--bg-elev); display: flex; flex-direction: column; gap: 8px;
  }
  .reader-top-row {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .crumb {
    font-family: var(--font-mono); font-size: 11.5px; color: var(--text-muted);
    display: flex; align-items: center; gap: 6px; overflow: hidden;
  }
  .cat-badge {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700;
    padding: 2px 7px; border-radius: 4px; text-transform: uppercase;
  }
  .budget-row {
    display: flex; align-items: center; gap: 10px; font-size: 11px; color: var(--text-muted);
  }
  .budget-bar {
    flex: 1; max-width: 150px; height: 6px; background: var(--bg-canvas);
    border-radius: 999px; overflow: hidden; border: 1px solid var(--border);
  }
  .budget-fill { height: 100%; background: var(--c-con); transition: width 0.2s; }
  .props-bar {
    display: flex; flex-wrap: wrap; gap: 5px; align-items: center;
  }
  .tag-chip, .src-chip {
    font-family: var(--font-mono); font-size: 10.8px; padding: 2px 7px;
    border-radius: 999px; cursor: pointer;
    background: var(--bg-canvas); border: 1px solid var(--border); color: var(--text-muted);
  }
  .tag-chip:hover { border-color: var(--accent); color: var(--text); }
  .src-chip { cursor: default; border-radius: 4px; color: #a5d6ff; }

  .reader-scroll {
    flex: 1; overflow-y: auto; padding: 16px 20px 28px;
  }
  /* Rendered Markdown Typography */
  .md-body { line-height: 1.6; color: var(--text); word-wrap: break-word; }
  .md-body h1 { font-size: 18px; margin: 0 0 12px; padding-bottom: 7px; border-bottom: 1px solid var(--border); }
  .md-body h2 { font-size: 14.5px; margin: 18px 0 8px; color: #f0f6fc; }
  .md-body h3 { font-size: 13px; margin: 14px 0 6px; color: var(--text-muted); }
  .md-body p { margin: 8px 0; }
  .md-body ul, .md-body ol { margin: 6px 0 10px; padding-left: 20px; }
  .md-body li { margin: 4px 0; }
  .md-body code {
    font-family: var(--font-mono); font-size: 11.8px;
    background: rgba(110, 118, 129, 0.22); padding: 1.5px 5px; border-radius: 4px;
  }
  .md-body pre {
    background: var(--bg-canvas); border: 1px solid var(--border);
    border-radius: 7px; padding: 10px 12px; overflow-x: auto; margin: 10px 0;
  }
  .md-body pre code { background: none; padding: 0; font-size: 11.5px; }
  .md-body blockquote {
    margin: 10px 0; padding: 6px 12px; border-left: 3px solid var(--accent);
    background: rgba(88, 166, 255, 0.07); color: var(--text-muted); border-radius: 0 5px 5px 0;
  }
  .md-body table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 12px; }
  .md-body th, .md-body td { border: 1px solid var(--border); padding: 6px 9px; text-align: left; }
  .md-body th { background: var(--bg-elev); }
  .wikilink {
    display: inline-flex; align-items: center; gap: 3px;
    font-family: var(--font-mono); font-size: 11.8px;
    color: #79c0ff; background: rgba(56, 139, 253, 0.14);
    border: 1px solid rgba(56, 139, 253, 0.35);
    padding: 0 6px; border-radius: 4px; cursor: pointer; text-decoration: none;
  }
  .wikilink:hover { background: rgba(56, 139, 253, 0.28); color: #fff; }
  .wikilink.missing {
    color: #f85149; background: rgba(248, 81, 73, 0.12); border-color: rgba(248, 81, 73, 0.35);
  }
  .raw-pre {
    font-family: var(--font-mono); font-size: 11.8px; white-space: pre-wrap;
    background: var(--bg-canvas); border: 1px solid var(--border);
    border-radius: 7px; padding: 12px; margin: 0; line-height: 1.5;
  }

  /* Connections / Backlinks Footer */
  .connections-box {
    margin-top: 22px; padding-top: 14px; border-top: 1px solid var(--border);
    display: grid; grid-template-columns: 1fr 1fr; gap: 12px;
  }
  @media (max-width: 1100px) { .connections-box { grid-template-columns: 1fr; } }
  .conn-col h4 {
    margin: 0 0 7px; font-size: 11.5px; text-transform: uppercase;
    letter-spacing: 0.4px; color: var(--text-muted);
  }
  .conn-card {
    padding: 7px 9px; border-radius: 6px; background: var(--bg-elev);
    border: 1px solid var(--border); margin-bottom: 6px; cursor: pointer;
  }
  .conn-card:hover { border-color: var(--accent); background: var(--bg-hover); }
  .conn-card-id {
    font-family: var(--font-mono); font-size: 11.5px; color: #79c0ff;
    display: flex; align-items: center; justify-content: space-between;
  }
  .conn-card-sub { font-size: 11px; color: var(--text-muted); margin-top: 3px; }
</style>
</head>
<body>

<header class="topbar">
  <div style="display:flex;align-items:center;gap:10px;min-width:0;">
    <div class="brand"><span class="brand-dot"></span> CAM Memory Navigator</div>
    <span class="vault-badge" id="vaultPathBadge" title="Active CAM vault">~/.cam</span>
  </div>
  <div class="stats-row" id="statsRow">
    <span class="stat-pill"><b id="statNotes">0</b> notes</span>
    <span class="stat-pill"><b id="statLinks">0</b> links</span>
    <span class="stat-pill"><b id="statProjects">0</b> projects</span>
    <span class="stat-pill" id="statGit">git: —</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;">
    <div class="view-modes">
      <button class="btn" data-view="graph" onclick="setViewMode('graph')">Graph</button>
      <button class="btn active" data-view="split" onclick="setViewMode('split')">Split</button>
      <button class="btn" data-view="reader" onclick="setViewMode('reader')">Reader</button>
    </div>
    <button class="btn" onclick="reloadVault()" title="Refresh from disk">↻ Refresh</button>
  </div>
</header>

<div class="workspace">
  <!-- LEFT SIDEBAR: SEARCH + FILTERS + TREE -->
  <aside class="sidebar">
    <div class="search-box">
      <div class="search-input-wrap">
        <input id="searchInput" class="search-input" type="text"
               placeholder="Search memory (BM25F + tags + IDs)..." autocomplete="off"/>
        <button id="searchClear" class="search-clear" onclick="clearSearch()" title="Clear">✕</button>
      </div>
      <div class="filter-pills" id="prefixPills">
        <button class="fpill active" data-prefix="">All</button>
        <button class="fpill" data-prefix="arch"><span class="dot dot-arch"></span>arch</button>
        <button class="fpill" data-prefix="dec"><span class="dot dot-dec"></span>dec</button>
        <button class="fpill" data-prefix="con"><span class="dot dot-con"></span>con</button>
        <button class="fpill" data-prefix="bug"><span class="dot dot-bug"></span>bug</button>
        <button class="fpill" data-prefix="dom"><span class="dot dot-dom"></span>dom</button>
      </div>
    </div>
    <div class="tree-controls">
      <div class="group-tabs">
        <button class="gtab active" data-group="category" onclick="setGroupBy('category')">Category</button>
        <button class="gtab" data-group="project" onclick="setGroupBy('project')">Project</button>
        <button class="gtab" data-group="tag" onclick="setGroupBy('tag')">Tags</button>
      </div>
      <select id="projectSelect" class="proj-select" onchange="onProjectChange()">
        <option value="">All projects</option>
      </select>
    </div>
    <div class="tree-scroll" id="treeContainer"></div>
  </aside>

  <!-- CENTER: DISJOINT CURVED-ARC FORCE-DIRECTED GRAPH -->
  <section class="graph-pane" id="graphPane">
    <div class="graph-toolbar">
      <div class="graph-toolbar-group">
        <button class="btn active" id="btnColorCat" onclick="setColorMode('prefix')">Color: Category</button>
        <button class="btn" id="btnColorProj" onclick="setColorMode('project')">Color: Project</button>
        <button class="btn" id="btnTagEdges" onclick="toggleTagEdges()" title="Connect notes sharing YAML tags">Tag Clusters</button>
        <button class="btn active" id="btnLabels" onclick="toggleLabels()">Labels</button>
      </div>
      <div class="graph-toolbar-group">
        <button class="btn" onclick="fitGraph()" title="Center & fit all disjoint clusters">⊡ Fit</button>
        <button class="btn" onclick="reheatGraph()" title="Re-run force layout">⚡ Layout</button>
      </div>
    </div>

    <svg id="graphSvg"></svg>
    <div class="graph-tooltip" id="graphTooltip"></div>

    <div class="graph-legend">
      <span class="legend-item"><span class="dot dot-arch"></span>arch</span>
      <span class="legend-item"><span class="dot dot-dec"></span>dec</span>
      <span class="legend-item"><span class="dot dot-con"></span>con</span>
      <span class="legend-item"><span class="dot dot-bug"></span>bug</span>
      <span class="legend-item"><span class="dot dot-dom"></span>dom</span>
      <span style="color:var(--border-strong)">|</span>
      <span class="legend-item"><span class="legend-line both"></span>YAML + [[link]]</span>
      <span class="legend-item"><span class="legend-line"></span>YAML links:</span>
      <span class="legend-item"><span class="legend-line wiki"></span>inline [[link]]</span>
      <span class="legend-item" id="legendTagItem" style="display:none"><span class="legend-line tag"></span>shared tag</span>
    </div>
  </section>

  <!-- RIGHT: NOTE CONTENT & BACKLINKS READER -->
  <section class="reader-pane" id="readerPane">
    <div class="reader-header">
      <div class="reader-top-row">
        <div class="crumb" id="readerCrumb">Select a note</div>
        <div style="display:flex;gap:5px;">
          <button class="btn" id="btnRawToggle" onclick="toggleRaw()">Raw MD</button>
          <button class="btn" onclick="copyCurrentNote()">Copy</button>
        </div>
      </div>
      <div class="budget-row">
        <span id="readerLineText">0 / 80 lines</span>
        <div class="budget-bar"><div class="budget-fill" id="readerBudgetFill" style="width:0%"></div></div>
        <span id="readerUpdated" style="margin-left:auto;"></span>
      </div>
      <div class="props-bar" id="readerProps"></div>
    </div>
    <div class="reader-scroll">
      <div id="readerContent" class="md-body"></div>
      <div id="readerConnections" class="connections-box" style="display:none;"></div>
    </div>
  </section>
</div>

<script>
const PREFIX_COLORS = {
  arch: "#58a6ff",
  dec:  "#d2a8ff",
  con:  "#3fb950",
  bug:  "#f85149",
  dom:  "#e3b341",
  core: "#79c0ff"
};
const PREFIX_LABELS = {
  arch: "Architecture (arch-)",
  dec:  "Decisions (dec-)",
  con:  "Conventions (con-)",
  bug:  "Bugs & Fixes (bug-)",
  dom:  "Domain Logic (dom-)"
};
const PROJECT_PALETTE = [
  "#58a6ff", "#3fb950", "#d2a8ff", "#e3b341", "#f78166",
  "#79c0ff", "#56d364", "#bc8cff", "#ffa657", "#ff7b72"
];

const state = {
  vault: null,
  nodesById: {},
  selectedId: "handoff-current.md",
  currentNote: null,
  showRaw: false,
  viewMode: "split",
  groupBy: "category",
  filterPrefix: "",
  filterProject: "",
  filterTag: "",
  searchQuery: "",
  searchHits: null, // Map<id, why> or null
  colorMode: "prefix",
  showTagEdges: false,
  showLabels: true,
  projectColors: {}
};

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function projectColor(proj) {
  if (!proj || proj === "global") return "#58a6ff";
  if (!state.projectColors[proj]) {
    const idx = Object.keys(state.projectColors).length % PROJECT_PALETTE.length;
    state.projectColors[proj] = PROJECT_PALETTE[idx];
  }
  return state.projectColors[proj];
}

function nodeColor(n) {
  if (state.colorMode === "project") return projectColor(n.project);
  return PREFIX_COLORS[n.prefix] || "#8b949e";
}

/* -------------------- DATA FETCHING -------------------- */

async function reloadVault(keepSelection = true) {
  const res = await fetch("/api/vault");
  const data = await res.json();
  state.vault = data;
  state.nodesById = {};
  (data.nodes || []).forEach(n => { state.nodesById[n.id] = n; });

  document.getElementById("vaultPathBadge").textContent = data.vault_path || "~/.cam";
  document.getElementById("vaultPathBadge").title = data.vault_path || "";
  document.getElementById("statNotes").textContent = (data.nodes || []).length;
  document.getElementById("statLinks").textContent = (data.links || []).length;
  document.getElementById("statProjects").textContent = (data.projects || []).length;
  const g = data.git || {};
  document.getElementById("statGit").textContent = g.active
    ? `git: ${g.branch}${g.dirty ? "*" : ""}`
    : "git: off";

  // Populate project dropdown
  const sel = document.getElementById("projectSelect");
  const prev = state.filterProject;
  sel.innerHTML = `<option value="">All projects (${(data.projects || []).length})</option>` +
    (data.projects || []).map(p =>
      `<option value="${escHtml(p.name)}">${escHtml(p.name)} (${p.count})</option>`
    ).join("");
  if (prev && (data.projects || []).some(p => p.name === prev)) {
    sel.value = prev;
  } else {
    state.filterProject = "";
  }

  renderTree();
  buildGraph();

  const target = (keepSelection && state.selectedId) ? state.selectedId : "handoff-current.md";
  await selectNote(target, false);
}

let searchTimer = null;
document.getElementById("searchInput").addEventListener("input", (e) => {
  const q = e.target.value.trim();
  document.getElementById("searchClear").style.display = q ? "block" : "none";
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => runSearch(q), 140);
});
document.getElementById("searchInput").addEventListener("keydown", (e) => {
  if (e.key === "Escape") clearSearch();
});

async function runSearch(q) {
  state.searchQuery = q;
  if (!q) {
    state.searchHits = null;
    renderTree();
    updateGraphVisuals();
    return;
  }
  const params = new URLSearchParams({ q });
  const res = await fetch("/api/search?" + params.toString());
  const data = await res.json();
  const map = new Map();
  (data.hits || []).forEach(h => map.set(h.id, h.why));
  // Also substring match on id/title/tags so partial typing feels instant
  const low = q.toLowerCase();
  (state.vault?.nodes || []).forEach(n => {
    if (!map.has(n.id)) {
      const hay = `${n.id} ${n.title} ${(n.tags || []).join(" ")} ${n.summary}`.toLowerCase();
      if (hay.includes(low)) map.set(n.id, "substring");
    }
  });
  state.searchHits = map;
  renderTree();
  updateGraphVisuals();
}

function clearSearch() {
  const inp = document.getElementById("searchInput");
  inp.value = "";
  document.getElementById("searchClear").style.display = "none";
  state.searchQuery = "";
  state.searchHits = null;
  state.filterTag = "";
  renderTree();
  updateGraphVisuals();
}

/* -------------------- FILTERS & TREE VIEW -------------------- */

document.getElementById("prefixPills").addEventListener("click", (e) => {
  const btn = e.target.closest(".fpill");
  if (!btn) return;
  state.filterPrefix = btn.dataset.prefix || "";
  document.querySelectorAll("#prefixPills .fpill").forEach(b =>
    b.classList.toggle("active", b === btn)
  );
  renderTree();
  buildGraph();
});

function onProjectChange() {
  state.filterProject = document.getElementById("projectSelect").value;
  renderTree();
  buildGraph();
}

function setGroupBy(mode) {
  state.groupBy = mode;
  document.querySelectorAll(".gtab").forEach(b =>
    b.classList.toggle("active", b.dataset.group === mode)
  );
  renderTree();
}

function filterByTag(tag) {
  if (state.filterTag === tag) {
    state.filterTag = "";
  } else {
    state.filterTag = tag;
  }
  renderTree();
  buildGraph();
}

function visibleNodes() {
  if (!state.vault) return [];
  return (state.vault.nodes || []).filter(n => {
    if (state.filterPrefix && n.prefix !== state.filterPrefix) return false;
    if (state.filterProject && n.project !== state.filterProject) return false;
    if (state.filterTag && !(n.tags || []).includes(state.filterTag)) return false;
    if (state.searchHits && !state.searchHits.has(n.id)) return false;
    return true;
  });
}

function lineClass(lines, max) {
  if (lines >= max) return "over";
  if (lines >= Math.floor(max * 0.86)) return "warn";
  return "";
}

function renderTree() {
  const box = document.getElementById("treeContainer");
  if (!state.vault) { box.innerHTML = ""; return; }

  let html = "";
  if (state.filterTag) {
    html += `<div style="padding:4px 8px 8px;display:flex;align-items:center;justify-content:space-between;">
      <span style="font-size:11px;color:var(--accent);">Tag filter: <b>#${escHtml(state.filterTag)}</b></span>
      <button class="btn" style="padding:1px 6px;font-size:10.5px;" onclick="filterByTag('${escHtml(state.filterTag)}')">Clear</button>
    </div>`;
  }

  // Pinned Vault Core (handoff-current.md & INDEX.md)
  const specials = state.vault.special || [];
  if (specials.length) {
    html += `<div class="tree-group">
      <div class="tree-group-hdr" onclick="this.parentElement.classList.toggle('collapsed')">
        <span class="tree-group-left"><span class="caret">▼</span><span class="dot dot-core"></span>Vault Core</span>
        <span class="tree-count">${specials.length}</span>
      </div>
      <div class="tree-items">
        ${specials.map(sp => `
          <div class="tree-item ${state.selectedId === sp.id ? 'selected' : ''}"
               onclick="selectNote('${escHtml(sp.id)}', true)">
            <div class="tree-item-main">
              <div class="tree-item-title"><span class="dot dot-core"></span>${escHtml(sp.id)}</div>
              <div class="tree-item-sub">${escHtml(sp.summary)}</div>
            </div>
            <span class="line-tag ${lineClass(sp.lines, sp.max_lines)}">${sp.lines}/${sp.max_lines}L</span>
          </div>
        `).join("")}
      </div>
    </div>`;
  }

  const nodes = visibleNodes();
  const groups = new Map();

  if (state.groupBy === "category") {
    ["arch", "dec", "con", "bug", "dom"].forEach(p => groups.set(p, []));
    nodes.forEach(n => {
      if (!groups.has(n.prefix)) groups.set(n.prefix, []);
      groups.get(n.prefix).push(n);
    });
  } else if (state.groupBy === "project") {
    nodes.forEach(n => {
      const k = n.project || "global";
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(n);
    });
  } else {
    nodes.forEach(n => {
      const tags = (n.tags && n.tags.length) ? n.tags : ["untagged"];
      tags.forEach(t => {
        if (!groups.has(t)) groups.set(t, []);
        groups.get(t).push(n);
      });
    });
  }

  const entries = Array.from(groups.entries()).filter(([, arr]) => arr.length > 0);
  if (state.groupBy !== "category") {
    entries.sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  }

  if (!entries.length) {
    html += `<div style="padding:18px 12px;color:var(--text-dim);text-align:center;">
      No matching notes in vault.
    </div>`;
  }

  for (const [gKey, items] of entries) {
    const label = state.groupBy === "category"
      ? (PREFIX_LABELS[gKey] || gKey)
      : (state.groupBy === "tag" ? `#${gKey}` : gKey);
    const dotStyle = state.groupBy === "category"
      ? `background:${PREFIX_COLORS[gKey] || '#8b949e'}`
      : (state.groupBy === "project" ? `background:${projectColor(gKey)}` : `background:#8b949e`);

    html += `<div class="tree-group">
      <div class="tree-group-hdr" onclick="this.parentElement.classList.toggle('collapsed')">
        <span class="tree-group-left">
          <span class="caret">▼</span>
          <span class="dot" style="${dotStyle}"></span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escHtml(label)}</span>
        </span>
        <span class="tree-count">${items.length}</span>
      </div>
      <div class="tree-items">
        ${items.map(n => {
          const hitWhy = state.searchHits ? state.searchHits.get(n.id) : "";
          return `<div class="tree-item ${state.selectedId === n.id ? 'selected' : ''} ${hitWhy ? 'search-hit' : ''}"
                       data-note-id="${escHtml(n.id)}"
                       onclick="selectNote('${escHtml(n.id)}', true)">
            <div class="tree-item-main">
              <div class="tree-item-title">
                <span class="dot dot-${escHtml(n.prefix)}"></span>
                <span>${escHtml(n.id)}</span>
              </div>
              <div class="tree-item-sub">${escHtml(hitWhy && hitWhy !== 'substring' ? `why: ${hitWhy} · ${n.summary}` : n.summary)}</div>
            </div>
            <span class="line-tag ${lineClass(n.lines, 80)}">${n.lines}L</span>
          </div>`;
        }).join("")}
      </div>
    </div>`;
  }

  box.innerHTML = html;
}

/* -------------------- DISJOINT DIRECTED FORCE GRAPH -------------------- */
/* Combines:
 * 1. Observable Force-Directed Graph (draggable nodes, zoom/pan, degree-sized circles)
 * 2. Observable Disjoint Force-Directed Graph (forceX(0) + forceY(0) centering so
 *    disconnected subgraphs and standalone notes stay neatly clustered in view)
 * 3. Observable Mobile Patent Suits (curved directed SVG <path> arcs `M..A..` with
 *    typed markers/arrowheads so bidirectional A->B and B->A arcs never overlap)
 */

let gCtx = {
  sim: null,
  svg: null,
  zoomBehavior: null,
  rootG: null,
  nodes: [],
  links: [],
  adj: new Map(),
  hoveredId: null,
  width: 800,
  height: 600,
  fallbackTimer: null
};

function computeSharedTagLinks(nodes, existingPairs) {
  const tagMap = new Map();
  nodes.forEach(n => {
    (n.tags || []).forEach(t => {
      if (t === "global" || t.length < 2) return;
      if (!tagMap.has(t)) tagMap.set(t, []);
      tagMap.get(t).push(n.id);
    });
  });
  const extra = [];
  for (const [tag, ids] of tagMap.entries()) {
    if (ids.length < 2 || ids.length > 7) continue; // skip overly generic tags
    for (let i = 0; i < ids.length - 1; i++) {
      const a = ids[i], b = ids[i + 1];
      const key1 = `${a}->${b}`, key2 = `${b}->${a}`;
      if (!existingPairs.has(key1) && !existingPairs.has(key2)) {
        existingPairs.add(key1);
        extra.push({ source: a, target: b, kind: "tag", label: `#${tag}` });
      }
    }
  }
  return extra;
}

function linkArc(d) {
  const sx = d.source.x || 0, sy = d.source.y || 0;
  const tx = d.target.x || 0, ty = d.target.y || 0;
  const dx = tx - sx, dy = ty - sy;
  const dist = Math.hypot(dx, dy) || 1;
  // Offset endpoint back to target circle perimeter so arrowhead sits cleanly outside node
  const pad = (d.target.radius || 9) + (d.kind === "tag" ? 2 : 6);
  const ratio = Math.max(0, (dist - pad) / dist);
  const ex = sx + dx * ratio;
  const ey = sy + dy * ratio;
  const dr = dist * 1.18; // Gentle Mobile-Patent-Suits arc radius
  return `M${sx.toFixed(1)},${sy.toFixed(1)}A${dr.toFixed(1)},${dr.toFixed(1)} 0 0,1 ${ex.toFixed(1)},${ey.toFixed(1)}`;
}

function buildGraph() {
  const svgEl = document.getElementById("graphSvg");
  if (!svgEl || !state.vault) return;
  if (gCtx.sim) { gCtx.sim.stop(); gCtx.sim = null; }
  if (gCtx.fallbackTimer) { clearInterval(gCtx.fallbackTimer); gCtx.fallbackTimer = null; }

  const rect = svgEl.getBoundingClientRect();
  const width = Math.max(320, rect.width || 720);
  const height = Math.max(280, rect.height || 540);
  gCtx.width = width;
  gCtx.height = height;

  // Keep filtered nodes (or all nodes when only searching so search hits glow in context)
  const baseNodes = (state.vault.nodes || []).filter(n => {
    if (state.filterPrefix && n.prefix !== state.filterPrefix) return false;
    if (state.filterProject && n.project !== state.filterProject) return false;
    if (state.filterTag && !(n.tags || []).includes(state.filterTag)) return false;
    return true;
  });

  const allowed = new Set(baseNodes.map(n => n.id));
  const nodes = baseNodes.map((n, idx) => {
    const deg = (n.in_degree || 0) + (n.out_degree || 0);
    const angle = (idx / Math.max(1, baseNodes.length)) * Math.PI * 2;
    const r0 = Math.min(width, height) * 0.18;
    return {
      ...n,
      radius: Math.min(18, 7.5 + Math.sqrt(deg) * 2.6),
      x: Math.cos(angle) * r0,
      y: Math.sin(angle) * r0,
      vx: 0,
      vy: 0
    };
  });

  const pairSet = new Set();
  const links = [];
  (state.vault.links || []).forEach(l => {
    if (allowed.has(l.source) && allowed.has(l.target)) {
      pairSet.add(`${l.source}->${l.target}`);
      links.push({ ...l });
    }
  });

  if (state.showTagEdges) {
    links.push(...computeSharedTagLinks(nodes, pairSet));
  }

  document.getElementById("legendTagItem").style.display = state.showTagEdges ? "inline-flex" : "none";

  // Adjacency map for instant 1-hop ego-network highlight
  const adj = new Map();
  nodes.forEach(n => adj.set(n.id, new Set([n.id])));
  links.forEach(l => {
    const s = typeof l.source === "object" ? l.source.id : l.source;
    const t = typeof l.target === "object" ? l.target.id : l.target;
    adj.get(s)?.add(t);
    adj.get(t)?.add(s);
  });

  gCtx.nodes = nodes;
  gCtx.links = links;
  gCtx.adj = adj;

  if (window.d3) {
    renderD3Graph(svgEl, width, height, nodes, links);
  } else {
    renderOfflineFallbackGraph(svgEl, width, height, nodes, links);
  }
  updateGraphVisuals();
}

function renderD3Graph(svgEl, width, height, nodes, links) {
  const svg = d3.select(svgEl)
    .attr("viewBox", [-width / 2, -height / 2, width, height]);
  svg.selectAll("*").remove();

  // Arrowhead markers by link kind (Mobile Patent Suits pattern)
  const defs = svg.append("defs");
  const markerSpecs = [
    { id: "both",        color: "#79c0ff" },
    { id: "frontmatter", color: "#a371f7" },
    { id: "wikilink",    color: "#8b949e" }
  ];
  markerSpecs.forEach(m => {
    defs.append("marker")
      .attr("id", `arrow-${m.id}`)
      .attr("viewBox", "0 -5 10 10")
      .attr("refX", 7)
      .attr("refY", 0)
      .attr("markerWidth", 6)
      .attr("markerHeight", 6)
      .attr("orient", "auto")
      .append("path")
      .attr("fill", m.color)
      .attr("d", "M0,-4L10,0L0,4");
  });

  const rootG = svg.append("g").attr("class", "zoom-layer");
  gCtx.svg = svg;
  gCtx.rootG = rootG;

  const zoom = d3.zoom()
    .scaleExtent([0.22, 4.5])
    .on("zoom", (event) => rootG.attr("transform", event.transform));
  svg.call(zoom);
  gCtx.zoomBehavior = zoom;

  const linkSel = rootG.append("g")
    .attr("class", "links-layer")
    .selectAll("path")
    .data(links)
    .join("path")
    .attr("class", "link-path")
    .attr("stroke", d => d.kind === "both" ? "#79c0ff" : (d.kind === "frontmatter" ? "#a371f7" : (d.kind === "tag" ? "#484f58" : "#8b949e")))
    .attr("stroke-width", d => d.kind === "both" ? 2.1 : (d.kind === "tag" ? 1.1 : 1.5))
    .attr("stroke-dasharray", d => d.kind === "wikilink" ? "5,3" : (d.kind === "tag" ? "2,3" : null))
    .attr("marker-end", d => d.kind === "tag" ? null : `url(#arrow-${d.kind})`);

  const nodeSel = rootG.append("g")
    .attr("class", "nodes-layer")
    .selectAll("g")
    .data(nodes, d => d.id)
    .join("g")
    .attr("class", "node-g")
    .style("cursor", "pointer")
    .on("click", (event, d) => {
      event.stopPropagation();
      selectNote(d.id, false);
    })
    .on("mouseenter", (event, d) => {
      gCtx.hoveredId = d.id;
      showTooltip(event, d);
      updateGraphVisuals();
    })
    .on("mousemove", (event) => moveTooltip(event))
    .on("mouseleave", () => {
      gCtx.hoveredId = null;
      hideTooltip();
      updateGraphVisuals();
    });

  nodeSel.append("circle")
    .attr("class", "node-ring")
    .attr("r", d => d.radius + 4)
    .attr("fill", "none")
    .attr("stroke", "transparent")
    .attr("stroke-width", 2);

  nodeSel.append("circle")
    .attr("class", "node-core")
    .attr("r", d => d.radius)
    .attr("stroke", "#0d1117")
    .attr("stroke-width", 1.6);

  nodeSel.append("text")
    .attr("class", "node-label")
    .attr("x", d => d.radius + 5)
    .attr("y", 3.5)
    .text(d => d.id);

  // Disjoint Force-Directed Simulation (forceX + forceY prevent detached islands drifting away)
  const sim = d3.forceSimulation(nodes)
    .force("link", d3.forceLink(links).id(d => d.id).distance(d => d.kind === "tag" ? 150 : 120).strength(d => d.kind === "tag" ? 0.25 : 0.65))
    .force("charge", d3.forceManyBody().strength(-310))
    .force("x", d3.forceX(0).strength(0.085))
    .force("y", d3.forceY(0).strength(0.085))
    .force("collide", d3.forceCollide().radius(d => d.radius + 20).iterations(2))
    .on("tick", () => {
      linkSel.attr("d", linkArc);
      nodeSel.attr("transform", d => `translate(${d.x.toFixed(1)},${d.y.toFixed(1)})`);
    });

  nodeSel.call(
    d3.drag()
      .on("start", (event, d) => {
        if (!event.active) sim.alphaTarget(0.28).restart();
        d.fx = d.x; d.fy = d.y;
      })
      .on("drag", (event, d) => {
        d.fx = event.x; d.fy = event.y;
      })
      .on("end", (event, d) => {
        if (!event.active) sim.alphaTarget(0);
        d.fx = null; d.fy = null;
      })
  );

  gCtx.sim = sim;
  gCtx.linkSel = linkSel;
  gCtx.nodeSel = nodeSel;
}

/* Offline Zero-Dependency Disjoint Force Engine (used only if CDN D3 is unreachable) */
function renderOfflineFallbackGraph(svgEl, width, height, nodes, links) {
  const ns = "http://www.w3.org/2000/svg";
  svgEl.setAttribute("viewBox", `${-width / 2} ${-height / 2} ${width} ${height}`);
  svgEl.innerHTML = "";
  const byId = new Map(nodes.map(n => [n.id, n]));
  links.forEach(l => {
    if (typeof l.source === "string") l.source = byId.get(l.source);
    if (typeof l.target === "string") l.target = byId.get(l.target);
  });

  const rootG = document.createElementNS(ns, "g");
  svgEl.appendChild(rootG);

  const pathEls = links.map(l => {
    const p = document.createElementNS(ns, "path");
    p.setAttribute("class", "link-path");
    p.setAttribute("stroke", l.kind === "both" ? "#79c0ff" : "#8b949e");
    p.setAttribute("stroke-width", "1.5");
    rootG.appendChild(p);
    return { el: p, data: l };
  });

  const nodeEls = nodes.map(n => {
    const g = document.createElementNS(ns, "g");
    g.style.cursor = "pointer";
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("r", String(n.radius));
    c.setAttribute("fill", nodeColor(n));
    c.setAttribute("stroke", "#0d1117");
    c.setAttribute("stroke-width", "1.5");
    const t = document.createElementNS(ns, "text");
    t.setAttribute("class", "node-label");
    t.setAttribute("x", String(n.radius + 5));
    t.setAttribute("y", "3.5");
    t.textContent = n.id;
    g.appendChild(c); g.appendChild(t);
    g.addEventListener("click", () => selectNote(n.id, false));
    rootG.appendChild(g);
    return { el: g, circle: c, label: t, data: n };
  });

  let steps = 0;
  gCtx.fallbackTimer = setInterval(() => {
    steps++;
    if (steps > 180) { clearInterval(gCtx.fallbackTimer); gCtx.fallbackTimer = null; return; }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      a.vx += -a.x * 0.015; a.vy += -a.y * 0.015; // Disjoint X/Y gravity
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = b.x - a.x, dy = b.y - a.y;
        const d2 = Math.max(64, dx * dx + dy * dy);
        const f = 220 / d2;
        a.vx -= dx * f; a.vy -= dy * f;
        b.vx += dx * f; b.vy += dy * f;
      }
    }
    links.forEach(l => {
      if (!l.source || !l.target) return;
      const dx = l.target.x - l.source.x, dy = l.target.y - l.source.y;
      const dist = Math.hypot(dx, dy) || 1;
      const k = (dist - 115) * 0.012;
      const fx = (dx / dist) * k, fy = (dy / dist) * k;
      l.source.vx += fx; l.source.vy += fy;
      l.target.vx -= fx; l.target.vy -= fy;
    });
    nodes.forEach(n => {
      n.vx *= 0.78; n.vy *= 0.78;
      n.x += n.vx; n.y += n.vy;
    });
    pathEls.forEach(p => p.el.setAttribute("d", linkArc(p.data)));
    nodeEls.forEach(n => n.el.setAttribute("transform", `translate(${n.data.x.toFixed(1)},${n.data.y.toFixed(1)})`));
  }, 18);
}

function updateGraphVisuals() {
  if (!gCtx.nodeSel || !gCtx.linkSel) return;
  const focusId = gCtx.hoveredId || (state.nodesById[state.selectedId] ? state.selectedId : null);
  const egoSet = focusId ? gCtx.adj.get(focusId) : null;
  const hasSearch = Boolean(state.searchHits);

  gCtx.nodeSel.select(".node-core")
    .attr("fill", d => nodeColor(d))
    .attr("opacity", d => {
      if (hasSearch && !state.searchHits.has(d.id)) return 0.18;
      if (gCtx.hoveredId && egoSet && !egoSet.has(d.id)) return 0.22;
      return 1.0;
    });

  gCtx.nodeSel.select(".node-ring")
    .attr("stroke", d => {
      if (d.id === state.selectedId) return "#ffffff";
      if (hasSearch && state.searchHits.has(d.id)) return "#e3b341";
      if (gCtx.hoveredId && d.id === gCtx.hoveredId) return "#58a6ff";
      return "transparent";
    });

  gCtx.nodeSel.select(".node-label")
    .style("display", state.showLabels ? null : "none")
    .attr("opacity", d => {
      if (hasSearch && !state.searchHits.has(d.id)) return 0.18;
      if (gCtx.hoveredId && egoSet && !egoSet.has(d.id)) return 0.22;
      return 1.0;
    })
    .style("font-weight", d => d.id === state.selectedId ? "700" : "400");

  gCtx.linkSel.attr("opacity", d => {
    const s = typeof d.source === "object" ? d.source.id : d.source;
    const t = typeof d.target === "object" ? d.target.id : d.target;
    if (gCtx.hoveredId) {
      return (s === gCtx.hoveredId || t === gCtx.hoveredId) ? 0.98 : 0.08;
    }
    if (state.selectedId && state.nodesById[state.selectedId]) {
      return (s === state.selectedId || t === state.selectedId) ? 0.92 : 0.35;
    }
    return 0.62;
  });
}

function focusNodeInGraph(noteId) {
  if (!window.d3 || !gCtx.svg || !gCtx.zoomBehavior) return;
  const target = gCtx.nodes.find(n => n.id === noteId);
  if (!target || typeof target.x !== "number") return;
  gCtx.svg.transition().duration(360).call(
    gCtx.zoomBehavior.transform,
    d3.zoomIdentity.scale(1.15).translate(-target.x, -target.y)
  );
}

function fitGraph() {
  if (!window.d3 || !gCtx.svg || !gCtx.zoomBehavior || !gCtx.nodes.length) return;
  const xs = gCtx.nodes.map(n => n.x || 0);
  const ys = gCtx.nodes.map(n => n.y || 0);
  const minX = Math.min(...xs) - 60, maxX = Math.max(...xs) + 120;
  const minY = Math.min(...ys) - 60, maxY = Math.max(...ys) + 60;
  const bw = Math.max(120, maxX - minX), bh = Math.max(120, maxY - minY);
  const scale = Math.min(1.5, 0.88 / Math.max(bw / gCtx.width, bh / gCtx.height));
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  gCtx.svg.transition().duration(380).call(
    gCtx.zoomBehavior.transform,
    d3.zoomIdentity.scale(scale).translate(-cx, -cy)
  );
}

function reheatGraph() {
  if (gCtx.sim) gCtx.sim.alpha(0.85).restart();
}

function setColorMode(mode) {
  state.colorMode = mode;
  document.getElementById("btnColorCat").classList.toggle("active", mode === "prefix");
  document.getElementById("btnColorProj").classList.toggle("active", mode === "project");
  updateGraphVisuals();
}

function toggleTagEdges() {
  state.showTagEdges = !state.showTagEdges;
  document.getElementById("btnTagEdges").classList.toggle("active", state.showTagEdges);
  buildGraph();
}

function toggleLabels() {
  state.showLabels = !state.showLabels;
  document.getElementById("btnLabels").classList.toggle("active", state.showLabels);
  updateGraphVisuals();
}

function showTooltip(event, d) {
  const tip = document.getElementById("graphTooltip");
  tip.innerHTML = `
    <div style="font-family:var(--font-mono);font-weight:700;color:${nodeColor(d)};margin-bottom:3px;">
      ${escHtml(d.id)}
    </div>
    <div style="color:var(--text);margin-bottom:5px;">${escHtml(d.summary)}</div>
    <div style="font-size:10.5px;color:var(--text-muted);display:flex;gap:8px;flex-wrap:wrap;">
      <span>project: <b>${escHtml(d.project)}</b></span>
      <span>lines: <b>${d.lines}/80</b></span>
      <span>in: <b>${d.in_degree}</b> · out: <b>${d.out_degree}</b></span>
    </div>
  `;
  tip.style.display = "block";
  moveTooltip(event);
}

function moveTooltip(event) {
  const tip = document.getElementById("graphTooltip");
  const pane = document.getElementById("graphPane").getBoundingClientRect();
  tip.style.left = Math.min(pane.width - 280, event.clientX - pane.left + 14) + "px";
  tip.style.top = Math.min(pane.height - 100, event.clientY - pane.top + 14) + "px";
}

function hideTooltip() {
  document.getElementById("graphTooltip").style.display = "none";
}

/* -------------------- CONTENT READER & MARKDOWN RENDERER -------------------- */

async function selectNote(noteId, panGraph = false) {
  state.selectedId = noteId;
  renderTree();
  updateGraphVisuals();
  if (panGraph && state.nodesById[noteId]) focusNodeInGraph(noteId);

  const res = await fetch("/api/note?id=" + encodeURIComponent(noteId));
  const data = await res.json();
  if (!data.ok) {
    document.getElementById("readerContent").innerHTML =
      `<p style="color:var(--c-bug);">${escHtml(data.error || "Note not found")}</p>`;
    return;
  }
  state.currentNote = data;
  renderCurrentNote();
}

function renderInlineMd(text) {
  // Split by inline code first so `[[example]]` inside backticks stays literal code
  const parts = String(text).split(/(`[^`]+`)/g);
  return parts.map(part => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return `<code>${escHtml(part.slice(1, -1))}</code>`;
    }
    let s = escHtml(part);
    // Wikilinks [[note-id]] or [[note-id|Label]] or [[note-id#Section]]
    s = s.replace(/\[\[([a-zA-Z0-9_.-]+)(?:[|#]([^\]]+))?\]\]/g, (_, target, alias) => {
      const cleanId = target.replace(/\.md$/i, "");
      const exists = Boolean(state.nodesById[cleanId]) || cleanId === "INDEX" || cleanId === "handoff-current";
      const label = alias ? alias : cleanId;
      return `<a class="wikilink ${exists ? '' : 'missing'}" onclick="selectNote('${escHtml(cleanId)}', true)" title="${exists ? 'Open ' + escHtml(cleanId) : 'Uncreated note: ' + escHtml(cleanId)}">[[${escHtml(label)}]]</a>`;
    });
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  }).join("");
}

function renderMarkdown(md) {
  const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
  let out = "";
  let i = 0;
  let inList = null;

  const closeList = () => {
    if (inList) { out += `</${inList}>`; inList = null; }
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // HTML comments
    if (trimmed.startsWith("<!--") && trimmed.endsWith("-->")) { i++; continue; }

    // Fenced code blocks
    if (trimmed.startsWith("```")) {
      closeList();
      i++;
      const buf = [];
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        buf.push(lines[i]);
        i++;
      }
      i++;
      out += `<pre><code>${escHtml(buf.join("\n"))}</code></pre>`;
      continue;
    }

    if (!trimmed) { closeList(); i++; continue; }

    // Headings
    const hm = line.match(/^(#{1,4})\s+(.+)$/);
    if (hm) {
      closeList();
      const lvl = hm[1].length;
      out += `<h${lvl}>${renderInlineMd(hm[2])}</h${lvl}>`;
      i++; continue;
    }

    // Blockquote
    if (trimmed.startsWith(">")) {
      closeList();
      out += `<blockquote>${renderInlineMd(trimmed.replace(/^>\s?/, ""))}</blockquote>`;
      i++; continue;
    }

    // Markdown table
    if (trimmed.startsWith("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      closeList();
      const parseRow = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const headers = parseRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        rows.push(parseRow(lines[i]));
        i++;
      }
      out += `<table><thead><tr>${headers.map(h => `<th>${renderInlineMd(h)}</th>`).join("")}</tr></thead><tbody>` +
        rows.map(r => `<tr>${r.map(c => `<td>${renderInlineMd(c)}</td>`).join("")}</tr>`).join("") +
        `</tbody></table>`;
      continue;
    }

    // Bullet list
    const ulm = line.match(/^\s*[-*]\s+(.+)$/);
    if (ulm) {
      if (inList !== "ul") { closeList(); out += "<ul>"; inList = "ul"; }
      out += `<li>${renderInlineMd(ulm[1])}</li>`;
      i++; continue;
    }

    // Ordered list
    const olm = line.match(/^\s*\d+\.\s+(.+)$/);
    if (olm) {
      if (inList !== "ol") { closeList(); out += "<ol>"; inList = "ol"; }
      out += `<li>${renderInlineMd(olm[1])}</li>`;
      i++; continue;
    }

    closeList();
    out += `<p>${renderInlineMd(line)}</p>`;
    i++;
  }
  closeList();
  return out;
}

function renderCurrentNote() {
  const n = state.currentNote;
  if (!n) return;
  const col = PREFIX_COLORS[n.prefix] || "#79c0ff";

  document.getElementById("readerCrumb").innerHTML = `
    <span class="cat-badge" style="background:${col}22;color:${col};border:1px solid ${col}55;">
      ${escHtml(n.prefix)}
    </span>
    <span>${escHtml(n.project || "vault")}</span>
    <span style="color:var(--text-dim)">/</span>
    <b style="color:var(--text)">${escHtml(n.filename)}</b>
  `;

  const pct = Math.min(100, Math.round((n.lines / n.max_lines) * 100));
  const fill = document.getElementById("readerBudgetFill");
  fill.style.width = pct + "%";
  fill.style.background = n.lines >= n.max_lines
    ? "var(--c-bug)"
    : (pct >= 86 ? "var(--c-dom)" : "var(--c-con)");
  document.getElementById("readerLineText").textContent = `${n.lines} / ${n.max_lines} lines`;
  document.getElementById("readerUpdated").textContent = n.updated ? `updated ${n.updated}` : "";

  const props = [];
  (n.tags || []).forEach(t => {
    props.push(`<span class="tag-chip" onclick="filterByTag('${escHtml(t)}')" title="Filter by #${escHtml(t)}">#${escHtml(t)}</span>`);
  });
  (n.source_files || []).forEach(sf => {
    props.push(`<span class="src-chip" title="Source file">${escHtml(sf)}</span>`);
  });
  document.getElementById("readerProps").innerHTML = props.join("");

  const contentBox = document.getElementById("readerContent");
  if (state.showRaw) {
    contentBox.innerHTML = `<pre class="raw-pre">${escHtml(n.raw)}</pre>`;
  } else {
    contentBox.innerHTML = renderMarkdown(n.body);
  }

  // Bidirectional Connections (Incoming Backlinks + Outgoing Links)
  const connBox = document.getElementById("readerConnections");
  const backlinks = n.backlinks || [];
  const outgoing = n.outgoing || [];
  if (!backlinks.length && !outgoing.length) {
    connBox.style.display = "none";
  } else {
    connBox.style.display = "grid";
    connBox.innerHTML = `
      <div class="conn-col">
        <h4>← Incoming Backlinks (${backlinks.length})</h4>
        ${backlinks.length ? backlinks.map(b => `
          <div class="conn-card" onclick="selectNote('${escHtml(b.id)}', true)">
            <div class="conn-card-id">
              <span><span class="dot dot-${escHtml(b.prefix)}"></span> ${escHtml(b.id)}</span>
              <span style="font-size:10px;color:var(--text-dim)">${escHtml(b.kind)}</span>
            </div>
            <div class="conn-card-sub">${escHtml(b.summary)}</div>
          </div>
        `).join("") : `<div style="color:var(--text-dim);font-size:11.5px;">No incoming links yet.</div>`}
      </div>
      <div class="conn-col">
        <h4>→ Outgoing Links (${outgoing.length})</h4>
        ${outgoing.length ? outgoing.map(o => `
          <div class="conn-card" onclick="selectNote('${escHtml(o.id)}', true)">
            <div class="conn-card-id">
              <span><span class="dot dot-${escHtml(o.prefix || 'arch')}"></span> ${escHtml(o.id)}</span>
              <span style="font-size:10px;color:var(--text-dim)">${escHtml(o.kind)}</span>
            </div>
            <div class="conn-card-sub">${escHtml(o.summary || (o.exists ? '' : 'Uncreated target note'))}</div>
          </div>
        `).join("") : `<div style="color:var(--text-dim);font-size:11.5px;">No outgoing links.</div>`}
      </div>
    `;
  }
}

function toggleRaw() {
  state.showRaw = !state.showRaw;
  document.getElementById("btnRawToggle").classList.toggle("active", state.showRaw);
  renderCurrentNote();
}

async function copyCurrentNote() {
  if (!state.currentNote) return;
  try {
    await navigator.clipboard.writeText(state.currentNote.raw || "");
  } catch (_) {}
}

function setViewMode(mode) {
  state.viewMode = mode;
  document.querySelectorAll(".view-modes .btn").forEach(b =>
    b.classList.toggle("active", b.dataset.view === mode)
  );
  document.getElementById("graphPane").classList.toggle("hidden", mode === "reader");
  document.getElementById("readerPane").classList.toggle("hidden", mode === "graph");
  if (mode !== "reader") setTimeout(() => buildGraph(), 30);
}

window.addEventListener("resize", () => {
  if (state.viewMode !== "reader") buildGraph();
});

reloadVault(false);
</script>
</body>
</html>
"""
