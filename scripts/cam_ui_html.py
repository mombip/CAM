#!/usr/bin/env python3
"""Self-contained HTML/CSS/JS frontend for CAM Memory Navigator.

Provides 5 interactive D3.js visualization modes + Structure Tree + Markdown Reader:
1. Force   — Disjoint Force-Directed Graph (forceX/forceY) + Mobile Patent Suits curved
             directed arcs + toggleable Group Convex Hulls (d3.polygonHull).
2. Bundle  — Observable Hierarchical Edge Bundling (d3.cluster + d3.lineRadial +
             d3.curveBundle.beta(0.85) + outer d3.arc Project/Category ring).
3. Pack    — Observable Zoomable Circle Packing (d3.pack + d3.interpolateZoom) over
             Project->Category, Category->Project, or #Tag clusters + link arc overlay.
4. Alluvial— 3-Column Alluvial / Sankey Ribbon Flow (Projects <-> Notes <-> #Tags).
5. Matrix  — Observable Les Misérables Adjacency & Shared-Tag Co-Occurrence Matrix.
"""

from __future__ import annotations

FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="camMemGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#58a6ff"/>
      <stop offset="100%" stop-color="#d2a8ff"/>
    </linearGradient>
  </defs>
  <rect x="2" y="2" width="60" height="60" rx="14" fill="#161922" stroke="#388bfd" stroke-width="2.5"/>
  <path d="M30 16 C30 11,21 9,17 15 C11 15,8 21,11 27 C7 30,7 39,13 42 C13 49,21 53,27 49 C29 49,30 47,30 44 Z"
        fill="#58a6ff" fill-opacity="0.16" stroke="url(#camMemGrad)" stroke-width="3.1" stroke-linejoin="round"/>
  <path d="M34 16 C34 11,43 9,47 15 C53 15,56 21,53 27 C57 30,57 39,51 42 C51 49,43 53,37 49 C35 49,34 47,34 44 Z"
        fill="#d2a8ff" fill-opacity="0.16" stroke="url(#camMemGrad)" stroke-width="3.1" stroke-linejoin="round"/>
  <path d="M21 25 L43 25 M21 25 L19 38 L45 38 L43 25" fill="none" stroke="#79c0ff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.82"/>
  <circle cx="21" cy="25" r="3.1" fill="#58a6ff"/>
  <circle cx="43" cy="25" r="3.1" fill="#d2a8ff"/>
  <circle cx="19" cy="38" r="2.8" fill="#3fb950"/>
  <circle cx="45" cy="38" r="2.8" fill="#e3b341"/>
</svg>"""


def render_navigator_html() -> str:
    return _HTML_TEMPLATE


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>CAM · Common Agents Memory Navigator</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg?v=2"/>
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
  .topbar {
    height: 44px; display: flex; align-items: center; justify-content: space-between;
    padding: 0 14px; background: var(--bg-panel); border-bottom: 1px solid var(--border);
    gap: 12px; user-select: none;
  }
  .brand {
    display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 13.5px;
    letter-spacing: 0.2px; white-space: nowrap;
  }
  .brand-icon {
    width: 22px; height: 22px; flex-shrink: 0;
    filter: drop-shadow(0 0 6px rgba(88, 166, 255, 0.35));
  }
  .vault-badge {
    font-family: var(--font-mono); font-size: 11px; color: var(--text-muted);
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 3px 8px; border-radius: 5px; max-width: 320px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .stats-row {
    display: flex; align-items: center; gap: 8px; font-size: 11.5px; color: var(--text-muted);
  }
  .stat-pill {
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 3px 8px; border-radius: 999px; white-space: nowrap;
  }
  .stat-pill b { color: var(--text); font-weight: 600; }
  .stat-pill.filtered {
    border-color: rgba(227, 179, 65, 0.65);
    background: rgba(227, 179, 65, 0.12);
    color: #f2cc60;
  }
  .stat-pill.filtered b { color: #ffffff; }
  .view-modes {
    display: flex; align-items: center; gap: 3px;
    background: var(--bg-canvas); padding: 3px; border-radius: 6px; border: 1px solid var(--border);
  }
  .btn {
    background: var(--bg-elev); border: 1px solid var(--border);
    padding: 4px 9px; border-radius: 5px; cursor: pointer; color: var(--text-muted);
    transition: background 0.12s, color 0.12s, border-color 0.12s; white-space: nowrap;
  }
  .btn:hover { background: var(--bg-hover); color: var(--text); }
  .btn.active {
    background: var(--bg-active); color: #fff; border-color: var(--accent);
  }
  .view-modes .btn { border: none; background: transparent; padding: 4px 9px; }
  .view-modes .btn.active { background: var(--bg-active); color: #fff; }
  .mini-select {
    background: var(--bg-elev); border: 1px solid var(--border);
    border-radius: 5px; padding: 3px 6px; font-size: 11.5px; color: var(--text);
  }

  .workspace { display: flex; height: calc(100vh - 44px); width: 100%; }

  /* Left Sidebar */
  .sidebar {
    width: 312px; min-width: 240px; max-width: 440px;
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
    padding: 6px 10px; border-bottom: 1px solid var(--border); gap: 5px; flex-wrap: wrap;
  }
  .group-tabs { display: flex; gap: 3px; flex-shrink: 0; }
  .gtab {
    font-size: 11px; padding: 2px 6px; border-radius: 4px; cursor: pointer;
    background: transparent; border: 1px solid transparent; color: var(--text-muted);
    white-space: nowrap;
  }
  .gtab.active { background: var(--bg-elev); border-color: var(--border-strong); color: var(--text); }
  .gtab.has-tag-filter { color: #79c0ff; border-color: rgba(88, 166, 255, 0.45); }
  .proj-select {
    background: var(--bg-canvas); border: 1px solid var(--border);
    border-radius: 4px; padding: 2px 4px; font-size: 11px; max-width: 92px;
  }
  .tag-drawer-btn {
    font-family: var(--font-mono); font-size: 10.8px; padding: 2px 6px; border-radius: 4px;
    cursor: pointer; background: var(--bg-canvas); border: 1px solid var(--border); color: var(--text-muted);
    white-space: nowrap;
  }
  .tag-drawer-btn:hover { border-color: var(--accent); color: var(--text); }
  .tag-drawer-btn.active {
    background: var(--bg-active); border-color: var(--accent); color: #fff; font-weight: 600;
  }
  .tag-drawer {
    display: none; flex-direction: column; gap: 6px;
    padding: 7px 10px; border-bottom: 1px solid var(--border);
    background: #14161b; max-height: 165px; overflow-y: auto; flex-shrink: 0;
  }
  .tag-drawer.open { display: flex; }
  .tag-drawer-hdr {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 10.5px; color: var(--text-muted);
  }
  .tag-drawer-cloud { display: flex; flex-wrap: wrap; gap: 4px; }

  /* Pinned Active Filter Strip (Left Sidebar & Right Reader Header) */
  .filter-strip {
    display: none; flex-wrap: wrap; align-items: center; gap: 5px;
    border-left: 3px solid var(--c-dom);
    background: rgba(227, 179, 65, 0.08);
    flex-shrink: 0;
  }
  .filter-strip.visible { display: flex; }
  .sidebar .filter-strip {
    padding: 6px 9px; border-bottom: 1px solid var(--border);
  }
  .reader-header .filter-strip {
    padding: 5px 9px; border-radius: 5px;
    border: 1px solid rgba(227, 179, 65, 0.32); border-left-width: 3px;
  }
  .filter-strip-label {
    font-size: 10.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.4px; color: var(--c-dom); margin-right: 2px; white-space: nowrap;
  }
  .active-filter-chip {
    font-family: var(--font-mono); font-size: 10.8px; font-weight: 600;
    padding: 2px 7px; border-radius: 999px; cursor: pointer;
    background: rgba(88, 166, 255, 0.22); border: 1px solid var(--accent); color: #ffffff;
    display: inline-flex; align-items: center; gap: 4px; line-height: 1.3;
  }
  .active-filter-chip:hover {
    background: rgba(248, 81, 73, 0.22); border-color: var(--c-bug);
  }
  .active-filter-chip.lacking {
    border-style: dashed; opacity: 0.78;
  }
  .active-filter-chip .chip-x { font-size: 10px; opacity: 0.82; }
  .outside-filter-badge {
    font-size: 10.3px; font-weight: 600; color: var(--c-dom);
    background: rgba(227, 179, 65, 0.14); border: 1px solid rgba(227, 179, 65, 0.4);
    padding: 1px 6px; border-radius: 999px; white-space: nowrap;
  }
  .filter-clear-btn {
    margin-left: auto; font-size: 10.5px; padding: 1px 7px; border-radius: 4px;
    cursor: pointer; background: var(--bg-elev); border: 1px solid var(--border-strong);
    color: var(--text-muted); white-space: nowrap;
  }
  .filter-clear-btn:hover { color: #fff; border-color: var(--c-bug); background: rgba(248, 81, 73, 0.16); }

  .tree-group.tag-selected > .tree-group-hdr {
    background: rgba(88, 166, 255, 0.14); color: #ffffff;
    border: 1px solid rgba(88, 166, 255, 0.4);
  }
  .tree-tag-btn {
    font-family: var(--font-mono); font-size: 10px; padding: 1px 6px; border-radius: 999px;
    border: 1px solid var(--border); background: var(--bg-canvas); color: var(--text-muted);
    cursor: pointer; flex-shrink: 0;
  }
  .tree-tag-btn:hover { border-color: var(--accent); color: #fff; }
  .tree-tag-btn.active {
    background: rgba(88, 166, 255, 0.25); border-color: var(--accent); color: #fff; font-weight: 700;
  }

  .tree-scroll { flex: 1; overflow-y: auto; padding: 6px 6px 16px; }
  .tree-group { margin-bottom: 5px; }
  .tree-group-hdr {
    display: flex; align-items: center; justify-content: space-between;
    padding: 5px 7px; border-radius: 5px; cursor: pointer;
    color: var(--text-muted); font-weight: 600; font-size: 11.5px; user-select: none;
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
    padding: 5px 8px; border-radius: 5px; cursor: pointer; gap: 6px; border: 1px solid transparent;
  }
  .tree-item:hover { background: var(--bg-hover); }
  .tree-item.selected { background: var(--bg-active); border-color: rgba(88, 166, 255, 0.45); }
  .tree-item.search-hit { border-left: 2px solid var(--c-dom); }
  .tree-item-main { display: flex; flex-direction: column; gap: 2px; overflow: hidden; flex: 1; }
  .tree-item-title {
    display: flex; align-items: center; gap: 6px; font-size: 12.2px; color: var(--text);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .tree-item-sub {
    font-size: 10.8px; color: var(--text-dim); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; padding-left: 13px;
  }
  .line-tag { font-family: var(--font-mono); font-size: 10px; color: var(--text-dim); flex-shrink: 0; }
  .line-tag.warn { color: var(--c-dom); }
  .line-tag.over { color: var(--c-bug); font-weight: 700; }

  /* Center Visualization Stage */
  .graph-pane {
    flex: 1.25; position: relative;
    background: radial-gradient(circle at center, #151820 0%, #101114 100%);
    overflow: hidden; display: flex; flex-direction: column; min-width: 320px;
  }
  .graph-pane.hidden, .reader-pane.hidden { display: none; }
  .graph-toolbar {
    position: absolute; top: 10px; left: 10px; right: 10px; z-index: 10;
    display: flex; align-items: flex-start; justify-content: space-between;
    pointer-events: none; gap: 8px; flex-wrap: wrap;
  }
  .graph-toolbar-group {
    display: flex; align-items: center; gap: 4px; pointer-events: auto; flex-wrap: wrap;
    background: rgba(24, 26, 31, 0.9); backdrop-filter: blur(6px);
    padding: 4px 6px; border-radius: 7px; border: 1px solid var(--border);
  }
  .viz-tab {
    font-size: 11.5px; font-weight: 600; padding: 4px 9px; border-radius: 5px;
    border: 1px solid transparent; background: transparent; color: var(--text-muted); cursor: pointer;
  }
  .viz-tab:hover { background: var(--bg-hover); color: var(--text); }
  .viz-tab.active {
    background: var(--bg-active); color: #fff; border-color: var(--accent);
  }
  .graph-legend {
    position: absolute; bottom: 10px; left: 10px; right: 10px; z-index: 10;
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    background: rgba(24, 26, 31, 0.88); backdrop-filter: blur(6px);
    padding: 6px 10px; border-radius: 7px; border: 1px solid var(--border);
    font-size: 11px; color: var(--text-muted); pointer-events: auto; width: fit-content; max-width: calc(100% - 20px);
  }
  .legend-item { display: inline-flex; align-items: center; gap: 5px; }
  .legend-line { width: 18px; height: 0; border-top: 2px solid #a371f7; display: inline-block; }
  .legend-line.wiki { border-top: 2px dashed #8b949e; }
  .legend-line.both { border-top: 2.5px solid #79c0ff; }
  .legend-line.tag  { border-top: 1.5px dotted #555d69; }
  .graph-tooltip {
    position: absolute; pointer-events: none; z-index: 20; display: none;
    background: rgba(18, 20, 25, 0.96); border: 1px solid var(--border-strong);
    border-radius: 7px; padding: 8px 10px; max-width: 320px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.55); font-size: 11.5px;
  }
  #graphSvg { width: 100%; height: 100%; cursor: grab; display: block; }
  #graphSvg:active { cursor: grabbing; }
  .node-label {
    font-size: 11px; fill: #d0d7de; pointer-events: none;
    text-shadow: 0 1px 3px #000, 0 0 5px #000; font-family: var(--font-mono);
  }
  .link-path { fill: none; transition: opacity 0.14s; }

  /* Right Reader Pane */
  .reader-pane {
    flex: 1; min-width: 320px; background: var(--bg-panel);
    border-left: 1px solid var(--border); display: flex; flex-direction: column; overflow: hidden;
  }
  .reader-header {
    padding: 12px 16px 10px; border-bottom: 1px solid var(--border);
    background: var(--bg-elev); display: flex; flex-direction: column; gap: 8px;
  }
  .reader-top-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .crumb {
    font-family: var(--font-mono); font-size: 11.5px; color: var(--text-muted);
    display: flex; align-items: center; gap: 6px; overflow: hidden;
  }
  .cat-badge {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700;
    padding: 2px 7px; border-radius: 4px; text-transform: uppercase;
  }
  .budget-row { display: flex; align-items: center; gap: 10px; font-size: 11px; color: var(--text-muted); }
  .budget-bar {
    flex: 1; max-width: 150px; height: 6px; background: var(--bg-canvas);
    border-radius: 999px; overflow: hidden; border: 1px solid var(--border);
  }
  .budget-fill { height: 100%; background: var(--c-con); transition: width 0.2s; }
  .props-bar { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
  .tag-chip, .src-chip {
    font-family: var(--font-mono); font-size: 10.8px; padding: 2px 8px;
    border-radius: 999px; cursor: pointer;
    background: var(--bg-canvas); border: 1px solid var(--border); color: var(--text-muted);
    display: inline-flex; align-items: center; gap: 4px; line-height: 1.35;
  }
  .tag-chip:hover { border-color: var(--accent); color: var(--text); background: var(--bg-hover); }
  .tag-chip.active {
    background: rgba(88, 166, 255, 0.24);
    border-color: var(--accent);
    color: #ffffff;
    font-weight: 700;
    box-shadow: 0 0 0 1px rgba(88, 166, 255, 0.36);
  }
  .tag-chip .tag-cnt { font-size: 9.8px; color: var(--text-dim); }
  .tag-chip.active .tag-cnt { color: #cfe8ff; }
  .src-chip { cursor: default; border-radius: 4px; color: #a5d6ff; }
  .reader-scroll { flex: 1; overflow-y: auto; padding: 16px 20px 28px; }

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
    <div class="brand">
      <svg class="brand-icon" viewBox="0 0 64 64" aria-hidden="true">
        <defs>
          <linearGradient id="brandMemGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#58a6ff"/>
            <stop offset="100%" stop-color="#d2a8ff"/>
          </linearGradient>
        </defs>
        <path d="M30 14 C30 9,20 7,16 13 C9 13,6 20,9 26 C5 30,5 39,11 43 C11 50,20 55,27 51 C29 51,30 49,30 45 Z"
              fill="#58a6ff" fill-opacity="0.18" stroke="url(#brandMemGrad)" stroke-width="3.4" stroke-linejoin="round"/>
        <path d="M34 14 C34 9,44 7,48 13 C55 13,58 20,55 26 C59 30,59 39,53 43 C53 50,44 55,37 51 C35 51,34 49,34 45 Z"
              fill="#d2a8ff" fill-opacity="0.18" stroke="url(#brandMemGrad)" stroke-width="3.4" stroke-linejoin="round"/>
        <path d="M20 24 L44 24 M20 24 L18 38 L46 38 L44 24" fill="none" stroke="#79c0ff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" opacity="0.88"/>
        <circle cx="20" cy="24" r="3.4" fill="#58a6ff"/>
        <circle cx="44" cy="24" r="3.4" fill="#d2a8ff"/>
        <circle cx="18" cy="38" r="3.1" fill="#3fb950"/>
        <circle cx="46" cy="38" r="3.1" fill="#e3b341"/>
      </svg>
      <span>CAM Memory Navigator</span>
    </div>
    <span class="vault-badge" id="vaultPathBadge" title="Active CAM vault">~/.cam</span>
  </div>
  <div class="stats-row" id="statsRow">
    <span class="stat-pill"><b id="statNotes">0</b> notes</span>
    <span class="stat-pill"><b id="statLinks">0</b> links</span>
    <span class="stat-pill"><b id="statTags">0</b> tags</span>
    <span class="stat-pill"><b id="statProjects">0</b> projects</span>
    <span class="stat-pill" id="statGit">git: —</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;">
    <div class="view-modes">
      <button class="btn" data-view="graph" onclick="setViewMode('graph')">Canvas</button>
      <button class="btn active" data-view="split" onclick="setViewMode('split')">Split</button>
      <button class="btn" data-view="reader" onclick="setViewMode('reader')">Reader</button>
    </div>
    <button class="btn" onclick="reloadVault()" title="Refresh from disk">↻ Refresh</button>
  </div>
</header>

<div class="workspace">
  <!-- LEFT SIDEBAR -->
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
        <button class="gtab" id="gtabTag" data-group="tag" onclick="setGroupBy('tag')">Tags</button>
      </div>
      <div style="display:flex;align-items:center;gap:4px;min-width:0;">
        <button type="button" id="btnTagDrawer" class="tag-drawer-btn" data-action="toggle-tag-drawer"
                title="Browse & toggle #tag filters">#Tags ▾</button>
        <select id="projectSelect" class="proj-select" onchange="onProjectChange()">
          <option value="">All projects</option>
        </select>
      </div>
    </div>
    <div id="leftFilterStrip" class="filter-strip" aria-live="polite"></div>
    <div id="tagDrawer" class="tag-drawer"></div>
    <div class="tree-scroll" id="treeContainer"></div>
  </aside>

  <!-- CENTER: 5 D3 VISUALIZATION MODES -->
  <section class="graph-pane" id="graphPane">
    <div class="graph-toolbar">
      <!-- D3 Visualization Mode Switcher -->
      <div class="graph-toolbar-group" id="vizModeTabs">
        <button class="viz-tab active" data-viz="force" onclick="setVizMode('force')" title="D3 Disjoint Force-Directed Graph + Curved Arcs + Convex Hulls">Force</button>
        <button class="viz-tab" data-viz="bundle" onclick="setVizMode('bundle')" title="D3 Hierarchical Edge Bundling (Radial Ring by Project/Category)">Edge Bundle</button>
        <button class="viz-tab" data-viz="pack" onclick="setVizMode('pack')" title="D3 Zoomable Circle Packing (Nested Groups & Tag Bubbles)">Circle Pack</button>
        <button class="viz-tab" data-viz="alluvial" onclick="setVizMode('alluvial')" title="D3 Alluvial / Sankey Flow (Projects ⇄ Notes ⇄ #Tags)">Tag Flow</button>
        <button class="viz-tab" data-viz="matrix" onclick="setVizMode('matrix')" title="D3 Adjacency & Shared-Tag Co-Occurrence Matrix">Matrix</button>
      </div>

      <!-- Mode-Specific Controls -->
      <div class="graph-toolbar-group" id="vizSubControls"></div>
    </div>

    <svg id="graphSvg"></svg>
    <div class="graph-tooltip" id="graphTooltip"></div>
    <div class="graph-legend" id="graphLegend"></div>
  </section>

  <!-- RIGHT: CONTENT READER -->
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
      <div id="rightFilterStrip" class="filter-strip" aria-live="polite"></div>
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
  "#3fb950", "#d2a8ff", "#e3b341", "#f78166", "#39c5cf",
  "#56d364", "#bc8cff", "#ffa657", "#ff7b72", "#79c0ff"
];
const TAG_PALETTE = [
  "#58a6ff", "#3fb950", "#d2a8ff", "#e3b341", "#f78166",
  "#39c5cf", "#ff7b72", "#79c0ff", "#56d364", "#ffa657",
  "#bc8cff", "#f2cc60"
];

const state = {
  vault: null,
  nodesById: {},
  selectedId: "handoff-current.md",
  currentNote: null,
  showRaw: false,
  viewMode: "split",
  vizMode: "force",        // force | bundle | pack | alluvial | matrix
  groupBy: "category",
  filterPrefix: "",
  filterProject: "",
  selectedTags: new Set(), // normalized lowercase tag keys (AND drill-down)
  tagLabels: new Map(),    // normalized lowercase key -> canonical display tag
  tagDrawerOpen: false,
  hashInitialized: false,
  searchQuery: "",
  searchHits: null,
  // Mode options
  colorMode: "prefix",     // prefix | project | tag
  groupForce: true,        // intra-group cohesion + inter-group separation physics
  showHulls: true,         // d3.polygonHull group hulls in Force view
  hullGroup: "project",    // project | prefix | tag
  showTagEdges: false,
  showLabels: true,
  bundleGroup: "project",  // project | prefix
  packHierarchy: "project-prefix", // project-prefix | prefix-project | tag
  packMetric: "degree",    // degree | lines
  alluvialMaxTags: 16,
  matrixOrder: "prefix",   // prefix | project | degree
  matrixShowTags: true,
  projectColors: {},
  tagColors: {}
};

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escAttr(s) {
  return escHtml(s).replace(/'/g, "&#39;");
}

function normTag(t) {
  return String(t ?? "").trim().replace(/^#+/, "").toLowerCase();
}

function displayTag(t) {
  const k = normTag(t);
  return state.tagLabels.get(k) || String(t ?? "").trim().replace(/^#+/, "");
}

function isTagSelected(t) {
  return state.selectedTags.has(normTag(t));
}

function hasActiveFilters() {
  return Boolean(state.filterPrefix || state.filterProject || state.selectedTags.size > 0);
}

function noteMatchesSelectedTags(n) {
  if (!state.selectedTags.size) return true;
  const nSet = new Set((n.tags || []).map(normTag));
  for (const req of state.selectedTags) {
    if (!nSet.has(req)) return false;
  }
  return true;
}

function noteMatchesAllFilters(n) {
  if (!n) return false;
  if (state.filterPrefix && n.prefix !== state.filterPrefix) return false;
  if (state.filterProject && n.project !== state.filterProject) return false;
  if (!noteMatchesSelectedTags(n)) return false;
  return true;
}

function projectColor(proj) {
  if (!proj || proj === "global") return "#58a6ff";
  if (!state.projectColors[proj]) {
    const idx = Object.keys(state.projectColors).length % PROJECT_PALETTE.length;
    state.projectColors[proj] = PROJECT_PALETTE[idx];
  }
  return state.projectColors[proj];
}

function tagColor(tag) {
  const key = tag || "untagged";
  if (key === "untagged") return "#8b949e";
  if (!state.tagColors[key]) {
    const idx = Object.keys(state.tagColors).length % TAG_PALETTE.length;
    state.tagColors[key] = TAG_PALETTE[idx];
  }
  return state.tagColors[key];
}

function nodeColor(n) {
  if (state.colorMode === "project") return projectColor(n.project);
  if (state.colorMode === "tag") return tagColor(n.primaryTag || (n.tags && n.tags[0]) || "untagged");
  return PREFIX_COLORS[n.prefix] || "#8b949e";
}

function groupColor(key, kind) {
  if (kind === "project") return projectColor(key);
  if (kind === "tag") return tagColor(key);
  return PREFIX_COLORS[key] || "#8b949e";
}

/* -------------------- DATA FETCHING & FILTER SYNC -------------------- */

function readFilterHash() {
  const raw = (window.location.hash || "").replace(/^#/, "");
  if (!raw) return;
  const params = new URLSearchParams(raw);
  const pfx = params.get("prefix") || "";
  if (["arch", "dec", "con", "bug", "dom"].includes(pfx)) state.filterPrefix = pfx;
  const proj = params.get("project") || "";
  if (proj) state.filterProject = proj;
  const tagsParam = params.get("tags") || "";
  if (tagsParam) {
    tagsParam.split(",").map(normTag).filter(Boolean).forEach(k => state.selectedTags.add(k));
  }
}

function writeFilterHash() {
  const params = new URLSearchParams();
  if (state.filterPrefix) params.set("prefix", state.filterPrefix);
  if (state.filterProject) params.set("project", state.filterProject);
  if (state.selectedTags.size) {
    params.set("tags", Array.from(state.selectedTags).map(displayTag).join(","));
  }
  const next = params.toString();
  const target = next ? `#${next}` : (window.location.pathname + window.location.search);
  try { window.history.replaceState(null, "", target); } catch (_) {}
}

async function reloadVault(keepSelection = true) {
  const res = await fetch("/api/vault");
  const data = await res.json();
  state.vault = data;
  state.nodesById = {};
  state.tagLabels = new Map();

  (data.tags || []).forEach(t => {
    const name = typeof t === "string" ? t : t.name;
    const k = normTag(name);
    if (k && !state.tagLabels.has(k)) state.tagLabels.set(k, name);
  });
  (data.nodes || []).forEach(n => {
    state.nodesById[n.id] = n;
    (n.tags || []).forEach(t => {
      const k = normTag(t);
      if (k && !state.tagLabels.has(k)) state.tagLabels.set(k, t);
    });
  });

  if (!state.hashInitialized) {
    state.hashInitialized = true;
    readFilterHash();
  }

  // Prune any selected tags or project that no longer exist in the vault
  for (const k of Array.from(state.selectedTags)) {
    if (!state.tagLabels.has(k)) state.selectedTags.delete(k);
  }

  document.getElementById("vaultPathBadge").textContent = data.vault_path || "~/.cam";
  document.getElementById("vaultPathBadge").title = data.vault_path || "";
  document.getElementById("statProjects").textContent = (data.projects || []).length;
  const g = data.git || {};
  document.getElementById("statGit").textContent = g.active
    ? `git: ${g.branch}${g.dirty ? "*" : ""}`
    : "git: off";

  const sel = document.getElementById("projectSelect");
  const prev = state.filterProject;
  sel.innerHTML = `<option value="">All projects (${(data.projects || []).length})</option>` +
    (data.projects || []).map(p =>
      `<option value="${escAttr(p.name)}">${escHtml(p.name)} (${p.count})</option>`
    ).join("");
  if (prev && (data.projects || []).some(p => p.name === prev)) {
    sel.value = prev;
  } else {
    state.filterProject = "";
  }

  renderSubControls();
  onFiltersChanged(true);
  renderVisualization();

  const target = (keepSelection && state.selectedId) ? state.selectedId : "handoff-current.md";
  await selectNote(target, false);
}

let searchTimer = null;
document.getElementById("searchInput").addEventListener("input", (e) => {
  const q = e.target.value.trim();
  document.getElementById("searchClear").style.display = q ? "block" : "none";
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => runSearch(q), 130);
});
document.getElementById("searchInput").addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (e.target.value) {
      e.stopPropagation();
      clearSearch();
    } else if (hasActiveFilters()) {
      e.stopPropagation();
      clearAllFilters();
    }
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (document.activeElement === document.getElementById("searchInput") && state.searchQuery) return;
  if (state.tagDrawerOpen) {
    state.tagDrawerOpen = false;
    onFiltersChanged(true);
  } else if (hasActiveFilters()) {
    clearAllFilters();
  }
});

async function runSearch(q) {
  state.searchQuery = q;
  if (!q) {
    state.searchHits = null;
    updateTopbarStats();
    renderTree();
    renderVisualization(true);
    return;
  }
  const params = new URLSearchParams({ q });
  const res = await fetch("/api/search?" + params.toString());
  const data = await res.json();
  const map = new Map();
  (data.hits || []).forEach(h => map.set(h.id, h.why));
  const low = q.toLowerCase();
  (state.vault?.nodes || []).forEach(n => {
    if (!map.has(n.id)) {
      const hay = `${n.id} ${n.title} ${(n.tags || []).join(" ")} ${n.summary}`.toLowerCase();
      if (hay.includes(low)) map.set(n.id, "substring");
    }
  });
  state.searchHits = map;
  updateTopbarStats();
  renderTree();
  renderVisualization(true);
}

function clearSearch() {
  document.getElementById("searchInput").value = "";
  document.getElementById("searchClear").style.display = "none";
  state.searchQuery = "";
  state.searchHits = null;
  updateTopbarStats();
  renderTree();
  renderVisualization(true);
}

/* -------------------- UNIFIED FILTERS, STRIPS, TAG DRAWER & TREE -------------------- */

document.addEventListener("click", (e) => {
  const actEl = e.target.closest("[data-action]");
  if (!actEl) return;
  const action = actEl.dataset.action;
  if (action === "toggle-tag") {
    e.stopPropagation();
    toggleTagFilter(actEl.dataset.tag || "", e.altKey);
  } else if (action === "remove-tag") {
    e.stopPropagation();
    const k = normTag(actEl.dataset.tag || "");
    if (k && state.selectedTags.has(k)) {
      state.selectedTags.delete(k);
      onFiltersChanged();
    }
  } else if (action === "clear-prefix") {
    e.stopPropagation();
    state.filterPrefix = "";
    onFiltersChanged();
  } else if (action === "clear-project") {
    e.stopPropagation();
    state.filterProject = "";
    onFiltersChanged();
  } else if (action === "clear-filters") {
    e.stopPropagation();
    clearAllFilters();
  } else if (action === "toggle-tag-drawer") {
    e.stopPropagation();
    state.tagDrawerOpen = !state.tagDrawerOpen;
    onFiltersChanged(true);
  }
});

document.getElementById("prefixPills").addEventListener("click", (e) => {
  const btn = e.target.closest(".fpill");
  if (!btn) return;
  const next = btn.dataset.prefix || "";
  state.filterPrefix = (next && state.filterPrefix === next) ? "" : next;
  onFiltersChanged();
});

function onProjectChange() {
  state.filterProject = document.getElementById("projectSelect").value;
  onFiltersChanged();
}

function setGroupBy(mode) {
  state.groupBy = mode;
  document.querySelectorAll(".gtab").forEach(b =>
    b.classList.toggle("active", b.dataset.group === mode)
  );
  renderTree();
  const mapped = mode === "project" ? "project" : (mode === "tag" ? "tag" : "prefix");
  if (state.vizMode === "force" && state.colorMode !== mapped) {
    setColorMode(mapped, false);
  }
}

function toggleTagFilter(rawTag, exclusive = false) {
  const k = normTag(rawTag);
  if (!k) return;
  if (!state.tagLabels.has(k)) {
    state.tagLabels.set(k, String(rawTag).trim().replace(/^#+/, ""));
  }
  if (exclusive) {
    if (state.selectedTags.size === 1 && state.selectedTags.has(k)) {
      state.selectedTags.clear();
    } else {
      state.selectedTags = new Set([k]);
    }
  } else if (state.selectedTags.has(k)) {
    state.selectedTags.delete(k);
  } else {
    state.selectedTags.add(k);
  }
  onFiltersChanged();
}

function filterByTag(tag, exclusive = false) {
  toggleTagFilter(tag, exclusive);
}

function clearAllFilters() {
  state.filterPrefix = "";
  state.filterProject = "";
  state.selectedTags.clear();
  onFiltersChanged();
}

function filteredBaseNodes() {
  if (!state.vault) return [];
  return (state.vault.nodes || []).filter(noteMatchesAllFilters);
}

function visibleNodes() {
  return filteredBaseNodes().filter(n => !state.searchHits || state.searchHits.has(n.id));
}

function updateTopbarStats() {
  if (!state.vault) return;
  const totalNotes = (state.vault.nodes || []).length;
  const totalLinks = (state.vault.links || []).length;
  const totalTags = (state.vault.tags || []).length;
  const visNodes = visibleNodes();
  const visIds = new Set(visNodes.map(n => n.id));
  const visLinks = (state.vault.links || []).filter(l => visIds.has(l.source) && visIds.has(l.target)).length;
  const narrowed = hasActiveFilters() || Boolean(state.searchHits);

  const notesEl = document.getElementById("statNotes");
  const linksEl = document.getElementById("statLinks");
  const tagsEl  = document.getElementById("statTags");

  notesEl.textContent = narrowed ? `${visNodes.length} / ${totalNotes}` : `${totalNotes}`;
  linksEl.textContent = narrowed ? `${visLinks} / ${totalLinks}` : `${totalLinks}`;
  tagsEl.textContent  = state.selectedTags.size
    ? `${state.selectedTags.size} / ${totalTags}`
    : `${totalTags}`;

  notesEl.parentElement.classList.toggle("filtered", narrowed);
  linksEl.parentElement.classList.toggle("filtered", narrowed);
  tagsEl.parentElement.classList.toggle("filtered", state.selectedTags.size > 0);
}

function buildFilterStripHtml(isRightPane) {
  if (!hasActiveFilters() || !state.vault) return "";
  const totalNotes = (state.vault.nodes || []).length;
  const matchCount = filteredBaseNodes().length;
  const cur = isRightPane ? state.currentNote : null;
  const curTags = new Set(((cur && cur.tags) || []).map(normTag));
  const curIsNote = Boolean(cur && state.nodesById[cur.id]);
  const curMatches = curIsNote ? noteMatchesAllFilters(state.nodesById[cur.id]) : false;

  const chips = [];
  if (state.filterPrefix) {
    chips.push(
      `<button type="button" class="active-filter-chip" data-action="clear-prefix" title="Remove category filter '${escAttr(state.filterPrefix)}'">` +
      `<span>cat:${escHtml(state.filterPrefix)}</span><span class="chip-x">✕</span></button>`
    );
  }
  if (state.filterProject) {
    chips.push(
      `<button type="button" class="active-filter-chip" data-action="clear-project" title="Remove project filter '${escAttr(state.filterProject)}'">` +
      `<span>proj:${escHtml(state.filterProject)}</span><span class="chip-x">✕</span></button>`
    );
  }
  for (const k of state.selectedTags) {
    const disp = displayTag(k);
    const lacks = Boolean(isRightPane && cur && !curTags.has(k));
    const title = lacks
      ? `Active filter #${disp} (not on open note) — click to remove`
      : `Active filter #${disp} — click to remove`;
    chips.push(
      `<button type="button" class="active-filter-chip ${lacks ? 'lacking' : ''}" data-action="remove-tag" data-tag="${escAttr(k)}" title="${escAttr(title)}">` +
      `<span>✓ #${escHtml(disp)}</span><span class="chip-x">✕</span></button>`
    );
  }

  const outsideHtml = (isRightPane && cur && !curMatches)
    ? `<span class="outside-filter-badge" title="Currently open file does not match all active filters">${curIsNote ? "Note outside filter" : "Core file (unfiltered)"}</span>`
    : "";
  const clearLabel = chips.length > 1 ? "Clear all" : "Clear";
  return `<span class="filter-strip-label">Filter (${matchCount}/${totalNotes}):</span>` +
    chips.join("") +
    outsideHtml +
    `<button type="button" class="filter-clear-btn" data-action="clear-filters" title="Clear all active filters (Esc)">${clearLabel}</button>`;
}

function renderFilterStrips() {
  const active = hasActiveFilters();
  const leftEl = document.getElementById("leftFilterStrip");
  const rightEl = document.getElementById("rightFilterStrip");
  if (leftEl) {
    leftEl.classList.toggle("visible", active);
    leftEl.innerHTML = active ? buildFilterStripHtml(false) : "";
  }
  if (rightEl) {
    rightEl.classList.toggle("visible", active);
    rightEl.innerHTML = active ? buildFilterStripHtml(true) : "";
  }
}

function computeFacetedTagCounts() {
  // Count tag occurrences across notes matching current prefix+project+selectedTags (AND drill-down)
  const pool = (state.vault?.nodes || []).filter(n => {
    if (state.filterPrefix && n.prefix !== state.filterPrefix) return false;
    if (state.filterProject && n.project !== state.filterProject) return false;
    return noteMatchesSelectedTags(n);
  });
  const counts = new Map();
  pool.forEach(n => {
    const seen = new Set();
    (n.tags || []).forEach(t => {
      const k = normTag(t);
      if (!k || seen.has(k)) return;
      seen.add(k);
      counts.set(k, (counts.get(k) || 0) + 1);
    });
  });
  // Ensure every selected tag appears even if count dropped to 0
  for (const k of state.selectedTags) {
    if (!counts.has(k)) counts.set(k, 0);
  }
  return counts;
}

function renderTagDrawer() {
  const drawer = document.getElementById("tagDrawer");
  const btn = document.getElementById("btnTagDrawer");
  const gtabTag = document.getElementById("gtabTag");
  const selCount = state.selectedTags.size;

  if (gtabTag) {
    gtabTag.textContent = selCount > 0 ? `Tags (${selCount})` : "Tags";
    gtabTag.classList.toggle("has-tag-filter", selCount > 0);
  }
  if (btn) {
    btn.textContent = selCount > 0
      ? `#Tags (${selCount}) ${state.tagDrawerOpen ? "▴" : "▾"}`
      : `#Tags ${state.tagDrawerOpen ? "▴" : "▾"}`;
    btn.classList.toggle("active", state.tagDrawerOpen || selCount > 0);
  }
  if (!drawer) return;
  drawer.classList.toggle("open", state.tagDrawerOpen);
  if (!state.tagDrawerOpen || !state.vault) {
    drawer.innerHTML = "";
    return;
  }

  const faceted = computeFacetedTagCounts();
  const allKeys = Array.from(state.tagLabels.keys());
  // Selected tags pinned first, then co-occurring tags (count > 0) sorted by count, then remaining tags dimmed
  allKeys.sort((a, b) => {
    const sa = state.selectedTags.has(a) ? 1 : 0;
    const sb = state.selectedTags.has(b) ? 1 : 0;
    if (sa !== sb) return sb - sa;
    const ca = faceted.get(a) || 0;
    const cb = faceted.get(b) || 0;
    if (ca !== cb) return cb - ca;
    return a.localeCompare(b);
  });

  const chipsHtml = allKeys.map(k => {
    const active = state.selectedTags.has(k);
    const cnt = faceted.get(k) || 0;
    const disp = displayTag(k);
    const dimStyle = (!active && cnt === 0) ? 'style="opacity:0.42;"' : "";
    return `<button type="button" class="tag-chip ${active ? 'active' : ''}" data-action="toggle-tag" data-tag="${escAttr(k)}" aria-pressed="${active}" ${dimStyle} title="${active ? 'Remove' : 'Add'} #${escAttr(disp)} filter (${cnt} matching notes; Alt+click for exclusive)">` +
      `<span>${active ? '✓ ' : ''}#${escHtml(disp)}</span>` +
      `<span class="tag-cnt">${cnt}</span>` +
      `${active ? '<span style="font-size:9.5px;">✕</span>' : ''}</button>`;
  }).join("");

  drawer.innerHTML = `
    <div class="tag-drawer-hdr">
      <span>Click tags to drill down (AND) · Alt+click for single tag</span>
      ${selCount ? `<button type="button" class="filter-clear-btn" data-action="clear-filters">Clear (${selCount})</button>` : ""}
    </div>
    <div class="tag-drawer-cloud">${chipsHtml}</div>
  `;
}

function onFiltersChanged(skipViz = false) {
  document.querySelectorAll("#prefixPills .fpill").forEach(b =>
    b.classList.toggle("active", (b.dataset.prefix || "") === state.filterPrefix)
  );
  const sel = document.getElementById("projectSelect");
  if (sel && sel.value !== state.filterProject) sel.value = state.filterProject;

  writeFilterHash();
  updateTopbarStats();
  renderFilterStrips();
  renderTagDrawer();
  renderTree();
  if (!skipViz) renderVisualization();
  if (state.currentNote) renderCurrentNote();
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

  const specials = state.vault.special || [];
  if (specials.length) {
    html += `<div class="tree-group">
      <div class="tree-group-hdr" onclick="this.parentElement.classList.toggle('collapsed')">
        <span class="tree-group-left"><span class="caret">▼</span><span class="dot dot-core"></span>Vault Core</span>
        <span class="tree-count" title="Always pinned regardless of note filters">${specials.length}</span>
      </div>
      <div class="tree-items">
        ${specials.map(sp => `
          <div class="tree-item ${state.selectedId === sp.id ? 'selected' : ''}"
               onclick="selectNote('${escAttr(sp.id)}', true)">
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
      const seenNorm = new Set();
      tags.forEach(t => {
        const nk = normTag(t) || "untagged";
        if (seenNorm.has(nk)) return;
        seenNorm.add(nk);
        const disp = nk === "untagged" ? "untagged" : displayTag(nk);
        if (!groups.has(disp)) groups.set(disp, []);
        groups.get(disp).push(n);
      });
    });
  }

  const entries = Array.from(groups.entries()).filter(([, arr]) => arr.length > 0);
  if (state.groupBy === "tag") {
    // Pin selected tags to the very top so active tag filters are immediately visible, then sort by count
    entries.sort((a, b) => {
      const sa = isTagSelected(a[0]) ? 1 : 0;
      const sb = isTagSelected(b[0]) ? 1 : 0;
      if (sa !== sb) return sb - sa;
      return b[1].length - a[1].length || a[0].localeCompare(b[0]);
    });
  } else if (state.groupBy === "project") {
    entries.sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  }

  if (!entries.length) {
    html += `<div style="padding:16px 12px;color:var(--text-muted);text-align:center;display:flex;flex-direction:column;gap:8px;align-items:center;">
      <div>No notes match ${hasActiveFilters() ? "the active filters" : "your search"}.</div>
      ${hasActiveFilters() ? `<button type="button" class="btn" data-action="clear-filters">Clear active filters</button>` : ""}
    </div>`;
  }

  for (const [gKey, items] of entries) {
    const isTagGroup = state.groupBy === "tag" && gKey !== "untagged";
    const tagSel = isTagGroup && isTagSelected(gKey);
    const label = state.groupBy === "category"
      ? (PREFIX_LABELS[gKey] || gKey)
      : (state.groupBy === "tag" ? `${tagSel ? "✓ " : ""}#${gKey}` : gKey);
    const dotStyle = state.groupBy === "category"
      ? `background:${PREFIX_COLORS[gKey] || '#8b949e'}`
      : (state.groupBy === "project" ? `background:${projectColor(gKey)}` : `background:${tagColor(gKey)}`);

    const tagBtnHtml = isTagGroup
      ? `<button type="button" class="tree-tag-btn ${tagSel ? 'active' : ''}" data-action="toggle-tag" data-tag="${escAttr(gKey)}" aria-pressed="${tagSel}" title="${tagSel ? 'Remove' : 'Filter by'} #${escAttr(gKey)}">${tagSel ? '✓ Filtered' : 'Filter'}</button>`
      : "";

    html += `<div class="tree-group ${tagSel ? 'tag-selected' : ''}">
      <div class="tree-group-hdr" onclick="this.parentElement.classList.toggle('collapsed')">
        <span class="tree-group-left">
          <span class="caret">▼</span>
          <span class="dot" style="${dotStyle}"></span>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escHtml(label)}</span>
        </span>
        <span style="display:flex;align-items:center;gap:4px;flex-shrink:0;">
          ${tagBtnHtml}
          <span class="tree-count">${items.length}</span>
        </span>
      </div>
      <div class="tree-items">
        ${items.map(n => {
          const hitWhy = state.searchHits ? state.searchHits.get(n.id) : "";
          return `<div class="tree-item ${state.selectedId === n.id ? 'selected' : ''} ${hitWhy ? 'search-hit' : ''}"
                       onclick="selectNote('${escAttr(n.id)}', true)">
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

/* -------------------- VISUALIZATION DISPATCHER & CONTROLS -------------------- */

let gCtx = {
  sim: null,
  svg: null,
  zoomBehavior: null,
  rootG: null,
  nodes: [],
  links: [],
  adj: new Map(),
  posCache: new Map(),
  hoveredId: null,
  width: 800,
  height: 600,
  fallbackTimer: null,
  packZoomReset: null
};

function setVizMode(mode) {
  state.vizMode = mode;
  hideTooltip();
  document.querySelectorAll("#vizModeTabs .viz-tab").forEach(b =>
    b.classList.toggle("active", b.dataset.viz === mode)
  );
  renderSubControls();
  renderVisualization();
}

function renderSubControls() {
  const bar = document.getElementById("vizSubControls");
  const m = state.vizMode;
  if (m === "force") {
    bar.innerHTML = `
      <span style="font-size:11px;color:var(--text-muted);padding:0 3px;">Group:</span>
      <button class="btn ${state.colorMode === 'prefix' ? 'active' : ''}" onclick="setColorMode('prefix')">Category</button>
      <button class="btn ${state.colorMode === 'project' ? 'active' : ''}" onclick="setColorMode('project')">Project</button>
      <button class="btn ${state.colorMode === 'tag' ? 'active' : ''}" onclick="setColorMode('tag')">Tags</button>
      <button class="btn ${state.groupForce ? 'active' : ''}" onclick="toggleGroupForce()" title="Pull group items together & separate distinct groups">Separate</button>
      <button class="btn ${state.showHulls ? 'active' : ''}" onclick="toggleHulls()" title="Draggable convex cluster hulls (d3.polygonHull)">Hulls</button>
      <button class="btn ${state.showTagEdges ? 'active' : ''}" onclick="toggleTagEdges()">Tag Edges</button>
      <button class="btn ${state.showLabels ? 'active' : ''}" onclick="toggleLabels()">Labels</button>
      <button class="btn" onclick="fitGraph()" title="Fit all nodes">⊡ Fit</button>
      <button class="btn" onclick="reheatGraph()" title="Re-run physics">⚡</button>
    `;
  } else if (m === "bundle") {
    bar.innerHTML = `
      <span style="font-size:11px;color:var(--text-muted);padding:0 4px;">Ring:</span>
      <button class="btn ${state.bundleGroup === 'project' ? 'active' : ''}" onclick="state.bundleGroup='project';renderSubControls();renderVisualization();">By Project</button>
      <button class="btn ${state.bundleGroup === 'prefix' ? 'active' : ''}" onclick="state.bundleGroup='prefix';renderSubControls();renderVisualization();">By Category</button>
      <button class="btn ${state.showTagEdges ? 'active' : ''}" onclick="toggleTagEdges()">+ Shared Tags</button>
      <button class="btn" onclick="fitCurrentSvg()">⊡ Fit</button>
    `;
  } else if (m === "pack") {
    bar.innerHTML = `
      <select class="mini-select" onchange="state.packHierarchy=this.value;renderVisualization();">
        <option value="project-prefix" ${state.packHierarchy === 'project-prefix' ? 'selected' : ''}>Group: Project → Category</option>
        <option value="prefix-project" ${state.packHierarchy === 'prefix-project' ? 'selected' : ''}>Group: Category → Project</option>
        <option value="tag" ${state.packHierarchy === 'tag' ? 'selected' : ''}>Group: #Tag Clusters</option>
      </select>
      <button class="btn ${state.packMetric === 'degree' ? 'active' : ''}" onclick="state.packMetric='degree';renderSubControls();renderVisualization();">Size: Links</button>
      <button class="btn ${state.packMetric === 'lines' ? 'active' : ''}" onclick="state.packMetric='lines';renderSubControls();renderVisualization();">Size: Lines</button>
      <button class="btn ${state.showLabels ? 'active' : ''}" onclick="toggleLabels()" title="Show or hide circle labels">Labels</button>
      <button class="btn" onclick="if(gCtx.packZoomReset) gCtx.packZoomReset()">⊡ Reset Zoom</button>
    `;
  } else if (m === "alluvial") {
    bar.innerHTML = `
      <button class="btn ${state.colorMode === 'prefix' ? 'active' : ''}" onclick="setColorMode('prefix')">Color: Category</button>
      <button class="btn ${state.colorMode === 'project' ? 'active' : ''}" onclick="setColorMode('project')">Color: Project</button>
      <button class="btn ${state.alluvialMaxTags === 16 ? 'active' : ''}" onclick="state.alluvialMaxTags=(state.alluvialMaxTags===16?40:16);renderSubControls();renderVisualization();">
        ${state.alluvialMaxTags === 16 ? 'Top 16 Tags' : 'All Tags'}
      </button>
      <button class="btn" onclick="fitCurrentSvg()">⊡ Fit</button>
    `;
  } else if (m === "matrix") {
    bar.innerHTML = `
      <span style="font-size:11px;color:var(--text-muted);padding:0 4px;">Order:</span>
      <button class="btn ${state.matrixOrder === 'prefix' ? 'active' : ''}" onclick="state.matrixOrder='prefix';renderSubControls();renderVisualization();">Category</button>
      <button class="btn ${state.matrixOrder === 'project' ? 'active' : ''}" onclick="state.matrixOrder='project';renderSubControls();renderVisualization();">Project</button>
      <button class="btn ${state.matrixOrder === 'degree' ? 'active' : ''}" onclick="state.matrixOrder='degree';renderSubControls();renderVisualization();">Links</button>
      <button class="btn ${state.matrixShowTags ? 'active' : ''}" onclick="state.matrixShowTags=!state.matrixShowTags;renderSubControls();renderVisualization();">Shared Tags</button>
      <button class="btn" onclick="fitCurrentSvg()">⊡ Fit</button>
    `;
  }
}

function renderLegend() {
  const leg = document.getElementById("graphLegend");
  const m = state.vizMode;
  let cats = "";
  if ((m === "force" || m === "alluvial") && state.colorMode === "project") {
    cats = (state.vault?.projects || []).map(p =>
      `<span class="legend-item"><span class="dot" style="background:${projectColor(p.name)}"></span>${escHtml(p.name)}</span>`
    ).join("");
  } else if (m === "force" && state.colorMode === "tag" && gCtx.groupMeta && gCtx.groupMeta.size) {
    cats = Array.from(gCtx.groupMeta.values()).slice(0, 8).map(g =>
      `<span class="legend-item"><span class="dot" style="background:${tagColor(g.key)}"></span>${escHtml(g.label)}</span>`
    ).join("");
  } else {
    cats = `
      <span class="legend-item"><span class="dot dot-arch"></span>arch</span>
      <span class="legend-item"><span class="dot dot-dec"></span>dec</span>
      <span class="legend-item"><span class="dot dot-con"></span>con</span>
      <span class="legend-item"><span class="dot dot-bug"></span>bug</span>
      <span class="legend-item"><span class="dot dot-dom"></span>dom</span>
    `;
  }
  if (m === "force") {
    leg.innerHTML = `${cats}
      <span style="color:var(--border-strong)">|</span>
      <span class="legend-item"><span class="legend-line both"></span>YAML + [[link]]</span>
      <span class="legend-item"><span class="legend-line"></span>YAML links:</span>
      <span class="legend-item"><span class="legend-line wiki"></span>inline [[link]]</span>
      ${state.showTagEdges ? '<span class="legend-item"><span class="legend-line tag"></span>shared tag</span>' : ''}`;
  } else if (m === "bundle") {
    leg.innerHTML = `${cats}
      <span style="color:var(--border-strong)">|</span>
      <span class="legend-item"><span style="width:16px;border-top:2.5px solid #58a6ff;display:inline-block"></span>→ outgoing</span>
      <span class="legend-item"><span style="width:16px;border-top:2.5px solid #3fb950;display:inline-block"></span>← incoming backlink</span>
      <span class="legend-item"><span style="width:16px;border-top:2.5px solid #e3b341;display:inline-block"></span>↔ bidirectional</span>`;
  } else if (m === "pack") {
    leg.innerHTML = `${cats}
      <span style="color:var(--border-strong)">|</span>
      <span>Click any outer group/tag circle to zoom in · Click background to zoom out · Hover/select a note to reveal cross-group link arcs</span>`;
  } else if (m === "alluvial") {
    leg.innerHTML = `${cats}
      <span style="color:var(--border-strong)">|</span>
      <span>Left: <b>Projects</b> ⇄ Center: <b>Notes</b> ⇄ Right: <b>#Tags</b> (click a #tag to filter, hover any column item to trace flows)</span>`;
  } else if (m === "matrix") {
    leg.innerHTML = `${cats}
      <span style="color:var(--border-strong)">|</span>
      <span class="legend-item"><span style="width:11px;height:11px;background:#58a6ff;border-radius:2px;display:inline-block"></span>Direct link (row → col)</span>
      ${state.matrixShowTags ? '<span class="legend-item"><span style="width:11px;height:11px;background:rgba(227,179,65,0.42);border-radius:2px;display:inline-block"></span>Shared #tags</span>' : ''}`;
  }
}

function renderVisualization(softUpdateOnly = false) {
  if (!state.vault || state.viewMode === "reader") return;
  renderLegend();
  if (softUpdateOnly && state.vizMode === "force" && gCtx.nodeSel) {
    updateForceVisuals();
    return;
  }
  if (gCtx.sim) { gCtx.sim.stop(); gCtx.sim = null; }
  if (gCtx.fallbackTimer) { clearInterval(gCtx.fallbackTimer); gCtx.fallbackTimer = null; }
  gCtx.nodeSel = null; gCtx.linkSel = null; gCtx.groupMeta = null; gCtx.retargetGroups = null; gCtx.packZoomReset = null; gCtx.updatePackSelection = null; gCtx.updatePackLabels = null;

  const svgEl = document.getElementById("graphSvg");
  const rect = svgEl.getBoundingClientRect();
  const width = Math.max(360, rect.width || 720);
  const height = Math.max(320, rect.height || 540);
  gCtx.width = width;
  gCtx.height = height;

  const baseNodes = filteredBaseNodes();
  const allowed = new Set(baseNodes.map(n => n.id));
  const baseLinks = (state.vault.links || []).filter(l => allowed.has(l.source) && allowed.has(l.target));

  if (!window.d3) {
    renderOfflineFallbackGraph(svgEl, width, height, baseNodes, baseLinks);
    return;
  }

  if (state.vizMode === "force") {
    buildForceGraph(svgEl, width, height, baseNodes, baseLinks);
  } else if (state.vizMode === "bundle") {
    buildEdgeBundling(svgEl, width, height, baseNodes, baseLinks);
  } else if (state.vizMode === "pack") {
    buildCirclePacking(svgEl, width, height, baseNodes, baseLinks);
  } else if (state.vizMode === "alluvial") {
    buildAlluvialTagFlow(svgEl, width, height, baseNodes, baseLinks);
  } else if (state.vizMode === "matrix") {
    buildAdjacencyMatrix(svgEl, width, height, baseNodes, baseLinks);
  }
}

function fitCurrentSvg() {
  if (state.vizMode === "force") { fitGraph(); return; }
  if (!window.d3 || !gCtx.svg || !gCtx.zoomBehavior) return;
  gCtx.svg.transition().duration(320).call(gCtx.zoomBehavior.transform, d3.zoomIdentity);
}

/* ============================================================================
 * MODE 1: DISJOINT FORCE-DIRECTED GRAPH + CURVED ARCS + CONVEX GROUP HULLS
 * ============================================================================ */

function computeSharedTagLinks(nodes, existingPairs) {
  const tagMap = new Map();
  nodes.forEach(n => {
    (n.tags || []).forEach(t => {
      const nk = normTag(t);
      if (!nk || nk === "global" || nk.length < 2 || state.selectedTags.has(nk)) return;
      const disp = displayTag(nk);
      if (!tagMap.has(disp)) tagMap.set(disp, []);
      tagMap.get(disp).push(n.id);
    });
  });
  const extra = [];
  for (const [tag, ids] of tagMap.entries()) {
    if (ids.length < 2 || ids.length > 7) continue;
    for (let i = 0; i < ids.length - 1; i++) {
      const a = ids[i], b = ids[i + 1];
      const k1 = `${a}->${b}`, k2 = `${b}->${a}`;
      if (!existingPairs.has(k1) && !existingPairs.has(k2)) {
        existingPairs.add(k1);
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
  const pad = (d.target.radius || 9) + (d.kind === "tag" ? 2 : 6);
  const ratio = Math.max(0, (dist - pad) / dist);
  const ex = sx + dx * ratio;
  const ey = sy + dy * ratio;
  const dr = dist * 1.18;
  return `M${sx.toFixed(1)},${sy.toFixed(1)}A${dr.toFixed(1)},${dr.toFixed(1)} 0 0,1 ${ex.toFixed(1)},${ey.toFixed(1)}`;
}

function assignForceGroups(nodes, links, width, height, initializePositions = false) {
  const tagFreq = new Map();
  nodes.forEach(n => {
    (n.tags || []).forEach(t => {
      const nk = normTag(t);
      if (nk) tagFreq.set(nk, (tagFreq.get(nk) || 0) + 1);
    });
  });

  function pickPrimaryTag(n) {
    const raw = (n.tags || []).filter(Boolean);
    if (!raw.length) return "untagged";
    // Exclude active filter tags when other tags exist so filtered views still differentiate sub-clusters
    const nonSelected = raw.filter(t => !state.selectedTags.has(normTag(t)));
    const base = nonSelected.length ? nonSelected : raw;
    const nonGlobal = base.filter(t => normTag(t) !== "global");
    const pool = nonGlobal.length ? nonGlobal : base;
    const chosen = pool.slice().sort((a, b) =>
      ((tagFreq.get(normTag(b)) || 0) - (tagFreq.get(normTag(a)) || 0)) || a.localeCompare(b)
    )[0];
    return displayTag(chosen);
  }

  const gKind = state.colorMode; // prefix | project | tag
  nodes.forEach(n => {
    n.primaryTag = pickPrimaryTag(n);
    if (gKind === "project") {
      n.groupKey = n.project || "global";
      n.groupLabel = n.groupKey;
    } else if (gKind === "tag") {
      n.groupKey = n.primaryTag;
      n.groupLabel = `#${n.primaryTag}`;
    } else {
      n.groupKey = n.prefix || "arch";
      n.groupLabel = n.groupKey;
    }
  });

  const byGrp = d3.group(nodes, d => d.groupKey);
  const baseOrder = Array.from(byGrp.entries())
    .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
    .map(([k]) => k);

  // Order groups around the ring so cross-linked groups sit adjacent
  const crossWeight = new Map();
  const nodeGrp = new Map(nodes.map(n => [n.id, n.groupKey]));
  links.forEach(l => {
    const sId = typeof l.source === "object" ? l.source.id : l.source;
    const tId = typeof l.target === "object" ? l.target.id : l.target;
    const ga = nodeGrp.get(sId), gb = nodeGrp.get(tId);
    if (ga && gb && ga !== gb) {
      const pair = ga < gb ? `${ga}||${gb}` : `${gb}||${ga}`;
      crossWeight.set(pair, (crossWeight.get(pair) || 0) + 1);
    }
  });

  const orderedKeys = [];
  const remaining = new Set(baseOrder);
  while (remaining.size) {
    if (!orderedKeys.length) {
      const first = baseOrder.find(k => remaining.has(k));
      orderedKeys.push(first);
      remaining.delete(first);
    } else {
      const prev = orderedKeys[orderedKeys.length - 1];
      let bestK = null, bestW = -1;
      for (const cand of baseOrder) {
        if (!remaining.has(cand)) continue;
        const pair = prev < cand ? `${prev}||${cand}` : `${cand}||${prev}`;
        const w = crossWeight.get(pair) || 0;
        if (w > bestW) { bestW = w; bestK = cand; }
      }
      orderedKeys.push(bestK);
      remaining.delete(bestK);
    }
  }

  const G = orderedKeys.length;
  const ringR = (G <= 1 || !state.groupForce)
    ? 0
    : Math.min(Math.max(165, Math.min(width, height) * 0.38), 110 + G * 24);

  const meta = new Map();
  orderedKeys.forEach((key, idx) => {
    const members = byGrp.get(key) || [];
    const angle = (idx / Math.max(1, G)) * Math.PI * 2 - Math.PI / 2;
    const ax = G <= 1 ? 0 : Math.cos(angle) * ringR;
    const ay = G <= 1 ? 0 : Math.sin(angle) * ringR;
    const rad = 40 + 28 * Math.sqrt(members.length);
    meta.set(key, {
      key,
      kind: gKind,
      label: members[0]?.groupLabel || key,
      members,
      rad,
      ax,
      ay,
      cx: ax,
      cy: ay,
      pinned: false,
      dragging: false
    });
    if (initializePositions) {
      members.forEach((m, j) => {
        const cached = gCtx.posCache.get(m.id);
        if (cached && Number.isFinite(cached.x) && Number.isFinite(cached.y)) {
          m.x = cached.x;
          m.y = cached.y;
          m._fromCache = true;
        } else {
          const aLocal = j * 2.39996;
          const rLocal = members.length === 1 ? 0 : 14 * Math.sqrt(j + 1);
          m.x = ax + Math.cos(aLocal) * rLocal;
          m.y = ay + Math.sin(aLocal) * rLocal;
        }
      });
    }
  });

  gCtx.groupMeta = meta;
  return meta;
}

function buildForceGraph(svgEl, width, height, baseNodes, baseLinks) {
  const nodes = baseNodes.map(n => {
    const deg = (n.in_degree || 0) + (n.out_degree || 0);
    return {
      ...n,
      radius: Math.min(18, 7.5 + Math.sqrt(deg) * 2.6),
      x: 0,
      y: 0
    };
  });

  const pairSet = new Set(baseLinks.map(l => `${l.source}->${l.target}`));
  const links = baseLinks.map(l => ({ ...l }));
  if (state.showTagEdges) links.push(...computeSharedTagLinks(nodes, pairSet));

  const degById = new Map();
  nodes.forEach(n => degById.set(n.id, 0));
  links.forEach(l => {
    degById.set(l.source, (degById.get(l.source) || 0) + 1);
    degById.set(l.target, (degById.get(l.target) || 0) + 1);
  });

  const adj = new Map();
  nodes.forEach(n => adj.set(n.id, new Set([n.id])));
  links.forEach(l => {
    adj.get(l.source)?.add(l.target);
    adj.get(l.target)?.add(l.source);
  });

  gCtx.nodes = nodes;
  gCtx.links = links;
  gCtx.adj = adj;

  assignForceGroups(nodes, links, width, height, true);

  const svg = d3.select(svgEl).attr("viewBox", [-width / 2, -height / 2, width, height]);
  svg.selectAll("*").remove();

  const defs = svg.append("defs");
  [
    { id: "both", color: "#79c0ff" },
    { id: "frontmatter", color: "#a371f7" },
    { id: "wikilink", color: "#8b949e" }
  ].forEach(m => {
    defs.append("marker")
      .attr("id", `arrow-${m.id}`)
      .attr("viewBox", "0 -5 10 10")
      .attr("refX", 7).attr("refY", 0)
      .attr("markerWidth", 6).attr("markerHeight", 6)
      .attr("orient", "auto")
      .append("path").attr("fill", m.color).attr("d", "M0,-4L10,0L0,4");
  });

  const rootG = svg.append("g");
  gCtx.svg = svg;
  gCtx.rootG = rootG;

  const zoom = d3.zoom().scaleExtent([0.22, 4.5]).on("zoom", e => rootG.attr("transform", e.transform));
  svg.call(zoom);
  gCtx.zoomBehavior = zoom;

  const hullLayer = rootG.append("g").attr("class", "hulls-layer");
  const hullLabelLayer = rootG.append("g").attr("class", "hull-labels-layer");

  const linkSel = rootG.append("g")
    .selectAll("path")
    .data(links)
    .join("path")
    .attr("class", "link-path")
    .attr("stroke", d => d.kind === "both" ? "#79c0ff" : (d.kind === "frontmatter" ? "#a371f7" : (d.kind === "tag" ? "#484f58" : "#8b949e")))
    .attr("stroke-width", d => d.kind === "both" ? 2.1 : (d.kind === "tag" ? 1.1 : 1.5))
    .attr("stroke-dasharray", d => d.kind === "wikilink" ? "5,3" : (d.kind === "tag" ? "2,3" : null))
    .attr("marker-end", d => d.kind === "tag" ? null : `url(#arrow-${d.kind})`);

  const nodeSel = rootG.append("g")
    .selectAll("g")
    .data(nodes, d => d.id)
    .join("g")
    .style("cursor", "pointer")
    .on("click", (event, d) => { event.stopPropagation(); selectNote(d.id, false); })
    .on("mouseenter", (event, d) => { gCtx.hoveredId = d.id; showNodeTooltip(event, d); updateForceVisuals(); })
    .on("mousemove", (event) => moveTooltip(event))
    .on("mouseleave", () => { gCtx.hoveredId = null; hideTooltip(); updateForceVisuals(); });

  nodeSel.append("circle").attr("class", "node-ring").attr("r", d => d.radius + 4)
    .attr("fill", "none").attr("stroke", "transparent").attr("stroke-width", 2);
  nodeSel.append("circle").attr("class", "node-core").attr("r", d => d.radius)
    .attr("stroke", "#0d1117").attr("stroke-width", 1.6);
  nodeSel.append("text").attr("class", "node-label")
    .attr("x", d => d.radius + 5).attr("y", 3.5).text(d => d.id);

  const hullCurve = d3.line().curve(d3.curveCatmullRomClosed.alpha(0.7));

  const hullDrag = d3.drag()
    .on("start", function(e, d) {
      const g = gCtx.groupMeta?.get(d.key);
      if (!g) return;
      g.dragging = true;
      g.pinned = true;
      g.ax = g.cx;
      g.ay = g.cy;
      d3.select(this).style("cursor", "grabbing");
      if (!e.active && gCtx.sim) gCtx.sim.alphaTarget(0.3).restart();
    })
    .on("drag", function(e, d) {
      const g = gCtx.groupMeta?.get(d.key);
      if (!g) return;
      g.ax += e.dx;
      g.ay += e.dy;
      g.members.forEach(m => {
        m.x += e.dx;
        m.y += e.dy;
      });
    })
    .on("end", function(e, d) {
      const g = gCtx.groupMeta?.get(d.key);
      if (g) g.dragging = false;
      d3.select(this).style("cursor", "grab");
      if (!e.active && gCtx.sim) gCtx.sim.alphaTarget(0);
    });

  function updateHulls() {
    if (!state.showHulls || !gCtx.groupMeta) {
      hullLayer.selectAll("*").remove();
      hullLabelLayer.selectAll("*").remove();
      return;
    }
    const selNote = state.nodesById[state.selectedId];
    const activeGroupKey = gCtx.nodes.find(n => n.id === (gCtx.hoveredId || selNote?.id))?.groupKey || null;
    const hullData = [];
    for (const g of gCtx.groupMeta.values()) {
      if (g.members.length < 1) continue;
      const pts = [];
      g.members.forEach(m => {
        const pad = m.radius + 22;
        for (let k = 0; k < 12; k++) {
          const a = (k / 12) * Math.PI * 2;
          pts.push([m.x + Math.cos(a) * pad, m.y + Math.sin(a) * pad]);
        }
      });
      const hull = d3.polygonHull(pts);
      if (hull) {
        const topPt = hull.reduce((best, p) => (p[1] < best[1] ? p : best), hull[0]);
        hullData.push({
          key: g.key,
          label: g.label,
          count: g.members.length,
          pinned: g.pinned,
          isActiveGroup: g.key === activeGroupKey,
          hull,
          topPt,
          color: groupColor(g.key, g.kind)
        });
      }
    }

    hullLayer.selectAll("path")
      .data(hullData, d => `${state.colorMode}:${d.key}`)
      .join(
        enter => {
          const p = enter.append("path")
            .style("cursor", "grab")
            .on("dblclick", (event, d) => {
              event.stopPropagation();
              const g = gCtx.groupMeta?.get(d.key);
              if (g) { g.pinned = false; if (gCtx.sim) gCtx.sim.alpha(0.6).restart(); }
            })
            .call(hullDrag);
          p.append("title");
          return p;
        }
      )
      .attr("d", d => hullCurve(d.hull))
      .attr("fill", d => d.color)
      .attr("fill-opacity", d => d.isActiveGroup ? 0.115 : 0.065)
      .attr("stroke", d => d.color)
      .attr("stroke-opacity", d => d.isActiveGroup ? 0.56 : 0.28)
      .attr("stroke-width", d => d.isActiveGroup ? 1.8 : 1.2)
      .attr("stroke-dasharray", d => d.pinned ? null : "4,3")
      .select("title")
      .text(d => `${d.label} (${d.count} ${d.count === 1 ? "note" : "notes"}) — drag to move group${d.pinned ? ", double-click to unpin" : ""}`);

    hullLabelLayer.selectAll("text")
      .data(hullData, d => `${state.colorMode}:${d.key}`)
      .join("text")
      .attr("x", d => d.topPt[0])
      .attr("y", d => d.topPt[1] - 6)
      .attr("text-anchor", "middle")
      .attr("fill", d => d.color)
      .attr("opacity", d => d.isActiveGroup ? 0.96 : 0.75)
      .style("font-size", d => d.isActiveGroup ? "11.2px" : "10.5px")
      .style("font-weight", "700")
      .style("font-family", "var(--font-mono)")
      .style("pointer-events", "none")
      .text(d => d.pinned ? `📌 ${d.label}` : d.label);
  }

  // Custom group clustering + inter-group separation force
  function forceGroupCluster(alpha) {
    if (!state.groupForce || !gCtx.groupMeta || gCtx.groupMeta.size === 0) return;
    const groups = Array.from(gCtx.groupMeta.values());
    const selNoteId = gCtx.hoveredId || state.selectedId;
    const activeGroupKey = nodes.find(n => n.id === selNoteId)?.groupKey || null;

    for (const g of groups) {
      if (!g.members.length) continue;
      let sx = 0, sy = 0;
      for (const m of g.members) { sx += m.x || 0; sy += m.y || 0; }
      g.cx = sx / g.members.length;
      g.cy = sy / g.members.length;
    }

    // 1. Intra-group cohesion: pull items tightly toward their own group centroid + anchor
    const cohBase = 0.36 * alpha;
    for (const g of groups) {
      const tx = g.pinned ? g.ax : (g.cx * 0.62 + g.ax * 0.38);
      const ty = g.pinned ? g.ay : (g.cy * 0.62 + g.ay * 0.38);
      const coh = (g.key === activeGroupKey ? 1.15 : 1.0) * cohBase;
      for (const m of g.members) {
        if (m.fx != null) continue;
        m.vx += (tx - m.x) * coh;
        m.vy += (ty - m.y) * coh;
      }
    }

    // 2. Inter-group repulsion: push distinct groups cleanly apart
    for (let i = 0; i < groups.length; i++) {
      const gA = groups[i];
      for (let j = i + 1; j < groups.length; j++) {
        const gB = groups[j];
        let dx = gB.cx - gA.cx;
        let dy = gB.cy - gA.cy;
        let dist = Math.hypot(dx, dy);
        if (dist < 1) {
          const ang = (i * 2.399) + (j * 0.71);
          dx = Math.cos(ang); dy = Math.sin(ang); dist = 1;
        }
        const activePad = (gA.key === activeGroupKey || gB.key === activeGroupKey) ? 18 : 0;
        const minSep = gA.rad + gB.rad + 52 + activePad;
        let push = (56000 / (dist * dist + 2500)) * alpha;
        if (dist < minSep) {
          push += ((minSep - dist) * 0.17) * alpha;
        }
        const ux = (dx / dist) * push;
        const uy = (dy / dist) * push;
        if (!gA.dragging) {
          for (const m of gA.members) {
            if (m.fx == null) { m.vx -= ux; m.vy -= uy; }
          }
        }
        if (!gB.dragging) {
          for (const m of gB.members) {
            if (m.fx == null) { m.vx += ux; m.vy += uy; }
          }
        }
      }
    }
  }

  function linkDistance(d) {
    const s = typeof d.source === "object" ? d.source : nodes.find(n => n.id === d.source);
    const t = typeof d.target === "object" ? d.target : nodes.find(n => n.id === d.target);
    if (!state.groupForce) return d.kind === "tag" ? 150 : 122;
    const same = s && t && s.groupKey === t.groupKey;
    if (same) return d.kind === "tag" ? 88 : 68;
    return d.kind === "tag" ? 215 : 135;
  }

  function linkStrength(d) {
    const s = typeof d.source === "object" ? d.source : nodes.find(n => n.id === d.source);
    const t = typeof d.target === "object" ? d.target : nodes.find(n => n.id === d.target);
    if (!state.groupForce) return d.kind === "tag" ? 0.25 : 0.65;
    const sId = s ? s.id : d.source;
    const tId = t ? t.id : d.target;
    const minDeg = Math.max(1, Math.min(degById.get(sId) || 1, degById.get(tId) || 1));
    const same = s && t && s.groupKey === t.groupKey;
    // Intra-group relations stay moderately cohesive; cross-group relations pull more softly than group cohesion
    const base = same
      ? (d.kind === "tag" ? 0.16 : 0.30)
      : (d.kind === "tag" ? 0.032 : 0.075);
    return base / Math.sqrt(minDeg);
  }

  const linkForce = d3.forceLink(links).id(d => d.id).distance(linkDistance).strength(linkStrength);
  const chargeForce = d3.forceManyBody()
    .strength(() => state.groupForce ? -135 : -320)
    .distanceMax(state.groupForce ? 240 : Infinity);
  const xForce = d3.forceX(0).strength(() => state.groupForce ? 0.032 : 0.085);
  const yForce = d3.forceY(0).strength(() => state.groupForce ? 0.032 : 0.085);

  const sim = d3.forceSimulation(nodes)
    .force("link", linkForce)
    .force("charge", chargeForce)
    .force("cluster", forceGroupCluster)
    .force("x", xForce)
    .force("y", yForce)
    .force("collide", d3.forceCollide().radius(d => d.radius + 20).iterations(2))
    .on("tick", () => {
      nodes.forEach(n => gCtx.posCache.set(n.id, { x: n.x, y: n.y }));
      linkSel.attr("d", linkArc);
      nodeSel.attr("transform", d => `translate(${d.x.toFixed(1)},${d.y.toFixed(1)})`);
      updateHulls();
    });
  if (nodes.length && nodes.every(n => n._fromCache)) {
    sim.alpha(0.52);
  }

  nodeSel.call(
    d3.drag()
      .on("start", (e, d) => {
        if (!e.active) sim.alphaTarget(0.28).restart();
        d.fx = d.x; d.fy = d.y;
      })
      .on("drag", (e, d) => {
        d.fx = e.x; d.fy = e.y;
        const g = state.groupForce ? gCtx.groupMeta?.get(d.groupKey) : null;
        if (g) {
          g.ax += (e.x - g.ax) * 0.08;
          g.ay += (e.y - g.ay) * 0.08;
        }
      })
      .on("end", (e, d) => {
        if (!e.active) sim.alphaTarget(0);
        d.fx = null; d.fy = null;
      })
  );

  gCtx.sim = sim;
  gCtx.linkSel = linkSel;
  gCtx.nodeSel = nodeSel;
  gCtx.updateHulls = updateHulls;
  gCtx.retargetGroups = () => {
    assignForceGroups(nodes, links, gCtx.width, gCtx.height, false);
    linkForce.distance(linkDistance).strength(linkStrength);
    chargeForce
      .strength(() => state.groupForce ? -135 : -320)
      .distanceMax(state.groupForce ? 240 : Infinity);
    xForce.strength(() => state.groupForce ? 0.032 : 0.085);
    yForce.strength(() => state.groupForce ? 0.032 : 0.085);
    updateForceVisuals();
    sim.alpha(0.92).restart();
  };
  updateForceVisuals();
}

function updateForceVisuals() {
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
    if (gCtx.hoveredId) return (s === gCtx.hoveredId || t === gCtx.hoveredId) ? 0.98 : 0.08;
    if (state.selectedId && state.nodesById[state.selectedId]) {
      return (s === state.selectedId || t === state.selectedId) ? 0.92 : 0.32;
    }
    return 0.62;
  });
  if (gCtx.updateHulls) gCtx.updateHulls();
  renderLegend();
}

/* ============================================================================
 * MODE 2: HIERARCHICAL EDGE BUNDLING (Observable @d3/hierarchical-edge-bundling)
 * ============================================================================ */

function buildEdgeBundling(svgEl, width, height, baseNodes, baseLinks) {
  const svg = d3.select(svgEl).attr("viewBox", [-width / 2, -height / 2, width, height]);
  svg.selectAll("*").remove();

  const rootG = svg.append("g");
  gCtx.svg = svg;
  gCtx.rootG = rootG;
  const zoom = d3.zoom().scaleExtent([0.35, 3.5]).on("zoom", e => rootG.attr("transform", e.transform));
  svg.call(zoom);
  gCtx.zoomBehavior = zoom;

  if (!baseNodes.length) return;

  const gField = state.bundleGroup === "project" ? "project" : "prefix";
  const grouped = d3.group(baseNodes, n => n[gField] || "global");
  const hierObj = {
    name: "root",
    children: Array.from(grouped.entries()).map(([gName, items]) => ({
      name: gName,
      groupKey: gName,
      children: items
        .slice()
        .sort((a, b) => a.id.localeCompare(b.id))
        .map(n => ({ name: n.id, note: n }))
    }))
  };

  const radius = Math.max(115, Math.min(width, height) / 2 - 145);
  const cluster = d3.cluster().size([2 * Math.PI, radius]);
  const root = cluster(
    d3.hierarchy(hierObj).sort((a, b) => d3.ascending(a.height, b.height) || d3.ascending(a.data.name, b.data.name))
  );

  const leafById = new Map();
  root.leaves().forEach(l => leafById.set(l.data.name, l));

  const pairSet = new Set(baseLinks.map(l => `${l.source}->${l.target}`));
  const allEdges = baseLinks.map(l => ({ ...l }));
  if (state.showTagEdges) {
    allEdges.push(...computeSharedTagLinks(baseNodes, new Set(pairSet)));
  }

  const bundlePaths = [];
  allEdges.forEach(e => {
    const sLeaf = leafById.get(e.source);
    const tLeaf = leafById.get(e.target);
    if (sLeaf && tLeaf) {
      const bi = pairSet.has(`${e.source}->${e.target}`) && pairSet.has(`${e.target}->${e.source}`);
      bundlePaths.push({
        source: e.source,
        target: e.target,
        kind: e.kind,
        bidirectional: bi,
        points: sLeaf.path(tLeaf)
      });
    }
  });

  // Outer Group Arc Segments
  const arcGen = d3.arc().innerRadius(radius + 6).outerRadius(radius + 13).cornerRadius(3);
  const groupNodes = root.children || [];
  const arcData = groupNodes.map(gn => {
    const xs = gn.leaves().map(l => l.x);
    const minA = Math.min(...xs) - 0.03;
    const maxA = Math.max(...xs) + 0.03;
    return {
      key: gn.data.name,
      startAngle: minA,
      endAngle: maxA,
      midAngle: (minA + maxA) / 2,
      count: xs.length,
      color: groupColor(gn.data.name, gField)
    };
  });

  const arcGroup = rootG.append("g")
    .selectAll("path")
    .data(arcData)
    .join("path")
    .attr("d", arcGen)
    .attr("fill", d => d.color)
    .attr("opacity", 0.82)
    .style("cursor", "pointer")
    .on("click", (_, d) => {
      if (gField === "project") {
        state.filterProject = (state.filterProject === d.key) ? "" : d.key;
      } else {
        state.filterPrefix = (state.filterPrefix === d.key) ? "" : d.key;
      }
      onFiltersChanged();
    });
  arcGroup.append("title").text(d => `${gField}: ${d.key} (${d.count} notes — click to filter)`);

  // Bundled B-Spline Radial Curves
  const radialLine = d3.lineRadial()
    .curve(d3.curveBundle.beta(0.85))
    .radius(d => d.y)
    .angle(d => d.x);

  const linkSel = rootG.append("g")
    .attr("fill", "none")
    .selectAll("path")
    .data(bundlePaths)
    .join("path")
    .attr("d", d => radialLine(d.points));

  // Perimeter Leaf Nodes + Right-Side-Up Radial Labels
  const leafSel = rootG.append("g")
    .selectAll("g")
    .data(root.leaves())
    .join("g")
    .attr("transform", d => `rotate(${(d.x * 180) / Math.PI - 90}) translate(${d.y + 18},0)`)
    .style("cursor", "pointer")
    .on("click", (_, d) => selectNote(d.data.name, false))
    .on("mouseenter", (event, d) => {
      gCtx.hoveredId = d.data.name;
      showNodeTooltip(event, d.data.note);
      refreshBundleHighlight();
    })
    .on("mousemove", (event) => moveTooltip(event))
    .on("mouseleave", () => {
      gCtx.hoveredId = null;
      hideTooltip();
      refreshBundleHighlight();
    });

  leafSel.append("circle")
    .attr("r", 4.2)
    .attr("cx", -4)
    .attr("fill", d => PREFIX_COLORS[d.data.note.prefix] || "#8b949e");

  const labelSel = leafSel.append("text")
    .attr("dy", "0.32em")
    .attr("x", d => d.x < Math.PI ? 4 : -12)
    .attr("text-anchor", d => d.x < Math.PI ? "start" : "end")
    .attr("transform", d => d.x >= Math.PI ? "rotate(180)" : null)
    .style("font-family", "var(--font-mono)")
    .style("font-size", "11px")
    .text(d => d.data.name);

  function refreshBundleHighlight() {
    const active = gCtx.hoveredId || (leafById.has(state.selectedId) ? state.selectedId : null);
    const connected = new Set(active ? [active] : []);
    bundlePaths.forEach(p => {
      if (p.source === active) connected.add(p.target);
      if (p.target === active) connected.add(p.source);
    });

    linkSel
      .attr("stroke", d => {
        if (!active) return d.kind === "tag" ? "#484f58" : "#6e7681";
        if (d.bidirectional && (d.source === active || d.target === active)) return "#e3b341";
        if (d.source === active) return "#58a6ff";
        if (d.target === active) return "#3fb950";
        return "#30363d";
      })
      .attr("stroke-width", d => {
        if (active && (d.source === active || d.target === active)) return 2.4;
        return d.kind === "tag" ? 1.0 : 1.3;
      })
      .attr("stroke-opacity", d => {
        if (!active) return 0.48;
        return (d.source === active || d.target === active) ? 0.96 : 0.07;
      })
      .each(function(d) {
        if (active && (d.source === active || d.target === active)) d3.select(this).raise();
      });

    labelSel
      .attr("fill", d => {
        if (d.data.name === state.selectedId) return "#ffffff";
        if (state.searchHits && !state.searchHits.has(d.data.name)) return "#484f58";
        if (active && connected.has(d.data.name)) return "#f0f6fc";
        return active ? "#6e7681" : "#c9d1d9";
      })
      .style("font-weight", d => (d.data.name === active || d.data.name === state.selectedId) ? "700" : "400");
  }

  refreshBundleHighlight();
}

/* ============================================================================
 * MODE 3: ZOOMABLE CIRCLE PACKING (Observable @d3/zoomable-circle-packing)
 * ============================================================================ */

function buildCirclePacking(svgEl, width, height, baseNodes, baseLinks) {
  const dim = Math.min(width, height);
  const svg = d3.select(svgEl)
    .attr("viewBox", [-width / 2, -height / 2, width, height])
    .style("cursor", "pointer");
  svg.selectAll("*").remove();

  if (!baseNodes.length) return;

  const valFn = n => state.packMetric === "lines"
    ? Math.max(8, n.lines || 12)
    : Math.max(1, 1 + (n.in_degree || 0) + (n.out_degree || 0)) * 12;

  let hierData;
  if (state.packHierarchy === "tag") {
    const tagGroups = new Map();
    baseNodes.forEach(n => {
      const raw = (n.tags && n.tags.length) ? n.tags : ["untagged"];
      const nonSelected = raw.filter(t => !state.selectedTags.has(normTag(t)));
      const tags = nonSelected.length ? nonSelected : raw;
      const seen = new Set();
      tags.forEach(t => {
        const nk = normTag(t) || "untagged";
        if (seen.has(nk)) return;
        seen.add(nk);
        const disp = nk === "untagged" ? "untagged" : displayTag(nk);
        if (!tagGroups.has(disp)) tagGroups.set(disp, []);
        tagGroups.get(disp).push({ name: n.id, note: n, value: valFn(n), tag: disp });
      });
    });
    hierData = {
      name: "vault",
      children: Array.from(tagGroups.entries())
        .sort((a, b) => b[1].length - a[1].length)
        .slice(0, 24)
        .map(([tag, kids]) => ({ name: `#${tag}`, groupKind: "tag", rawKey: tag, children: kids }))
    };
  } else {
    const outerKey = state.packHierarchy === "project-prefix" ? "project" : "prefix";
    const innerKey = outerKey === "project" ? "prefix" : "project";
    const outerMap = d3.group(baseNodes, n => n[outerKey] || "global");
    hierData = {
      name: "vault",
      children: Array.from(outerMap.entries()).map(([ok, arr]) => {
        const innerMap = d3.group(arr, n => n[innerKey] || "global");
        return {
          name: ok,
          groupKind: outerKey,
          rawKey: ok,
          children: Array.from(innerMap.entries()).map(([ik, leaves]) => ({
            name: ik,
            groupKind: innerKey,
            rawKey: ik,
            children: leaves.map(n => ({ name: n.id, note: n, value: valFn(n) }))
          }))
        };
      })
    };
  }

  const root = d3.pack()
    .size([dim - 24, dim - 24])
    .padding(d => d.depth === 0 ? 14 : (d.depth === 1 ? 10 : 5))(
      d3.hierarchy(hierData)
        .sum(d => d.value || 0)
        .sort((a, b) => (b.value || 0) - (a.value || 0))
    );

  let focus = root;
  let view;

  const container = svg.append("g");
  const circleSel = container.append("g")
    .selectAll("circle")
    .data(root.descendants().slice(1))
    .join("circle")
    .attr("fill", d => {
      if (!d.children) return PREFIX_COLORS[d.data.note.prefix] || "#58a6ff";
      const col = d.data.groupKind === "tag" ? "#58a6ff" : groupColor(d.data.rawKey, d.data.groupKind);
      return col;
    })
    .attr("fill-opacity", d => {
      if (!d.children) {
        return (state.searchHits && !state.searchHits.has(d.data.name)) ? 0.22 : 0.85;
      }
      return d.depth === 1 ? 0.11 : 0.14;
    })
    .attr("stroke", d => {
      if (!d.children) return d.data.name === state.selectedId ? "#ffffff" : "#0d1117";
      return d.data.groupKind === "tag" ? "#388bfd" : groupColor(d.data.rawKey, d.data.groupKind);
    })
    .attr("stroke-opacity", d => d.children ? 0.45 : 1)
    .attr("stroke-width", d => (!d.children && d.data.name === state.selectedId) ? 2.6 : 1.3)
    .on("mouseenter", function(event, d) {
      if (!d.children) {
        showNodeTooltip(event, d.data.note);
        drawPackRelationArcs(d.data.name);
      } else {
        d3.select(this).attr("stroke-opacity", 0.95);
        showPackGroupTooltip(event, d);
      }
    })
    .on("mousemove", event => moveTooltip(event))
    .on("mouseleave", function(_, d) {
      hideTooltip();
      if (d.children) d3.select(this).attr("stroke-opacity", 0.45);
      drawPackRelationArcs(state.nodesById[state.selectedId] ? state.selectedId : null);
    })
    .on("click", (event, d) => {
      event.stopPropagation();
      if (!d.children) {
        selectNote(d.data.name, false);
        circleSel
          .attr("stroke", c => (!c.children && c.data.name === d.data.name) ? "#ffffff" : (c.children ? (c.data.groupKind === "tag" ? "#388bfd" : groupColor(c.data.rawKey, c.data.groupKind)) : "#0d1117"))
          .attr("stroke-width", c => (!c.children && c.data.name === d.data.name) ? 2.6 : 1.3);
        drawPackRelationArcs(d.data.name);
      } else if (focus !== d) {
        zoomPack(event, d);
      }
    });

  const arcOverlay = container.append("g").attr("pointer-events", "none");

  const labelSel = container.append("g")
    .attr("pointer-events", "none")
    .attr("text-anchor", "middle")
    .selectAll("text")
    .data(root.descendants().slice(1))
    .join("text")
    .style("font-family", "var(--font-mono)")
    .style("font-size", d => d.children ? "11.5px" : "10.2px")
    .style("font-weight", d => d.children ? "700" : "500")
    .style("fill", d => d.children ? "#e6edf3" : "#ffffff")
    .style("text-shadow", "0 1px 3px #000, 0 0 6px #000")
    .text(d => d.data.name);

  svg.on("click", (event) => zoomPack(event, root));

  function applyPackLabelVisibility(k) {
    labelSel.style("display", d => {
      if (!state.showLabels) return "none";
      if (d.parent === focus) return "inline";
      if (!d.children && d.r * k >= 22) return "inline";
      return "none";
    });
  }

  function zoomTo(v) {
    const k = (dim - 30) / v[2];
    view = v;
    circleSel
      .attr("transform", d => `translate(${(d.x - v[0]) * k},${(d.y - v[1]) * k})`)
      .attr("r", d => d.r * k);

    labelSel
      .attr("transform", d => {
        const yOff = d.children ? -(d.r * k) + 13 : 3;
        return `translate(${(d.x - v[0]) * k},${(d.y - v[1]) * k + yOff})`;
      });
    applyPackLabelVisibility(k);

    drawPackRelationArcs(state.nodesById[state.selectedId] ? state.selectedId : null);
  }

  function drawPackRelationArcs(activeId) {
    arcOverlay.selectAll("*").remove();
    if (!activeId || !view) return;
    const k = (dim - 30) / view[2];
    const leavesByNote = d3.group(root.leaves(), l => l.data.name);
    const srcLeaves = leavesByNote.get(activeId) || [];
    if (!srcLeaves.length) return;
    const s0 = srcLeaves[0];

    baseLinks.forEach(e => {
      if (e.source !== activeId && e.target !== activeId) return;
      const otherId = e.source === activeId ? e.target : e.source;
      const targets = leavesByNote.get(otherId) || [];
      if (!targets.length) return;
      const t0 = targets[0];
      const sx = (s0.x - view[0]) * k, sy = (s0.y - view[1]) * k;
      const tx = (t0.x - view[0]) * k, ty = (t0.y - view[1]) * k;
      const dr = Math.hypot(tx - sx, ty - sy) * 1.15;
      arcOverlay.append("path")
        .attr("d", `M${sx},${sy}A${dr},${dr} 0 0,1 ${tx},${ty}`)
        .attr("fill", "none")
        .attr("stroke", e.source === activeId ? "#79c0ff" : "#3fb950")
        .attr("stroke-width", 2)
        .attr("stroke-dasharray", e.source === activeId ? null : "4,3")
        .attr("opacity", 0.88);
    });
  }

  function zoomPack(event, d) {
    focus = d;
    svg.transition()
      .duration(event && event.altKey ? 1800 : 520)
      .tween("zoom", () => {
        const interp = d3.interpolateZoom(view, [focus.x, focus.y, focus.r * 2]);
        return t => zoomTo(interp(t));
      });
  }

  gCtx.packZoomReset = () => zoomPack(null, root);
  gCtx.updatePackLabels = () => {
    if (view) applyPackLabelVisibility((dim - 30) / view[2]);
  };
  gCtx.updatePackSelection = (selId) => {
    circleSel
      .attr("stroke", c => (!c.children && c.data.name === selId) ? "#ffffff" : (c.children ? (c.data.groupKind === "tag" ? "#388bfd" : groupColor(c.data.rawKey, c.data.groupKind)) : "#0d1117"))
      .attr("stroke-width", c => (!c.children && c.data.name === selId) ? 2.6 : 1.3);
    drawPackRelationArcs(state.nodesById[selId] ? selId : null);
  };
  zoomTo([root.x, root.y, root.r * 2]);
}

/* ============================================================================
 * MODE 4: ALLUVIAL / SANKEY TAG & GROUP FLOW (Projects ⇄ Notes ⇄ #Tags)
 * ============================================================================ */

function buildAlluvialTagFlow(svgEl, width, height, baseNodes) {
  const svg = d3.select(svgEl).attr("viewBox", [0, 0, width, height]);
  svg.selectAll("*").remove();

  const rootG = svg.append("g");
  gCtx.svg = svg;
  gCtx.rootG = rootG;
  const zoom = d3.zoom().scaleExtent([0.4, 3.0]).on("zoom", e => rootG.attr("transform", e.transform));
  svg.call(zoom);
  gCtx.zoomBehavior = zoom;

  if (!baseNodes.length) return;

  const padTop = 94, padBottom = 52;
  const availH = Math.max(240, height - padTop - padBottom);
  const colX = [Math.max(128, width * 0.21), width * 0.5, Math.min(width - 128, width * 0.79)];

  // 1. Projects column
  const projCounts = d3.rollup(baseNodes, v => v.length, n => n.project || "global");
  const projects = Array.from(projCounts.entries())
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([name, count]) => ({ id: name, count }));

  // 2. Notes column (ordered by project then category)
  const notes = baseNodes.slice().sort((a, b) =>
    (a.project || "").localeCompare(b.project || "") ||
    (a.prefix || "").localeCompare(b.prefix || "") ||
    a.id.localeCompare(b.id)
  );

  // 3. Top Tags column (pin any selected filter tags at top so they never slice out)
  const tagMap = new Map();
  notes.forEach(n => {
    const seen = new Set();
    (n.tags || []).forEach(t => {
      const nk = normTag(t);
      if (!nk || seen.has(nk)) return;
      seen.add(nk);
      const disp = displayTag(nk);
      tagMap.set(disp, (tagMap.get(disp) || 0) + 1);
    });
  });
  for (const k of state.selectedTags) {
    const disp = displayTag(k);
    if (!tagMap.has(disp)) tagMap.set(disp, 0);
  }
  const tags = Array.from(tagMap.entries())
    .sort((a, b) => {
      const sa = isTagSelected(a[0]) ? 1 : 0;
      const sb = isTagSelected(b[0]) ? 1 : 0;
      if (sa !== sb) return sb - sa;
      return b[1] - a[1] || a[0].localeCompare(b[0]);
    })
    .slice(0, Math.max(state.alluvialMaxTags, state.selectedTags.size))
    .map(([name, count]) => ({ id: name, count }));
  const tagSet = new Set(tags.map(t => normTag(t.id)));

  function layoutColumn(items, weightFn, minBarH = 14, gap = 6) {
    const n = items.length;
    if (!n) return [];
    const totalGap = gap * Math.max(0, n - 1);
    const usable = Math.max(n * minBarH, availH - totalGap);
    const sumW = d3.sum(items, weightFn) || 1;
    let y = padTop;
    return items.map(it => {
      const h = Math.max(minBarH, (weightFn(it) / sumW) * usable * 0.78);
      const rec = { ...it, y, h, cy: y + h / 2 };
      y += h + gap;
      return rec;
    });
  }

  const projLayout = layoutColumn(projects, d => d.count, 22, 10);
  const noteLayout = layoutColumn(notes, () => 1, Math.max(13, Math.min(24, availH / Math.max(1, notes.length) - 5)), 5);
  const tagLayout  = layoutColumn(tags, d => d.count, 16, 6);

  // Center each column vertically
  [projLayout, noteLayout, tagLayout].forEach(col => {
    if (!col.length) return;
    const span = (col[col.length - 1].y + col[col.length - 1].h) - col[0].y;
    const shift = (availH - span) / 2;
    col.forEach(item => { item.y += shift; item.cy += shift; });
  });

  const projById = new Map(projLayout.map(p => [p.id, p]));
  const noteById = new Map(noteLayout.map(n => [n.id, n]));
  const tagById  = new Map(tagLayout.map(t => [t.id, t]));

  const ribbons = [];
  notes.forEach(n => {
    const pNode = projById.get(n.project || "global");
    const nNode = noteById.get(n.id);
    if (pNode && nNode) {
      ribbons.push({
        kind: "proj-note",
        proj: pNode.id,
        note: nNode.id,
        tag: null,
        x0: colX[0] + 10, y0: pNode.cy,
        x1: colX[1] - 68, y1: nNode.cy,
        color: nodeColor(n)
      });
    }
    (n.tags || []).forEach(t => {
      const nk = normTag(t);
      if (!tagSet.has(nk)) return;
      const disp = displayTag(nk);
      const tNode = tagById.get(disp);
      if (nNode && tNode) {
        ribbons.push({
          kind: "note-tag",
          proj: n.project || "global",
          note: nNode.id,
          tag: disp,
          x0: colX[1] + 68, y0: nNode.cy,
          x1: colX[2] - 10, y1: tNode.cy,
          color: nodeColor(n)
        });
      }
    });
  });

  function ribbonPath(r) {
    const mx = (r.x0 + r.x1) / 2;
    return `M${r.x0},${r.y0} C${mx},${r.y0} ${mx},${r.y1} ${r.x1},${r.y1}`;
  }

  // Column titles
  const headers = [
    { x: colX[0], text: "PROJECTS" },
    { x: colX[1], text: "NOTES" },
    { x: colX[2], text: "#TAGS" }
  ];
  rootG.append("g")
    .selectAll("text")
    .data(headers)
    .join("text")
    .attr("x", d => d.x)
    .attr("y", 80)
    .attr("text-anchor", "middle")
    .attr("fill", "#6e7681")
    .style("font-size", "10.5px")
    .style("font-weight", "700")
    .style("letter-spacing", "0.8px")
    .text(d => d.text);

  const ribbonSel = rootG.append("g")
    .attr("fill", "none")
    .selectAll("path")
    .data(ribbons)
    .join("path")
    .attr("d", ribbonPath)
    .attr("stroke", d => d.color)
    .attr("stroke-width", 2)
    .attr("stroke-opacity", 0.34);

  let hoverFilter = null; // { type: 'proj'|'note'|'tag', id }

  function updateFlowHighlight() {
    const activeNote = (!hoverFilter && state.nodesById[state.selectedId]) ? state.selectedId : null;
    ribbonSel
      .attr("stroke-opacity", r => {
        if (hoverFilter) {
          if (hoverFilter.type === "proj") return r.proj === hoverFilter.id ? 0.88 : 0.05;
          if (hoverFilter.type === "note") return r.note === hoverFilter.id ? 0.94 : 0.05;
          if (hoverFilter.type === "tag")  return r.tag === hoverFilter.id ? 0.92 : 0.05;
        }
        if (activeNote) return r.note === activeNote ? 0.88 : 0.22;
        return 0.34;
      })
      .attr("stroke-width", r => {
        if (hoverFilter) {
          const hit = (hoverFilter.type === "proj" && r.proj === hoverFilter.id) ||
                      (hoverFilter.type === "note" && r.note === hoverFilter.id) ||
                      (hoverFilter.type === "tag" && r.tag === hoverFilter.id);
          return hit ? 2.8 : 1.5;
        }
        return (activeNote && r.note === activeNote) ? 2.6 : 1.8;
      });
  }

  // Render Left Projects
  const projG = rootG.append("g")
    .selectAll("g")
    .data(projLayout)
    .join("g")
    .attr("transform", d => `translate(${colX[0]},${d.y})`)
    .style("cursor", "pointer")
    .on("mouseenter", (_, d) => { hoverFilter = { type: "proj", id: d.id }; updateFlowHighlight(); })
    .on("mouseleave", () => { hoverFilter = null; updateFlowHighlight(); })
    .on("click", (_, d) => {
      state.filterProject = (state.filterProject === d.id) ? "" : d.id;
      onFiltersChanged();
    });

  projG.append("rect")
    .attr("x", -8).attr("width", 16).attr("height", d => d.h).attr("rx", 4)
    .attr("fill", d => projectColor(d.id));
  projG.append("text")
    .attr("x", -14).attr("y", d => d.h / 2).attr("dy", "0.35em")
    .attr("text-anchor", "end")
    .attr("fill", "#e6edf3").style("font-family", "var(--font-mono)").style("font-size", "11.5px")
    .text(d => `${d.id} (${d.count})`);

  // Render Center Note Pills
  const noteG = rootG.append("g")
    .selectAll("g")
    .data(noteLayout)
    .join("g")
    .attr("transform", d => `translate(${colX[1]},${d.y})`)
    .style("cursor", "pointer")
    .on("mouseenter", (event, d) => {
      hoverFilter = { type: "note", id: d.id };
      showNodeTooltip(event, d);
      updateFlowHighlight();
    })
    .on("mousemove", event => moveTooltip(event))
    .on("mouseleave", () => { hoverFilter = null; hideTooltip(); updateFlowHighlight(); })
    .on("click", (_, d) => { selectNote(d.id, false); renderVisualization(); });

  noteG.append("rect")
    .attr("x", -66).attr("width", 132).attr("height", d => d.h).attr("rx", 5)
    .attr("fill", d => d.id === state.selectedId ? "#1f2d42" : "#1c1f26")
    .attr("stroke", d => d.id === state.selectedId ? "#ffffff" : nodeColor(d))
    .attr("stroke-width", d => d.id === state.selectedId ? 2 : 1.2);
  noteG.append("text")
    .attr("x", 0).attr("y", d => d.h / 2).attr("dy", "0.35em")
    .attr("text-anchor", "middle")
    .attr("fill", "#e6edf3")
    .style("font-family", "var(--font-mono)").style("font-size", "10.3px")
    .text(d => d.id.length > 20 ? d.id.slice(0, 19) + "…" : d.id);

  // Render Right #Tags
  const tagG = rootG.append("g")
    .selectAll("g")
    .data(tagLayout)
    .join("g")
    .attr("transform", d => `translate(${colX[2]},${d.y})`)
    .style("cursor", "pointer")
    .on("mouseenter", (_, d) => { hoverFilter = { type: "tag", id: d.id }; updateFlowHighlight(); })
    .on("mouseleave", () => { hoverFilter = null; updateFlowHighlight(); })
    .on("click", (event, d) => toggleTagFilter(d.id, event.altKey));

  tagG.append("rect")
    .attr("x", -8).attr("width", 16).attr("height", d => d.h).attr("rx", 4)
    .attr("fill", d => isTagSelected(d.id) ? "#e3b341" : "#388bfd")
    .attr("stroke", d => isTagSelected(d.id) ? "#ffffff" : "none")
    .attr("stroke-width", d => isTagSelected(d.id) ? 1.5 : 0);
  tagG.append("text")
    .attr("x", 14).attr("y", d => d.h / 2).attr("dy", "0.35em")
    .attr("text-anchor", "start")
    .attr("fill", d => isTagSelected(d.id) ? "#ffffff" : "#c9d1d9")
    .style("font-family", "var(--font-mono)")
    .style("font-size", "11px")
    .style("font-weight", d => isTagSelected(d.id) ? "700" : "400")
    .text(d => `${isTagSelected(d.id) ? "✓ " : ""}#${d.id} (${d.count})`);

  updateFlowHighlight();
}

/* ============================================================================
 * MODE 5: ADJACENCY & SHARED-TAG MATRIX (Observable @d3/miserables)
 * ============================================================================ */

function buildAdjacencyMatrix(svgEl, width, height, baseNodes, baseLinks) {
  const svg = d3.select(svgEl).attr("viewBox", [0, 0, width, height]);
  svg.selectAll("*").remove();

  const rootG = svg.append("g");
  gCtx.svg = svg;
  gCtx.rootG = rootG;
  const zoom = d3.zoom().scaleExtent([0.35, 3.5]).on("zoom", e => rootG.attr("transform", e.transform));
  svg.call(zoom);
  gCtx.zoomBehavior = zoom;

  const n = baseNodes.length;
  if (!n) return;

  const ordered = baseNodes.slice().sort((a, b) => {
    if (state.matrixOrder === "project") {
      return (a.project || "").localeCompare(b.project || "") || a.id.localeCompare(b.id);
    }
    if (state.matrixOrder === "degree") {
      return ((b.in_degree + b.out_degree) - (a.in_degree + a.out_degree)) || a.id.localeCompare(b.id);
    }
    return (a.prefix || "").localeCompare(b.prefix || "") || a.id.localeCompare(b.id);
  });

  const labelPad = 155;
  const topPad = 148;
  const gridSize = Math.max(180, Math.min(width - labelPad - 30, height - topPad - 40));
  const cell = Math.max(14, Math.min(32, Math.floor(gridSize / n)));
  const totalGrid = cell * n;
  const originX = Math.max(labelPad, (width - totalGrid + labelPad) / 2);
  const originY = Math.max(topPad, (height - totalGrid + topPad) / 2);

  const linkLookup = new Map();
  baseLinks.forEach(l => linkLookup.set(`${l.source}->${l.target}`, l.kind));

  const cells = [];
  for (let r = 0; r < n; r++) {
    const nr = ordered[r];
    const rTags = new Set((nr.tags || []).map(normTag).filter(k => k && !state.selectedTags.has(k)));
    for (let c = 0; c < n; c++) {
      const nc = ordered[c];
      const direct = linkLookup.get(`${nr.id}->${nc.id}`) || null;
      const shared = (r === c)
        ? []
        : Array.from(new Set((nc.tags || []).map(normTag).filter(k => rTags.has(k)))).map(displayTag);
      cells.push({ r, c, nr, nc, direct, shared });
    }
  }

  const gGrid = rootG.append("g").attr("transform", `translate(${originX},${originY})`);

  const rowHi = gGrid.append("rect")
    .attr("x", -140).attr("width", totalGrid + 140).attr("height", cell)
    .attr("fill", "#58a6ff").attr("opacity", 0).attr("pointer-events", "none");
  const colHi = gGrid.append("rect")
    .attr("y", -135).attr("width", cell).attr("height", totalGrid + 135)
    .attr("fill", "#58a6ff").attr("opacity", 0).attr("pointer-events", "none");

  gGrid.append("g")
    .selectAll("rect")
    .data(cells)
    .join("rect")
    .attr("x", d => d.c * cell + 1)
    .attr("y", d => d.r * cell + 1)
    .attr("width", cell - 2)
    .attr("height", cell - 2)
    .attr("rx", 2.5)
    .attr("fill", d => {
      if (d.r === d.c) return PREFIX_COLORS[d.nr.prefix] || "#58a6ff";
      if (d.direct) {
        return d.direct === "both" ? "#79c0ff" : (d.direct === "frontmatter" ? "#a371f7" : "#58a6ff");
      }
      if (state.matrixShowTags && d.shared.length) return "#e3b341";
      return "#181a1f";
    })
    .attr("fill-opacity", d => {
      if (d.r === d.c) return 0.35;
      if (d.direct) return 0.92;
      if (state.matrixShowTags && d.shared.length) return Math.min(0.55, 0.16 + d.shared.length * 0.13);
      return 0.9;
    })
    .attr("stroke", d => (d.nr.id === state.selectedId || d.nc.id === state.selectedId) ? "#30363d" : "#22252d")
    .style("cursor", "pointer")
    .on("mouseenter", (event, d) => {
      rowHi.attr("y", d.r * cell).attr("opacity", 0.12);
      colHi.attr("x", d.c * cell).attr("opacity", 0.12);
      const tip = document.getElementById("graphTooltip");
      const rel = d.r === d.c
        ? `Self (${d.nr.project} · ${d.nr.lines}L)`
        : (d.direct ? `Direct link: <b>${escHtml(d.direct)}</b>` : "No direct link");
      const tagTxt = d.shared.length ? `Shared tags: <b>#${d.shared.map(escHtml).join(", #")}</b>` : "";
      tip.innerHTML = `
        <div style="font-family:var(--font-mono);color:#79c0ff;font-weight:700;margin-bottom:3px;">
          ${escHtml(d.nr.id)} → ${escHtml(d.nc.id)}
        </div>
        <div>${rel}</div>
        ${tagTxt ? `<div style="margin-top:3px;color:var(--c-dom);">${tagTxt}</div>` : ""}
      `;
      tip.style.display = "block";
      moveTooltip(event);
    })
    .on("mousemove", event => moveTooltip(event))
    .on("mouseleave", () => {
      rowHi.attr("opacity", 0);
      colHi.attr("opacity", 0);
      hideTooltip();
    })
    .on("click", (_, d) => selectNote(d.nr.id, false));

  // Row labels
  gGrid.append("g")
    .selectAll("text")
    .data(ordered)
    .join("text")
    .attr("x", -7)
    .attr("y", (_, i) => i * cell + cell / 2)
    .attr("dy", "0.35em")
    .attr("text-anchor", "end")
    .attr("fill", d => d.id === state.selectedId ? "#ffffff" : (PREFIX_COLORS[d.prefix] || "#c9d1d9"))
    .style("font-family", "var(--font-mono)")
    .style("font-size", "10.5px")
    .style("font-weight", d => d.id === state.selectedId ? "700" : "400")
    .style("cursor", "pointer")
    .text(d => d.id.length > 22 ? d.id.slice(0, 21) + "…" : d.id)
    .on("click", (_, d) => selectNote(d.id, false));

  // Column rotated labels
  gGrid.append("g")
    .selectAll("text")
    .data(ordered)
    .join("text")
    .attr("transform", (_, i) => `translate(${i * cell + cell / 2}, -7) rotate(-48)`)
    .attr("text-anchor", "start")
    .attr("fill", d => d.id === state.selectedId ? "#ffffff" : (PREFIX_COLORS[d.prefix] || "#c9d1d9"))
    .style("font-family", "var(--font-mono)")
    .style("font-size", "10.5px")
    .style("cursor", "pointer")
    .text(d => d.id.length > 22 ? d.id.slice(0, 21) + "…" : d.id)
    .on("click", (_, d) => selectNote(d.id, false));
}

/* Offline Zero-Dependency Fallback */
function renderOfflineFallbackGraph(svgEl, width, height, baseNodes, baseLinks) {
  const ns = "http://www.w3.org/2000/svg";
  svgEl.setAttribute("viewBox", `${-width / 2} ${-height / 2} ${width} ${height}`);
  svgEl.innerHTML = "";
  const nodes = baseNodes.map((n, i) => ({
    ...n, radius: 9,
    x: Math.cos((i / Math.max(1, baseNodes.length)) * 6.28) * 120,
    y: Math.sin((i / Math.max(1, baseNodes.length)) * 6.28) * 120,
    vx: 0, vy: 0
  }));
  const byId = new Map(nodes.map(n => [n.id, n]));
  const links = baseLinks.map(l => ({ ...l, source: byId.get(l.source), target: byId.get(l.target) }));
  const rootG = document.createElementNS(ns, "g");
  svgEl.appendChild(rootG);
  const pathEls = links.map(l => {
    const p = document.createElementNS(ns, "path");
    p.setAttribute("class", "link-path"); p.setAttribute("stroke", "#8b949e"); p.setAttribute("stroke-width", "1.5");
    rootG.appendChild(p); return { el: p, data: l };
  });
  const nodeEls = nodes.map(n => {
    const g = document.createElementNS(ns, "g"); g.style.cursor = "pointer";
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("r", "9"); c.setAttribute("fill", nodeColor(n));
    const t = document.createElementNS(ns, "text");
    t.setAttribute("class", "node-label"); t.setAttribute("x", "13"); t.setAttribute("y", "3.5");
    t.textContent = n.id;
    g.appendChild(c); g.appendChild(t);
    g.addEventListener("click", () => selectNote(n.id, false));
    rootG.appendChild(g); return { el: g, data: n };
  });
  let steps = 0;
  gCtx.fallbackTimer = setInterval(() => {
    if (++steps > 160) { clearInterval(gCtx.fallbackTimer); return; }
    nodes.forEach((a, i) => {
      a.vx += -a.x * 0.015; a.vy += -a.y * 0.015;
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = b.x - a.x, dy = b.y - a.y, d2 = Math.max(64, dx * dx + dy * dy), f = 220 / d2;
        a.vx -= dx * f; a.vy -= dy * f; b.vx += dx * f; b.vy += dy * f;
      }
    });
    links.forEach(l => {
      if (!l.source || !l.target) return;
      const dx = l.target.x - l.source.x, dy = l.target.y - l.source.y, dist = Math.hypot(dx, dy) || 1;
      const k = (dist - 115) * 0.012;
      l.source.vx += (dx / dist) * k; l.source.vy += (dy / dist) * k;
      l.target.vx -= (dx / dist) * k; l.target.vy -= (dy / dist) * k;
    });
    nodes.forEach(n => { n.vx *= 0.78; n.vy *= 0.78; n.x += n.vx; n.y += n.vy; });
    pathEls.forEach(p => p.el.setAttribute("d", linkArc(p.data)));
    nodeEls.forEach(n => n.el.setAttribute("transform", `translate(${n.data.x.toFixed(1)},${n.data.y.toFixed(1)})`));
  }, 18);
}

/* -------------------- SHARED GRAPH HELPERS & TOOLTIPS -------------------- */

function focusNodeInGraph(noteId) {
  if (state.vizMode !== "force" || !window.d3 || !gCtx.svg || !gCtx.zoomBehavior) return;
  const target = gCtx.nodes.find(n => n.id === noteId);
  if (!target || typeof target.x !== "number") return;
  gCtx.svg.transition().duration(340).call(
    gCtx.zoomBehavior.transform,
    d3.zoomIdentity.scale(1.15).translate(-target.x, -target.y)
  );
}

function fitGraph() {
  if (!window.d3 || !gCtx.svg || !gCtx.zoomBehavior || !gCtx.nodes.length) return;
  const xs = gCtx.nodes.map(n => n.x || 0), ys = gCtx.nodes.map(n => n.y || 0);
  const minX = Math.min(...xs) - 70, maxX = Math.max(...xs) + 125;
  const minY = Math.min(...ys) - 65, maxY = Math.max(...ys) + 65;
  const bw = Math.max(120, maxX - minX), bh = Math.max(120, maxY - minY);
  const usableH = Math.max(200, gCtx.height - 150);
  const scale = Math.min(1.5, 0.90 / Math.max(bw / gCtx.width, bh / usableH));
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  gCtx.svg.transition().duration(360).call(
    gCtx.zoomBehavior.transform,
    d3.zoomIdentity.translate(0, 34).scale(scale).translate(-cx, -cy)
  );
}

function reheatGraph() { if (gCtx.sim) gCtx.sim.alpha(0.85).restart(); }

function setColorMode(mode, syncSidebar = true) {
  state.colorMode = mode;
  if (syncSidebar && state.vizMode === "force") {
    const sbMode = mode === "project" ? "project" : (mode === "tag" ? "tag" : "category");
    if (state.groupBy !== sbMode) {
      state.groupBy = sbMode;
      document.querySelectorAll(".gtab").forEach(b =>
        b.classList.toggle("active", b.dataset.group === sbMode)
      );
      renderTree();
    }
  }
  renderSubControls();
  if (state.vizMode === "force" && gCtx.retargetGroups) {
    gCtx.retargetGroups();
  } else {
    renderVisualization();
  }
}

function toggleGroupForce() {
  state.groupForce = !state.groupForce;
  renderSubControls();
  if (state.vizMode === "force" && gCtx.retargetGroups) {
    gCtx.retargetGroups();
  } else {
    renderVisualization();
  }
}

function toggleHulls() {
  state.showHulls = !state.showHulls;
  renderSubControls();
  updateForceVisuals();
}

function toggleTagEdges() {
  state.showTagEdges = !state.showTagEdges;
  renderSubControls();
  renderVisualization();
}

function toggleLabels() {
  state.showLabels = !state.showLabels;
  renderSubControls();
  if (state.vizMode === "force") {
    updateForceVisuals();
  } else if (state.vizMode === "pack") {
    if (gCtx.updatePackLabels) gCtx.updatePackLabels();
  } else {
    renderVisualization();
  }
}

function showPackGroupTooltip(event, d) {
  if (!d) return;
  const tip = document.getElementById("graphTooltip");
  const leafCount = d.leaves ? d.leaves().length : 0;
  const kindLabel = d.data.groupKind === "tag" ? "Tag cluster" : (d.data.groupKind === "project" ? "Project" : "Category");
  const col = d.data.groupKind === "tag" ? "#58a6ff" : groupColor(d.data.rawKey, d.data.groupKind);
  tip.innerHTML = `
    <div style="font-family:var(--font-mono);font-weight:700;color:${col};margin-bottom:3px;">
      ${escHtml(d.data.name)}
    </div>
    <div style="font-size:11px;color:var(--text-muted);">
      ${escHtml(kindLabel)} · <b>${leafCount}</b> ${leafCount === 1 ? "note" : "notes"} (click to zoom)
    </div>
  `;
  tip.style.display = "block";
  moveTooltip(event);
}

function showNodeTooltip(event, d) {
  if (!d) return;
  const tip = document.getElementById("graphTooltip");
  tip.innerHTML = `
    <div style="font-family:var(--font-mono);font-weight:700;color:${nodeColor(d)};margin-bottom:3px;">
      ${escHtml(d.id)}
    </div>
    <div style="color:var(--text);margin-bottom:5px;">${escHtml(d.summary)}</div>
    <div style="font-size:10.5px;color:var(--text-muted);display:flex;gap:8px;flex-wrap:wrap;">
      <span>project: <b>${escHtml(d.project)}</b></span>
      <span>lines: <b>${d.lines}/80</b></span>
      <span>in: <b>${d.in_degree ?? 0}</b> · out: <b>${d.out_degree ?? 0}</b></span>
    </div>
    ${(d.tags && d.tags.length) ? `<div style="margin-top:4px;font-size:10px;color:#79c0ff;">#${d.tags.map(escHtml).join(" #")}</div>` : ""}
  `;
  tip.style.display = "block";
  moveTooltip(event);
}

function moveTooltip(event) {
  const tip = document.getElementById("graphTooltip");
  const pane = document.getElementById("graphPane").getBoundingClientRect();
  tip.style.left = Math.min(pane.width - 290, event.clientX - pane.left + 14) + "px";
  tip.style.top = Math.min(pane.height - 110, event.clientY - pane.top + 14) + "px";
}

function hideTooltip() {
  document.getElementById("graphTooltip").style.display = "none";
}

/* -------------------- CONTENT READER & MARKDOWN RENDERER -------------------- */

async function selectNote(noteId, panGraph = false) {
  state.selectedId = noteId;
  renderTree();
  if (state.vizMode === "force") {
    updateForceVisuals();
    if (panGraph && state.nodesById[noteId]) focusNodeInGraph(noteId);
  } else if (state.vizMode === "pack") {
    if (gCtx.updatePackSelection) gCtx.updatePackSelection(noteId);
  } else {
    renderVisualization();
  }

  const res = await fetch("/api/note?id=" + encodeURIComponent(noteId));
  const data = await res.json();
  if (!data.ok) {
    document.getElementById("readerContent").innerHTML =
      `<p style="color:var(--c-bug);">${escHtml(data.error || "Note not found")}</p>`;
    return;
  }
  state.currentNote = data;
  renderCurrentNote();
  renderFilterStrips();
}

function renderInlineMd(text) {
  const parts = String(text).split(/(`[^`]+`)/g);
  return parts.map(part => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return `<code>${escHtml(part.slice(1, -1))}</code>`;
    }
    let s = escHtml(part);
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
  let out = "", i = 0, inList = null;
  const closeList = () => { if (inList) { out += `</${inList}>`; inList = null; } };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (trimmed.startsWith("<!--") && trimmed.endsWith("-->")) { i++; continue; }
    if (trimmed.startsWith("```")) {
      closeList(); i++;
      const buf = [];
      while (i < lines.length && !lines[i].trim().startsWith("```")) { buf.push(lines[i]); i++; }
      i++;
      out += `<pre><code>${escHtml(buf.join("\n"))}</code></pre>`;
      continue;
    }
    if (!trimmed) { closeList(); i++; continue; }
    const hm = line.match(/^(#{1,4})\s+(.+)$/);
    if (hm) { closeList(); out += `<h${hm[1].length}>${renderInlineMd(hm[2])}</h${hm[1].length}>`; i++; continue; }
    if (trimmed.startsWith(">")) {
      closeList(); out += `<blockquote>${renderInlineMd(trimmed.replace(/^>\s?/, ""))}</blockquote>`; i++; continue;
    }
    if (trimmed.startsWith("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      closeList();
      const parseRow = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const headers = parseRow(line); i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(parseRow(lines[i])); i++; }
      out += `<table><thead><tr>${headers.map(h => `<th>${renderInlineMd(h)}</th>`).join("")}</tr></thead><tbody>` +
        rows.map(r => `<tr>${r.map(c => `<td>${renderInlineMd(c)}</td>`).join("")}</tr>`).join("") +
        `</tbody></table>`;
      continue;
    }
    const ulm = line.match(/^\s*[-*]\s+(.+)$/);
    if (ulm) { if (inList !== "ul") { closeList(); out += "<ul>"; inList = "ul"; } out += `<li>${renderInlineMd(ulm[1])}</li>`; i++; continue; }
    const olm = line.match(/^\s*\d+\.\s+(.+)$/);
    if (olm) { if (inList !== "ol") { closeList(); out += "<ol>"; inList = "ol"; } out += `<li>${renderInlineMd(olm[1])}</li>`; i++; continue; }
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
  fill.style.background = n.lines >= n.max_lines ? "var(--c-bug)" : (pct >= 86 ? "var(--c-dom)" : "var(--c-con)");
  document.getElementById("readerLineText").textContent = `${n.lines} / ${n.max_lines} lines`;
  document.getElementById("readerUpdated").textContent = n.updated ? `updated ${n.updated}` : "";

  const props = [];
  const faceted = hasActiveFilters() ? computeFacetedTagCounts() : null;
  (n.tags || []).forEach(t => {
    const active = isTagSelected(t);
    const cnt = faceted ? (faceted.get(normTag(t)) ?? "") : "";
    const title = active
      ? `Active filter #${t} — click to remove (Alt+click: only this tag)`
      : `Filter by #${t}${cnt !== "" ? ` (${cnt} matching)` : ""} (Alt+click: only this tag)`;
    props.push(
      `<button type="button" class="tag-chip ${active ? 'active' : ''}" data-action="toggle-tag" data-tag="${escAttr(t)}" aria-pressed="${active}" title="${escAttr(title)}">` +
      `<span>${active ? '✓ ' : ''}#${escHtml(t)}</span>` +
      `${active ? '<span style="font-size:9.5px;">✕</span>' : ''}</button>`
    );
  });
  (n.source_files || []).forEach(sf => {
    props.push(`<span class="src-chip" title="Source file">${escHtml(sf)}</span>`);
  });
  document.getElementById("readerProps").innerHTML = props.join("");
  renderFilterStrips();

  const contentBox = document.getElementById("readerContent");
  contentBox.innerHTML = state.showRaw
    ? `<pre class="raw-pre">${escHtml(n.raw)}</pre>`
    : renderMarkdown(n.body);

  const connBox = document.getElementById("readerConnections");
  const backlinks = n.backlinks || [], outgoing = n.outgoing || [];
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
  try { await navigator.clipboard.writeText(state.currentNote.raw || ""); } catch (_) {}
}

function setViewMode(mode) {
  state.viewMode = mode;
  document.querySelectorAll(".view-modes .btn").forEach(b =>
    b.classList.toggle("active", b.dataset.view === mode)
  );
  document.getElementById("graphPane").classList.toggle("hidden", mode === "reader");
  document.getElementById("readerPane").classList.toggle("hidden", mode === "graph");
  if (mode !== "reader") setTimeout(() => renderVisualization(), 30);
}

window.addEventListener("resize", () => {
  if (state.viewMode !== "reader") renderVisualization();
});

reloadVault(false);
</script>
</body>
</html>
"""
