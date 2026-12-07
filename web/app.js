/* 原神助手 · 前端（无框架） */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const main = $('#main');
  const state = {
    view: 'achievements',
    overview: null,
    filters: null,
    ach: { page: 1, size: 30, goal: '', version: '', q: '', sort: 'order', hideDone: false, expanded: new Set() },
  };
  let achTab = 'overview';
  const ACH_TABS = [
    { id: 'overview', label: '总览' },
    { id: 'list', label: '列表' },
    { id: 'versions', label: '版本' },
  ];

  const fmt = (n) => (n ?? 0).toLocaleString('zh-CN');
  const pct = (done, total) => (total ? (done * 100) / total : 0);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const dateStr = (ts) => (ts ? new Date(ts * 1000).toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' }) : '—');

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.ok === false) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function toast(msg, bad = false) {
    const node = document.createElement('div');
    node.className = 'toast' + (bad ? ' bad' : '');
    node.textContent = msg;
    document.body.appendChild(node);
    setTimeout(() => node.remove(), 3200);
  }

  /* ---------------- 导航 ---------------- */
  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });

  function switchView(view) {
    state.view = view;
    document.querySelectorAll('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === view));
    render();
  }

  async function render() {
    try {
      if (state.view === 'achievements') await renderAchievementsPage();
      else if (state.view === 'artifacts') await renderArtifacts();
      else if (state.view === 'lore') await renderLore();
      else if (state.view === 'wishes') await renderWishes();
      else if (state.view === 'data') await renderData();
    } catch (err) {
      main.innerHTML = `<div class="error">加载失败：${esc(err.message)}</div>`;
    }
  }

  /* ---------------- 成就（总览 / 列表 / 版本 三个 tab） ---------------- */
  async function renderAchievementsPage() {
    main.innerHTML = `
      <div style="text-align:right;margin-bottom:2px">
        <div class="tabs" id="achTabs" style="display:inline-flex">
          ${ACH_TABS.map((t) => `<button class="tab ${achTab === t.id ? 'active' : ''}" data-tab="${t.id}">${t.label}</button>`).join('')}
        </div>
      </div>
      <div id="achBody"></div>`;
    main.querySelectorAll('#achTabs .tab').forEach((btn) => {
      btn.addEventListener('click', async () => {
        achTab = btn.dataset.tab;
        main.querySelectorAll('#achTabs .tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === achTab));
        await renderAchBody();
      });
    });
    await renderAchBody();
  }

  async function renderAchBody() {
    const box = $('#achBody');
    if (!box) return;
    box.innerHTML = '<div class="loading">加载中…</div>';
    if (achTab === 'overview') await renderOverview(box);
    else if (achTab === 'list') await renderAchievements(box);
    else await renderVersions(box);
  }

  async function loadOverview(force = false) {
    if (!state.overview || force) state.overview = await api('/api/overview');
    return state.overview;
  }

  async function loadFilters(force = false) {
    if (!state.filters || force) state.filters = await api('/api/filters');
    return state.filters;
  }

  /* ---------------- 总览 ---------------- */
  async function renderOverview(box = main) {
    const d = await loadOverview(true);
    const t = d.totals;
    const C = 2 * Math.PI * 64;
    const offset = C * (1 - t.percent / 100);
    const latestDone = d.latest_achievements.filter((a) => a.done).length;

    box.innerHTML = `
      <div class="page-head">
        <div>
          <h1>成就总览</h1>
          <div class="sub">数据版本 ${esc(d.game_version || '—')} · 目录 ${fmt(t.total)} 条 · 最近同步 ${dateStr(d.data_source.catalog_synced_at)}</div>
        </div>
        <div style="display:flex;gap:8px">
          <button class="btn" id="btnShare">生成分享图</button>
        </div>
      </div>

      <div class="banner ${d.new_ids && d.new_ids.length ? '' : 'hidden'}" id="newBanner">
        本次同步发现 <b>${d.new_ids ? d.new_ids.length : 0}</b> 条新增成就（目录更新：${dateStr(d.data_source.catalog_synced_at)}）
      </div>

      <div class="card hero-card">
        <div class="hero">
          <div class="ring">
            <svg width="148" height="148">
              <defs><linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#a98d5a"/><stop offset="100%" stop-color="#e6d3a3"/>
              </linearGradient></defs>
              <circle cx="74" cy="74" r="64" fill="none" stroke="#232c3a" stroke-width="10"/>
              <circle cx="74" cy="74" r="64" fill="none" stroke="url(#ringGrad)" stroke-width="10"
                stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${offset}"/>
            </svg>
            <div class="ring-center">
              <div>
                <div class="ring-pct">${t.percent.toFixed(1)}%</div>
                <div class="ring-label">完成度</div>
              </div>
            </div>
          </div>
          <div class="hero-stats">
            <div class="stat"><div class="num done">${fmt(t.done)}</div><div class="lbl">已完成</div></div>
            <div class="stat"><div class="num left">${fmt(t.undone)}</div><div class="lbl">未完成</div></div>
            <div class="stat"><div class="num">${fmt(t.total)}</div><div class="lbl">成就总数</div></div>
            ${t.legacy_done ? `<div class="stat"><div class="num" style="color:var(--blue)">${fmt(t.legacy_done)}</div><div class="lbl">目录外记录</div></div>` : ''}
          </div>
          <div class="hero-aside">
            <div class="sub">最新版本</div>
            <div class="hero-ver">${esc(d.latest_version)}</div>
            <div class="sub">新增 ${d.latest_achievements.length} 条 · 已完成 ${latestDone} 条</div>
          </div>
        </div>
      </div>

      <div class="grid c2" style="margin-top:14px">
        <div class="card">
          <h2>版本进度</h2>
          <div class="version-list scroll">
            ${d.versions.map((v) => barRow(v.version, v.done, v.total, v.version === d.latest_version)).join('')}
          </div>
        </div>
        <div class="card">
          <h2>分类进度</h2>
          <div class="goal-grid scroll">
            ${d.goals.filter((g) => g.total > 0).map((g) => barRow(g.name, g.done, g.total, false, true)).join('')}
          </div>
        </div>
      </div>

      <div class="grid c2" style="margin-top:14px">
        <div class="card">
          <h2>最近完成</h2>
          <div class="recent">
            ${d.recent.map((r) => `
              <div class="recent-item">
                <span class="t">${esc(r.name)} <span class="badge">${esc(r.goal || '')}</span></span>
                <span class="d">${dateStr(r.done_at)}</span>
              </div>`).join('') || '<div class="muted">暂无完成记录</div>'}
          </div>
        </div>
        <div class="card">
          <h2>${esc(d.latest_version)} 版本成就</h2>
          <div class="recent">
            ${d.latest_achievements.slice(0, 9).map((a) => `
              <div class="recent-item">
                <span class="t">${esc(a.name)}</span>
                <span class="d">${a.done ? '<span class="badge green">已完成</span>' : '<span class="badge">未完成</span>'}</span>
              </div>`).join('') || '<div class="muted">暂无数据</div>'}
          </div>
        </div>
      </div>
    `;

    $('#btnShare').addEventListener('click', () => makeShareImage(d));
  }

  function barRow(name, done, total, highlight = false, compact = false) {
    const p = pct(done, total);
    const cls = p >= 99.999 ? 'bar full' : 'bar';
    if (compact) {
      return `
        <div class="goal-item">
          <div class="goal-line">
            <span class="name" title="${esc(name)}">${esc(name)}</span>
            <span class="nums"><b>${done}</b>/${total}</span>
          </div>
          <div class="${cls}"><i style="width:${p.toFixed(2)}%"></i></div>
        </div>`;
    }
    return `
      <div class="bar-row">
        <span class="name" title="${esc(name)}">${esc(name)}</span>
        <div class="${cls}"><i style="width:${p.toFixed(2)}%"></i></div>
        <span class="nums"><b>${done}</b> / ${total}${highlight ? ' <span class="badge gold">新</span>' : ''}</span>
      </div>`;
  }

  /* ---------------- 成就列表 ---------------- */
  async function renderAchievements(box = main) {
    const f = await loadFilters();
    const ov = await loadOverview();
    const s = state.ach;
    if (!s.expanded) s.expanded = new Set();

    box.innerHTML = `
      <div class="page-head">
        <div><h1>成就</h1><div class="sub">共 ${fmt(ov.totals.total)} 条 · 已完成 ${fmt(ov.totals.done)} · 行尾按钮可手动维护进度</div></div>
      </div>
      <div class="ach-layout">
        <aside class="card goal-rail">
          <div class="rail-title">分类</div>
          <div class="rail-list" id="goalRail">
            <button class="goal-item ${!s.goal ? 'active' : ''}" data-goal="">
              <span class="name">全部成就</span><span class="cnt">${ov.totals.done}/${ov.totals.total}</span>
            </button>
            ${f.goals.map((g) => `
              <button class="goal-item ${String(g.id) === String(s.goal) ? 'active' : ''}" data-goal="${g.id}">
                <span class="name" title="${esc(g.name)}">${esc(g.name)}</span><span class="cnt">${g.done}/${g.total}</span>
              </button>`).join('')}
          </div>
        </aside>

        <section class="ach-main">
          <div class="toolbar">
            <input id="fq" placeholder="搜索成就名称 / 描述" value="${esc(s.q)}" />
            <select id="fver">
              <option value="">全部版本</option>
              ${f.versions.map((v) => `<option value="${esc(v.version)}" ${v.version === s.version ? 'selected' : ''}>${esc(v.version)}（${v.done}/${v.total}）</option>`).join('')}
            </select>
            <select id="fsort">
              <option value="order" ${s.sort === 'order' ? 'selected' : ''}>默认顺序</option>
              <option value="version" ${s.sort === 'version' ? 'selected' : ''}>按版本</option>
              <option value="recent" ${s.sort === 'recent' ? 'selected' : ''}>按完成时间</option>
              <option value="name" ${s.sort === 'name' ? 'selected' : ''}>按名称</option>
            </select>
            <button class="btn ${s.hideDone ? 'gold' : ''}" id="toggleDone">隐藏已完成</button>
          </div>
          <div class="card" id="achTable"><div class="loading">加载中…</div></div>
        </section>
      </div>
    `;

    const reload = () => { s.page = 1; loadAchGroups(); };
    $('#goalRail').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-goal]');
      if (!btn) return;
      s.goal = btn.dataset.goal;
      $$('#goalRail .goal-item').forEach((n) => n.classList.toggle('active', n === btn));
      reload();
    });
    $('#fq').addEventListener('input', debounce(() => { s.q = $('#fq').value.trim(); reload(); }, 260));
    $('#fver').addEventListener('change', () => { s.version = $('#fver').value; reload(); });
    $('#fsort').addEventListener('change', () => { s.sort = $('#fsort').value; reload(); });
    $('#toggleDone').addEventListener('click', () => {
      s.hideDone = !s.hideDone;
      $('#toggleDone').classList.toggle('gold', s.hideDone);
      reload();
    });

    await loadAchGroups();
  }

  async function loadAchGroups() {
    const s = state.ach;
    const params = new URLSearchParams({
      group: 1,
      page: s.page,
      size: s.size,
      sort: s.sort,
      status: s.hideDone ? 'undone' : 'all',
    });
    if (s.goal) params.set('goal', s.goal);
    if (s.version) params.set('version', s.version);
    if (s.q) params.set('q', s.q);
    const data = await api('/api/achievements?' + params.toString());
    const box = $('#achTable');
    if (!box) return;

    const rows = data.items.map((item) => {
      const multi = item.stages.length > 1;
      const open = s.expanded.has(item.id);
      const group = `
        <tr class="group-row ${open ? 'open' : ''} ${multi ? 'multi' : ''}" data-gid="${item.id}" data-multi="${multi ? 1 : 0}">
          <td class="name"><span class="caret">${multi ? '▶' : ''}</span><span class="gname">${esc(item.name)}</span></td>
          <td class="tag-ver">${esc(item.version)}</td>
          <td class="center">${multi ? `<span class="badge stage">${item.done_count}/${item.stage_total}</span>` : '<span class="dim">—</span>'}</td>          <td>${item.done ? '<span class="badge green">已完成</span>' : (item.done_count ? `<span class="badge gold">${item.done_count}/${item.stage_total}</span>` : '<span class="badge">未完成</span>')}</td>
          <td class="dim col-optional">${dateStr(latestDone(item))}</td>
          <td class="col-right"><button class="mark-btn ${item.done ? 'is-done undo' : ''}" data-toggle-group="${item.id}">${item.done ? '已完成' : '全部完成'}</button></td>
        </tr>`;
      if (!multi || !open) return group;
      const stages = item.stages.map((st) => `
        <tr class="stage-row" data-id="${st.id}">
          <td class="name">
            <div class="stage-cell">
              <span class="stage-no">${st.stage_index}</span>
              <span class="stage-desc" title="${esc(st.description || '')}">${esc(st.description || '')}</span>
            </div>
          </td>
          <td class="tag-ver">${esc(st.version)}</td>
          <td class="center"><span class="dim">${st.stage_index}/${st.stage_total}</span></td>
          <td>${st.done ? '<span class="badge green">已完成</span>' : '<span class="badge">未完成</span>'}</td>
          <td class="dim col-optional">${dateStr(st.done_at)}</td>
          <td class="col-right"><button class="linkbtn" data-mark="${st.id}" data-done="${st.done ? 1 : 0}">${st.done ? '取消' : '标记完成'}</button></td>
        </tr>`).join('');
      return group + stages;
    }).join('');

    box.innerHTML = `
      <div class="table-wrap">
        <table>
          <colgroup>
            <col />
            <col style="width:92px" />
            <col style="width:88px" />
            <col style="width:112px" />
            <col class="col-optional" style="width:132px" />
            <col style="width:112px" />
          </colgroup>
          <thead><tr>
            <th>成就</th><th>版本</th><th class="center">阶段</th><th>状态</th>
            <th class="col-optional">完成时间</th><th class="col-right">标记</th>
          </tr></thead>
          <tbody>${rows || '<tr><td colspan="6" class="dim" style="text-align:center;padding:26px">没有符合条件的成就</td></tr>'}</tbody>
        </table>
      </div>
      <div class="pager">
        <span>${fmt(data.ach_total)} 条 / ${fmt(data.groups_total)} 组 · 第 ${data.page}/${Math.max(data.pages, 1)} 页</span>
        <button class="btn small" id="prevPage" ${data.page <= 1 ? 'disabled' : ''}>上一页</button>
        <button class="btn small" id="nextPage" ${data.page >= data.pages ? 'disabled' : ''}>下一页</button>
      </div>`;

    box.querySelectorAll('tr.group-row').forEach((tr) => {
      tr.addEventListener('click', () => {
        const gid = Number(tr.dataset.gid);
        if (tr.dataset.multi === '1') {
          if (s.expanded.has(gid)) s.expanded.delete(gid);
          else s.expanded.add(gid);
          loadAchGroups();
        } else {
          openDetail(String(gid));
        }
      });
    });
    box.querySelectorAll('tr.stage-row').forEach((tr) => {
      tr.addEventListener('click', () => openDetail(tr.dataset.id));
    });
    box.querySelectorAll('[data-toggle-group]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const gid = Number(btn.dataset.toggleGroup);
        const item = data.items.find((x) => x.id === gid);
        try {
          const r = await api(`/api/achievements/${gid}/toggle-group`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ done: !item.done }),
          });
          toast(r.done ? `已标记完成：${item.name}（${r.count} 个阶段）` : `已取消完成：${item.name}`);
          state.overview = null;
          await loadAchGroups();
          refreshSidebar();
        } catch (err) {
          toast('操作失败：' + err.message, true);
        }
      });
    });
    box.querySelectorAll('[data-mark]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.mark);
        const done = btn.dataset.done === '1';
        try {
          await api(`/api/achievements/${id}/toggle`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ done: !done }),
          });
          state.overview = null;
          await loadAchGroups();
          refreshSidebar();
        } catch (err) {
          toast('操作失败：' + err.message, true);
        }
      });
    });
    const prev = $('#prevPage');
    const next = $('#nextPage');
    if (prev) prev.addEventListener('click', () => { s.page -= 1; loadAchGroups(); });
    if (next) next.addEventListener('click', () => { s.page += 1; loadAchGroups(); });
  }

  function latestDone(item) {
    const stamps = item.stages.map((s) => s.done_at).filter(Boolean);
    return stamps.length ? Math.max(...stamps) : null;
  }
  /* ---------------- 版本 ---------------- */
  async function renderVersions(box = main) {
    const d = await loadOverview(true);
    box.innerHTML = `
      <div class="page-head"><div><h1>版本</h1><div class="sub">按版本统计成就完成情况，点击卡片查看该版本成就</div></div></div>
      <div class="vcards">
        ${d.versions.slice().reverse().map((v) => {
          const p = pct(v.done, v.total);
          return `<div class="vcard" data-version="${esc(v.version)}">
            <div class="v">${esc(v.version)} ${v.version === d.latest_version ? '<span class="badge gold">最新</span>' : ''}</div>
            <div class="n">${v.done} / ${v.total} 已完成 · ${p.toFixed(1)}%</div>
            <div class="bar ${p >= 99.999 ? 'full' : ''}"><i style="width:${p.toFixed(2)}%"></i></div>
          </div>`;
        }).join('')}
      </div>`;
    box.querySelectorAll('.vcard').forEach((card) => {
      card.addEventListener('click', async () => {
        state.ach = { ...state.ach, version: card.dataset.version, page: 1 };
        achTab = 'list';
        await renderAchievementsPage();
      });
    });
  }

  /* ---------------- 数据 ---------------- */
  async function renderData() {
    const d = await loadOverview(true);
    const ds = d.data_source || {};
    const settings = await api('/api/settings');
    const kb = await api('/api/knowledge/status');
    main.innerHTML = `
      <div class="page-head"><div><h1>数据</h1><div class="sub">导入进度、刷新成就目录</div></div></div>

      <div class="grid c2">
        <div class="card">
          <h2>当前状态</h2>
          <div class="kv">
            <span class="k">游戏目录</span><span>${esc(d.game_dir || '未检测到')}</span>
            <span class="k">游戏版本</span><span>${esc(d.game_version || '—')}</span>
            <span class="k">成就目录</span><span>${fmt(d.totals.total)} 条 · 同步于 ${dateStr(ds.catalog_synced_at)}</span>
            <span class="k">进度来源</span><span>${esc(ds.last_import_source || '—')} · ${dateStr(ds.last_import_at)} · ${fmt(ds.last_import_count || 0)} 条</span>
            <span class="k">已完成 / 未完成</span><span>${fmt(d.totals.done)} / ${fmt(d.totals.undone)}</span>
            <span class="k">历史成就</span><span>${fmt(d.totals.legacy_done)} 条（目录中已不存在的 id）</span>
          </div>
          <div style="margin-top:16px;display:flex;gap:10px">
            <button class="btn" id="btnRefresh">刷新成就目录</button>
          </div>
        </div>

        <div class="card">
          <h2>导入进度</h2>
          <div class="drop" id="drop">
            把 JSON 文件拖到这里，或 <label style="color:var(--gold);cursor:pointer">点击选择文件<input type="file" id="file" accept=".json,application/json" hidden /></label>
          </div>
          <div class="hint" style="margin-top:12px">
            支持格式：<br />
            · cocogoat 存档（含 <code>achievement2</code>，或浏览器 localStorage 全量导出）<br />
            · UIAF 标准（<code>{"info":…,"list":[…]}</code>）<br />
            导入会覆盖现有进度（以导入文件为准）。
          </div>
        </div>
      </div>

      <div class="card" style="margin-top:14px">
        <h2>AI 设置（DeepSeek）</h2>
        <div class="kv">
          <span class="k">API Key</span><span>${settings.configured ? esc(settings.key_masked) : '未配置'}</span>
          <span class="k">接口地址</span><span>${esc(settings.base_url)}</span>
          <span class="k">模型</span><span>${esc(settings.model)}</span>
          <span class="k">原学家模型</span><span>${settings.lore_model ? esc(settings.lore_model) : '跟随默认'}</span>
        </div>
        <div class="toolbar" style="margin-top:12px">
          <input id="setKey" type="password" placeholder="粘贴新的 API Key（留空表示不修改）" style="flex:1 1 320px" />
          <select id="setModel">
            <option value="deepseek-flash" ${settings.model === 'deepseek-flash' ? 'selected' : ''}>deepseek-flash（默认，快）</option>
            <option value="deepseek-v4-pro" ${settings.model === 'deepseek-v4-pro' ? 'selected' : ''}>deepseek-v4-pro（更强）</option>
          </select>
          <button class="btn gold" id="setSave">保存</button>
        </div>
        <div class="toolbar" style="margin-top:8px">
          <span class="muted small" style="align-self:center">原学家模型</span>
          <select id="setLoreModel">
            <option value="" ${!settings.lore_model ? 'selected' : ''}>跟随默认</option>
            <option value="deepseek-flash" ${settings.lore_model === 'deepseek-flash' ? 'selected' : ''}>deepseek-flash</option>
            <option value="deepseek-v4-pro" ${settings.lore_model === 'deepseek-v4-pro' ? 'selected' : ''}>deepseek-v4-pro（推荐）</option>
          </select>
          <label class="check"><input type="checkbox" id="setLoreThinking" ${settings.lore_thinking ? 'checked' : ''}/> 原学家开启思考</label>
          <label class="check"><input type="checkbox" id="setLoreVerify" ${settings.lore_verify ? 'checked' : ''}/> 回答后逐句核对（更准但更贵）</label>
        </div>
        <div class="toolbar" style="margin-top:8px">
          <span class="muted small" style="align-self:center">推理强度</span>
          <select id="setEffort" title="reasoning_effort：关闭=none，其余为思考模式下的强度">
            <option value="none" ${settings.reasoning_effort === 'none' ? 'selected' : ''}>关闭（最快）</option>
            <option value="low" ${settings.reasoning_effort === 'low' ? 'selected' : ''}>低</option>
            <option value="high" ${settings.reasoning_effort === 'high' ? 'selected' : ''}>高</option>
            <option value="max" ${settings.reasoning_effort === 'max' ? 'selected' : ''}>最高（最慢最贵）</option>
          </select>
          <span class="muted small" style="align-self:center">思考预算</span>
          <input id="setThinkingTokens" type="number" min="1000" max="393216" step="1000" value="${settings.thinking_max_tokens}" title="思考模式下的 max_tokens（官方上限 393216）" style="flex:0 0 130px;width:130px" />
          <span class="hint" style="align-self:center">开启思考时的输出上限；关闭时使用 ${fmt(settings.max_tokens)}</span>
        </div>
        <div class="hint">Key 只保存在本机 <code>data/settings.json</code>；除调用 DeepSeek 外不会发往任何地方。</div>
      </div>

      <div class="card" style="margin-top:14px">
        <h2>资料库（genshin-db）</h2>
        <div class="kv">
          <span class="k">角色 / 武器 / 套装</span><span>${kb.characters} / ${kb.weapons} / ${kb.sets}</span>
          <span class="k">当前数据版本</span><span>${kb.version ? esc(kb.version) : '尚未导入（更新一次即可）'}</span>
          <span class="k">构建时间</span><span>${kb.built_at ? new Date(kb.built_at * 1000).toLocaleString('zh-CN') : '—'}</span>
          <span class="k">线上最新</span><span id="kbLatest">—</span>
        </div>
        <div class="toolbar" style="margin-top:12px">
          <button class="btn" id="kbCheck">检查更新</button>
          <button class="btn gold" id="kbUpdate">更新资料库</button>
        </div>
        <div class="hint">数据来自 npm 包 <code>genshin-db</code>（MIT），从 registry.npmjs.org 下载；更新会覆盖 <code>data/knowledge.json</code>。</div>
      </div>

      <div class="card" style="margin-top:14px">
        <h2>文本资料库（原学家）</h2>
        <div class="sub" id="loreUpdText">读取中…</div>
        <div class="bar" style="margin-top:12px"><i id="loreUpdBar" style="width:0%"></i></div>
        <div class="toolbar" style="margin-top:12px">
          <button class="btn gold" id="loreUpdStart">更新文本</button>
          <span class="dim small" id="loreUpdStep"></span>
        </div>
        <div class="hint">从 BWIKI 抓取角色故事 / 书籍 / 任务剧情并重建 <code>lore.db</code>，约 10~15 分钟，后台运行，关页面不影响。</div>
      </div>
    `;

    const renderLoreUpd = (st) => {
      $('#loreUpdBar').style.width = (st.progress || 0) + '%';
      $('#loreUpdText').textContent = st.state === 'running'
        ? `更新中（${st.step + 1}/${st.total_steps || 4}）：${st.step_name}`
        : (st.state === 'done' ? '更新完成' : (st.state === 'error' ? '更新失败' : '尚未更新'));
      $('#loreUpdStep').textContent = st.message || '';
      $('#loreUpdStart').disabled = st.state === 'running';
      $('#loreUpdStart').textContent = st.state === 'running' ? '更新中…' : '更新文本';
    };
    let loreUpdTimer = null;
    const pollLoreUpd = async () => {
      try {
        const st = await api('/api/lore/update/status');
        renderLoreUpd(st);
        if (st.state === 'running') {
          clearTimeout(loreUpdTimer);
          loreUpdTimer = setTimeout(pollLoreUpd, 2000);
        }
      } catch { /* ignore */ }
    };
    $('#loreUpdStart').addEventListener('click', async () => {
      try {
        await api('/api/lore/update/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
        toast('已开始后台更新文本资料');
        pollLoreUpd();
      } catch (err) {
        toast('启动失败：' + err.message, true);
      }
    });
    pollLoreUpd();

    $('#kbCheck').addEventListener('click', async () => {
      try {
        const latest = await api('/api/knowledge/latest');
        const same = kb.version && kb.version === latest.version;
        $('#kbLatest').textContent = `${latest.version}${same ? '（已是最新）' : '（可更新）'}`;
      } catch (err) {
        toast('检查失败：' + err.message, true);
      }
    });

    $('#kbUpdate').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = '更新中…';
      try {
        const r = await api('/api/knowledge/update', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        toast(`资料库已更新到 ${r.version}：角色 ${r.characters} / 武器 ${r.weapons} / 套装 ${r.sets}`);
        await renderData();
      } catch (err) {
        toast('更新失败：' + err.message, true);
        btn.disabled = false;
        btn.textContent = '更新资料库';
      }
    });

    $('#setSave').addEventListener('click', async () => {
      const key = $('#setKey').value.trim();
      const model = $('#setModel').value;
      const effort = $('#setEffort').value;
      const thinkingTokens = Number($('#setThinkingTokens').value) || undefined;
      const loreModel = $('#setLoreModel').value;
      const loreThinking = $('#setLoreThinking').checked;
      const loreVerify = $('#setLoreVerify').checked;
      try {
        const r = await api('/api/settings', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            api_key: key || undefined,
            model,
            reasoning_effort: effort,
            thinking: effort !== 'none',
            thinking_max_tokens: thinkingTokens,
            lore_model: loreModel,
            lore_thinking: loreThinking,
            lore_verify: loreVerify,
          }),
        });
        toast(r.configured ? '已保存，AI 功能可用' : '已保存（尚未配置 Key）');
        await renderData();
      } catch (err) {
        toast('保存失败：' + err.message, true);
      }
    });

    $('#btnRefresh').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = '同步中…';
      try {
        const r = await api('/api/refresh', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
        toast(`目录已更新：${r.count} 条，新增 ${r.new_ids.length} 条`);
        await loadOverview(true);
        renderData();
      } catch (err) {
        toast('同步失败：' + err.message, true);
        btn.disabled = false;
        btn.textContent = '刷新成就目录';
      }
    });

    const drop = $('#drop');
    const file = $('#file');
    const handleFile = async (f) => {
      if (!f) return;
      try {
        const text = await f.text();
        const payload = JSON.parse(text);
        const r = await api('/api/import', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ payload }) });
        toast(`导入成功：${r.source} · ${r.count} 条`);
        await loadOverview(true);
        renderData();
      } catch (err) {
        toast('导入失败：' + err.message, true);
      }
    };
    file.addEventListener('change', () => handleFile(file.files[0]));
    drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('hover'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('hover'));
    drop.addEventListener('drop', (e) => {
      e.preventDefault();
      drop.classList.remove('hover');
      handleFile(e.dataTransfer.files[0]);
    });
  }

  /* ---------------- 详情抽屉 ---------------- */
  async function openDetail(id) {
    const drawer = $('#drawer');
    const body = $('#drawerBody');
    drawer.classList.remove('hidden');
    body.innerHTML = '<div class="loading">加载中…</div>';
    try {
      const a = await api('/api/achievements/' + id);
      const rewards = Object.entries(a.rewards || {}).map(([k, v]) => {
        const label = k === '201' ? '原石' : `道具 ${k}`;
        return `<span class="reward">${esc(label)} × ${v.count ?? '?'}</span>`;
      }).join('');
      const stages = (a.stages || []).filter((s) => s.id !== a.id);
      body.innerHTML = `
        <div class="sub">${esc(a.goal || '')} · ${esc(a.version)}${a.stage_total > 1 ? ` · 阶段 ${a.stage_index}/${a.stage_total}` : ''}</div>
        <h3>${esc(a.name)}</h3>
        <div>${a.done ? '<span class="badge green">已完成</span>' : '<span class="badge">未完成</span>'}
          ${a.done_at ? `<span class="badge">${dateStr(a.done_at)}</span>` : ''}
          ${!a.done && a.current ? `<span class="badge gold">进度 ${a.current}${a.progress ? '/' + a.progress : ''}</span>` : ''}
        </div>
        <div class="desc">${esc(a.description || '（暂无描述）')}</div>
        ${rewards ? `<h2 style="font-size:13px;margin:16px 0 6px">奖励</h2><div>${rewards}</div>` : ''}
        ${stages.length ? `
          <h2 style="font-size:13px;margin:18px 0 6px">同一成就的其他阶段</h2>
          ${stages.map((s) => `<div class="stage"><div class="st">阶段 ${s.stage_index} ${s.done ? '· 已完成' : ''}</div><div class="sd">${esc(s.description || '')}</div></div>`).join('')}
        ` : ''}
        <div class="actions">
          <button class="btn ${a.done ? '' : 'gold'}" id="btnToggle">${a.done ? '取消完成标记' : '标记为完成'}</button>
          <a class="btn" href="${esc(a.search_url)}" target="_blank" rel="noreferrer">搜索攻略</a>
        </div>
      `;
      const toggleBtn = $('#btnToggle');
      if (toggleBtn) {
        toggleBtn.addEventListener('click', async () => {
          toggleBtn.disabled = true;
          try {
            const r = await api(`/api/achievements/${a.id}/toggle`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ done: !a.done }),
            });
            toast(r.done ? '已标记完成' : '已取消完成');
            state.overview = null;
            refreshSidebar();
            if ($('#achTable')) await loadAchTable();
            await openDetail(a.id);
          } catch (err) {
            toast('操作失败：' + err.message, true);
            toggleBtn.disabled = false;
          }
        });
      }
    } catch (err) {
      body.innerHTML = `<div class="error">${esc(err.message)}</div>`;
    }
  }

  document.querySelectorAll('#drawer [data-close]').forEach((n) => n.addEventListener('click', () => $('#drawer').classList.add('hidden')));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') $('#drawer').classList.add('hidden'); });

  /* ---------------- 分享图 ---------------- */
  function makeShareImage(d) {
    const W = 1200, H = 630;
    const canvas = document.createElement('canvas');
    canvas.width = W; canvas.height = H;
    const g = canvas.getContext('2d');
    const grad = g.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, '#151b25');
    grad.addColorStop(1, '#0d1015');
    g.fillStyle = grad;
    g.fillRect(0, 0, W, H);

    g.strokeStyle = 'rgba(211,188,142,.25)';
    g.lineWidth = 2;
    roundRect(g, 28, 28, W - 56, H - 56, 22);
    g.stroke();

    g.fillStyle = '#d3bc8e';
    g.font = "600 30px 'Microsoft YaHei', sans-serif";
    g.fillText('原神 · 成就完成度', 70, 92);
    g.fillStyle = '#8c95a6';
    g.font = "18px 'Microsoft YaHei', sans-serif";
    g.fillText(`数据版本 ${d.game_version || '—'} · ${new Date().toLocaleDateString('zh-CN')}`, 70, 126);

    g.fillStyle = '#f2e8d5';
    g.font = "700 96px 'Microsoft YaHei', sans-serif";
    g.fillText(`${d.totals.percent.toFixed(1)}%`, 70, 265);
    g.fillStyle = '#8c95a6';
    g.font = "22px 'Microsoft YaHei', sans-serif";
    g.fillText(`已完成 ${fmt(d.totals.done)} / ${fmt(d.totals.total)}`, 74, 315);

    // 进度条
    g.fillStyle = '#232c3a';
    roundRect(g, 70, 350, W - 140, 16, 8); g.fill();
    const barGrad = g.createLinearGradient(70, 0, W - 70, 0);
    barGrad.addColorStop(0, '#a98d5a'); barGrad.addColorStop(1, '#e6d3a3');
    g.fillStyle = barGrad;
    roundRect(g, 70, 350, Math.max(16, (W - 140) * d.totals.percent / 100), 16, 8); g.fill();

    // 版本进度
    const versions = d.versions.slice(-6);
    const colW = (W - 140) / versions.length;
    versions.forEach((v, i) => {
      const x = 70 + i * colW;
      g.fillStyle = '#cfd6e2';
      g.font = "600 18px 'Microsoft YaHei', sans-serif";
      g.fillText(v.version, x, 445);
      g.fillStyle = '#8c95a6';
      g.font = "15px 'Microsoft YaHei', sans-serif";
      g.fillText(`${v.done}/${v.total}`, x, 472);
      g.fillStyle = '#232c3a';
      roundRect(g, x, 492, colW - 26, 8, 4); g.fill();
      g.fillStyle = pct(v.done, v.total) >= 99.999 ? '#7fc8a9' : '#d3bc8e';
      roundRect(g, x, 492, Math.max(4, (colW - 26) * pct(v.done, v.total) / 100), 8, 4); g.fill();
    });

    g.fillStyle = '#5d6675';
    g.font = "16px 'Microsoft YaHei', sans-serif";
    g.fillText('原神助手 · 本地生成', 70, H - 62);

    canvas.toBlob((blob) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `原神成就-${d.totals.percent.toFixed(1)}pct.png`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    });
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function debounce(fn, ms) {
    let timer;
    return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
  }

  /* ---------------- 圣遗物 ---------------- */
  let ART_META = null;

  function comboMarkup(inputClass, placeholder) {
    return `
      <div class="combo">
        <input class="combo-input ${inputClass}" placeholder="${esc(placeholder)}" autocomplete="off" />
        <div class="combo-menu hidden"></div>
      </div>`;
  }

  function slotCard(slot, meta) {
    const mains = meta.main_stats[slot] || [];
    return `
      <div class="card art-slot" data-slot="${esc(slot)}">
        <div class="art-slot-head">${esc(slot)}</div>
        <div class="art-field"><label>套装</label>${comboMarkup('a-set', '搜索套装名')}</div>
        <div class="art-field"><label>主词条</label>
          <select class="a-main">${mains.map((m) => `<option>${esc(m)}</option>`).join('')}</select>
        </div>
        <div class="art-field-row">
          <div class="art-field"><label>星级</label><select class="a-star"><option>5</option><option>4</option></select></div>
          <div class="art-field"><label>等级</label><input class="a-level" type="number" min="0" max="20" value="20" /></div>
        </div>
        <div class="art-subs">
          <div class="sub-title">副词条</div>
          ${[0, 1, 2, 3].map(() => `
            <div class="sub-row">
              <select class="a-sub-stat"><option value="">（无）</option>${meta.sub_stats.map((s) => `<option>${esc(s)}</option>`).join('')}</select>
              <input class="a-sub-val" type="number" step="0.1" min="0" placeholder="数值" />
            </div>`).join('')}
        </div>
      </div>`;
  }

  function bindCombos() {
    const charOptions = (ART_META.characters || []).map((c) => c.name);
    const setOptions = ART_META.sets || [];
    document.querySelectorAll('.combo').forEach((root) => {
      if (root.dataset.bound) return;
      root.dataset.bound = '1';
      const input = root.querySelector('.combo-input');
      const menu = root.querySelector('.combo-menu');
      const options = input.classList.contains('a-set') ? setOptions : charOptions;
      const render = (value) => {
        const query = (value || '').trim().toLowerCase();
        let list = query ? options.filter((o) => o.toLowerCase().includes(query)) : options;
        list = list.slice(0, 120);
        menu.innerHTML = list.length
          ? list.map((o) => `<div class="combo-item" data-value="${esc(o)}">${esc(o)}</div>`).join('')
          : '<div class="combo-empty">没有匹配，可直接用输入内容</div>';
        menu.classList.remove('hidden');
      };
      input.addEventListener('focus', () => render(input.value));
      input.addEventListener('input', () => render(input.value));
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          menu.classList.add('hidden');
          input.blur();
        } else if (e.key === 'Enter') {
          const first = menu.querySelector('.combo-item');
          if (first) {
            e.preventDefault();
            input.value = first.dataset.value;
            menu.classList.add('hidden');
            input.dispatchEvent(new Event('change', { bubbles: true }));
          } else {
            menu.classList.add('hidden');
          }
        }
      });
      menu.addEventListener('mousedown', (e) => {
        const item = e.target.closest('.combo-item');
        if (!item) return;
        e.preventDefault();
        input.value = item.dataset.value;
        menu.classList.add('hidden');
        input.dispatchEvent(new Event('change', { bubbles: true }));
      });
      input.addEventListener('blur', () => setTimeout(() => menu.classList.add('hidden'), 120));
    });
  }

  async function renderArtifacts() {
    if (!ART_META) ART_META = await api('/api/artifacts/meta');
    const meta = ART_META;
    const settings = meta.settings || {};

    main.innerHTML = `
      <div class="page-head">
        <div><h1>攻略</h1><div class="sub">查角色配装攻略；需要时展开「圣遗物评分」给手上这套打分</div></div>
        <div style="display:flex;gap:8px">
          <button class="btn" id="artReguide" title="让模型重新生成该角色的攻略条目">刷新攻略</button>
        </div>
      </div>
      ${settings.configured ? '' : '<div class="banner">尚未配置 DeepSeek API Key，生成/刷新攻略不可用——到「数据」页填写后即可使用。</div>'}
      <div class="card art-head">
        <label>角色</label>
        <div class="combo combo-char">
          <input id="artChar" class="combo-input" placeholder="搜索角色名，例如 芙宁娜" autocomplete="off" />
          <div class="combo-menu hidden"></div>
        </div>
        <span class="muted" id="artGuideHint"></span>
      </div>
      <div id="artGuide"></div>

      <details class="card" id="artScoring" style="margin-top:16px">
        <summary>圣遗物评分（可选）</summary>
        <div class="hint" style="margin:10px 0 14px">套装和数值都不是必填：只填想评分的部位即可，留空的部位会跳过。</div>
        <div class="art-grid">${meta.slots.map((slot) => slotCard(slot, meta)).join('')}</div>
        <div class="toolbar" style="margin-top:14px">
          <button class="btn" id="artLocal">仅本地评分</button>
          <button class="btn gold" id="artAi">AI 分析</button>
          <span class="muted small">评分会结合当前角色的攻略条目</span>
        </div>
        <div id="artResult"></div>
      </details>
    `;

    $('#artAi').addEventListener('click', () => runArtifact(true));
    $('#artLocal').addEventListener('click', () => runArtifact(false));
    $('#artReguide').addEventListener('click', async () => {
      const character = $('#artChar').value.trim();
      if (!character) return toast('先选择角色', true);
      toast('正在生成攻略…');
      try {
        const r = await api('/api/artifacts/guide/refresh', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ character }),
        });
        renderGuideCard(r.guide);
        toast('攻略已生成');
      } catch (err) {
        toast('生成失败：' + err.message, true);
      }
    });
    $('#artChar').addEventListener('change', () => loadGuide());
    bindCombos();
    await loadGuide();
  }

  async function loadGuide() {
    const character = $('#artChar').value.trim();
    const box = $('#artGuide');
    if (!character) {
      box.innerHTML = `<div class="card"><h2>查攻略</h2><div class="hint">先在上面选择角色，会显示已保存的攻略；没有的话点右上角「刷新攻略」生成。</div></div>`;
      $('#artGuideHint').textContent = '';
      return;
    }
    const info = (ART_META.characters || []).find((c) => c.name === character);
    const prefix = info ? `${info.element || ''} · ${info.weapon || ''} · ${info.rank || ''}星` : '';
    $('#artGuideHint').textContent = prefix;
    box.innerHTML = '<div class="card"><div class="loading">读取攻略…</div></div>';
    try {
      const r = await api('/api/artifacts/guide?character=' + encodeURIComponent(character));
      if (r.guide) renderGuideCard(r.guide);
      else box.innerHTML = `<div class="card"><h2>还没有「${esc(character)}」的攻略</h2><div class="hint">点右上角「刷新攻略」，让模型基于角色天赋、同类型武器和五星套装生成一份。</div></div>`;
    } catch (err) {
      box.innerHTML = `<div class="card"><div class="error">读取失败：${esc(err.message)}</div></div>`;
    }
  }

  function renderGuideCard(guide) {
    const box = $('#artGuide');
    if (!box) return;
    if (!guide) {
      box.innerHTML = '<div class="card"><div class="error">攻略生成失败</div></div>';
      return;
    }
    const weapons = (guide.weapons || []).map((w) => `<span title="${esc(w.reason || '')}">${esc(w.name)}${w.tier ? '（' + esc(w.tier) + '）' : ''}</span>`).join(' / ');
    box.innerHTML = `
      <div class="card">
        <h2>角色攻略 <span class="badge">${esc(guide._source || '')}</span></h2>
        <div class="kv">
          <span class="k">定位</span><span>${esc(guide.role || '—')}</span>
          <span class="k">主词条</span><span>${Object.entries(guide.main_stats || {}).map(([k, v]) => `${esc(k)}：${(v || []).map(esc).join('/')}`).join('；') || '—'}</span>
          <span class="k">推荐套装</span><span>${(guide.sets || []).map(esc).join(' / ') || '—'}</span>
          ${weapons ? `<span class="k">推荐武器</span><span>${weapons}</span>` : ''}
          <span class="k">参考面板</span><span>${Object.entries(guide.target || {}).map(([k, v]) => `${esc(k)} ${v}`).join(' · ') || '—'}</span>
        </div>
        ${(guide.notes || []).length ? `<div class="ai-title" style="margin-top:14px">要点</div><ul>${guide.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
      </div>`;
  }

  function collectArtifacts() {
    const pieces = [];
    document.querySelectorAll('.art-slot').forEach((card) => {
      const slot = card.dataset.slot;
      const set = card.querySelector('.a-set').value.trim();
      const main = card.querySelector('.a-main').value;
      const star = Number(card.querySelector('.a-star').value);
      const level = Number(card.querySelector('.a-level').value || 0);
      const subs = [];
      card.querySelectorAll('.sub-row').forEach((row) => {
        const stat = row.querySelector('.a-sub-stat').value;
        const value = parseFloat(row.querySelector('.a-sub-val').value);
        if (stat && value > 0) subs.push({ stat, value });
      });
      if (subs.length || set) pieces.push({ slot, set, main, star, level, subs });
    });
    return pieces;
  }

  async function runArtifact(useAi) {
    const character = $('#artChar').value.trim();
    if (!character) return toast('先选择角色', true);
    const pieces = collectArtifacts();
    if (!pieces.length) return toast('至少填写一个部位（套装或副词条）', true);
    const box = $('#artResult');
    box.innerHTML = `<div class="card"><div class="loading">${useAi ? 'DeepSeek 分析中，可能需要几秒…' : '计算中…'}</div></div>`;
    try {
      const r = await api('/api/artifacts/analyze', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ character, pieces, use_ai: useAi }),
      });
      renderArtifactResult(r);
    } catch (err) {
      box.innerHTML = `<div class="card"><div class="error">${esc(err.message)}</div></div>`;
    }
  }

  function renderArtifactResult(r) {
    const local = r.local || {};
    const ai = r.ai;
    const guide = r.guide || {};
    const pieceRows = (local.pieces || []).map((p) => `
      <tr>
        <td class="name">${esc(p.slot)}</td>
        <td class="dim">${esc(p.set || '—')}</td>
        <td class="dim">${esc(p.main || '—')}</td>
        <td><b>${p.rolls}</b> 词条</td>
        <td>${p.score}</td>
      </tr>`).join('');

    const aiBlock = ai ? `
      <div class="card" style="margin-top:16px">
        <h2>AI 分析 <span class="badge gold">DeepSeek</span></h2>
        <div class="ai-verdict md">${renderMarkdown(ai.verdict || '')}</div>
        <div class="ai-cols">
          <div><div class="ai-title">优点</div><ul>${(ai.strengths || []).map((s) => `<li>${esc(s)}</li>`).join('') || '<li class="dim">—</li>'}</ul></div>
          <div><div class="ai-title">短板</div><ul>${(ai.weaknesses || []).map((s) => `<li>${esc(s)}</li>`).join('') || '<li class="dim">—</li>'}</ul></div>
        </div>
        <div class="ai-title">提升优先级</div>
        <ol>${(ai.upgrade_priority || []).map((s) => `<li>${esc(s)}</li>`).join('') || '<li class="dim">—</li>'}</ol>
        ${ai.target_gap ? `<div class="ai-gap">${esc(ai.target_gap)}</div>` : ''}
        <div class="hint" style="margin-top:10px">模型建议仅供参考，数值以本地评分为准。</div>
      </div>` : '';

    $('#artResult').innerHTML = `
      <div class="grid c4" style="margin-top:16px">
        <div class="card"><div class="wc-head"><span class="wc-name">综合评分</span></div><div class="big-num">${ai?.score ?? local.score ?? '—'}</div><div class="sub">本地：${local.score ?? '—'}</div></div>
        <div class="card"><div class="wc-head"><span class="wc-name">有效词条</span></div><div class="big-num">${local.rolls ?? '—'}<span class="sub">/${local.max_rolls ?? '—'}</span></div></div>
        <div class="card"><div class="wc-head"><span class="wc-name">双暴 CV</span></div><div class="big-num">${local.cv ?? '—'}</div></div>
        <div class="card"><div class="wc-head"><span class="wc-name">攻略来源</span></div><div class="big-num" style="font-size:20px">${esc((guide.role || '—').split(/[：:]/)[0].slice(0, 12))}</div><div class="sub">${esc(guide._source || '未生成')}</div></div>
      </div>

      <div class="card" style="margin-top:16px">
        <h2>分部位评分</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>部位</th><th>套装</th><th>主词条</th><th>有效词条</th><th>得分</th></tr></thead>
            <tbody>${pieceRows || '<tr><td colspan="5" class="dim" style="text-align:center;padding:20px">无数据</td></tr>'}</tbody>
          </table>
        </div>
      </div>

      ${r.error ? `<div class="card" style="margin-top:16px"><div class="error">AI 分析不可用：${esc(r.error)}</div></div>` : ''}
      ${aiBlock}
    `;

    if (r.guide) renderGuideCard(r.guide);
  }

  /* ---------------- 原学家 ---------------- */
  const LORE_TABS = [
    { id: 'ask', label: '原学家' },
    { id: 'search', label: '检索资料' },
    { id: 'bili', label: '社区观点' },
    { id: 'graph', label: '关系网' },
  ];
  let loreTab = 'ask';

  function renderMarkdown(src) {
    const esc = (s) => String(s ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    const inline = (s) => esc(s)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
    const lines = String(src ?? '').replace(/\r\n/g, '\n').split('\n');
    let html = '';
    let list = '';
    let inCode = false;
    let codeBuf = [];
    const flushList = () => { if (list) { html += `</${list}>`; list = ''; } };
    for (const raw of lines) {
      const line = raw.trim();
      if (line.startsWith('```')) {
        if (inCode) {
          html += `<pre><code>${esc(codeBuf.join('\n'))}</code></pre>`;
          codeBuf = [];
          inCode = false;
        } else {
          flushList();
          inCode = true;
        }
        continue;
      }
      if (inCode) { codeBuf.push(raw); continue; }
      if (!line) { flushList(); continue; }
      let m;
      if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
        flushList();
        const level = Math.min(4, m[1].length);
        html += `<h${level}>${inline(m[2])}</h${level}>`;
        continue;
      }
      if (/^(---|\*\*\*|___)$/.test(line)) { flushList(); html += '<hr>'; continue; }
      if ((m = line.match(/^[-*]\s+(.*)$/))) {
        if (list !== 'ul') { flushList(); list = 'ul'; html += '<ul>'; }
        html += `<li>${inline(m[1])}</li>`;
        continue;
      }
      if ((m = line.match(/^\d+[.)]\s+(.*)$/))) {
        if (list !== 'ol') { flushList(); list = 'ol'; html += '<ol>'; }
        html += `<li>${inline(m[1])}</li>`;
        continue;
      }
      if (line.startsWith('>')) { flushList(); html += `<blockquote>${inline(line.replace(/^>\s?/, ''))}</blockquote>`; continue; }
      html += `<p>${inline(line)}</p>`;
    }
    flushList();
    if (inCode) html += `<pre><code>${esc(codeBuf.join('\n'))}</code></pre>`;
    return html;
  }

  async function streamAsk(payload, onEvent) {
    const response = await fetch('/api/lore/ask/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf('\n\n')) >= 0) {
        const chunk = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const line = chunk.split('\n').find((item) => item.startsWith('data: '));
        if (!line) continue;
        try {
          onEvent(JSON.parse(line.slice(6)));
        } catch { /* ignore malformed event */ }
      }
    }
  }

  async function renderLore() {
    const stats = await api('/api/lore/stats');
    const kindOptions = Object.entries(stats.kinds || {})
      .map(([k, n]) => `<option value="${esc(k)}">${esc(k)}（${n}）</option>`)
      .join('');
    main.innerHTML = `
      <div class="page-head">
        <div><h1>原学家</h1><div class="sub">${stats.ready
          ? `${fmt(stats.total)} 条资料 · ${Object.entries(stats.kinds).map(([k, n]) => `${esc(k)} ${fmt(n)}`).join(' · ')}`
          : '资料库尚未构建，先在「数据」页更新文本'}</div></div>
      </div>

      <div class="tabs" id="loreTabs" style="margin-bottom:14px">
        ${LORE_TABS.map((t) => `<button class="tab ${loreTab === t.id ? 'active' : ''}" data-tab="${t.id}">${t.label}</button>`).join('')}
      </div>

      <div class="lore-panel ${loreTab === 'ask' ? '' : 'hidden'}" id="lorePanelAsk">
        <div class="card">
          <h2>问原学家</h2>
          <div class="hint">模型会自己决定搜什么、读哪些资料（可多轮），再基于读到的正文回答；失败时自动退回普通检索。</div>
          <div class="toolbar" style="margin-top:10px">
            <input id="loreAskInput" placeholder="例如：钟离和若陀龙王之间发生过什么？" style="flex:1 1 420px" />
            <label class="check" title="跳过规划/重排/逐句核对，几秒出答案"><input type="checkbox" id="loreQuick" ${localStorage.getItem('loreQuick') === '1' ? 'checked' : ''}/> 快速模式</label>
            <label class="check"><input type="checkbox" id="loreSmart" checked/> 模型自主检索</label>
            <label class="check"><input type="checkbox" id="loreBili" checked/> 参考 B 站观点</label>
            <button class="btn gold" id="loreAskBtn">提问</button>
            <button class="btn small" id="loreHistoryClear" title="清空多轮对话上下文">清空对话</button>
            <button class="btn small" id="loreLogBtn" title="查看调用消耗与运行日志">日志</button>
          </div>
          <div class="hint" id="loreHistoryHint"></div>
          <details class="recent" style="margin-top:8px">
            <summary class="dim small">最近问答</summary>
            <div id="loreRecentList" class="recent-list"></div>
          </details>
          <div id="loreAnswer" style="margin-top:12px"></div>
        </div>
      </div>

      <div class="lore-panel ${loreTab === 'search' ? '' : 'hidden'}" id="lorePanelSearch">
        <div class="card">
          <h2>检索资料</h2>
          <div class="toolbar">
            <input id="loreQ" placeholder="搜索文本 / 语音 / 故事 / 任务关键词" style="flex:1 1 320px" />
            <select id="loreKind">
              <option value="">全部类别</option>
              ${kindOptions}
            </select>
            <button class="btn" id="loreSearchBtn">搜索</button>
          </div>
          <div id="loreResults" style="margin-top:12px"><div class="dim small">输入关键词开始检索</div></div>
        </div>
      </div>

      <div class="lore-panel ${loreTab === 'bili' ? '' : 'hidden'}" id="lorePanelBili">
        <div class="card">
          <h2>社区观点（B 站）</h2>
          <div class="hint">搜 UP 主们的考据、推论与剧情解析；内容非官方，仅供参考。</div>
          <div class="toolbar" style="margin-top:10px">
            <input id="loreBiliQ" placeholder="例如：若陀龙王 钟离 考据" style="flex:1 1 360px" />
            <button class="btn" id="loreBiliBtn">搜 B 站</button>
          </div>
          <div id="loreBiliResults" style="margin-top:12px"></div>
        </div>
      </div>

      <div class="lore-panel ${loreTab === 'graph' ? '' : 'hidden'}" id="lorePanelGraph">
        <div class="card">
          <h2>关系网</h2>
          <div class="hint">角色们在语音里怎么评价彼此。点一个人，他说起过的人亮起；再点一个人，读他们评价彼此的原话。</div>
          <div class="ties-wrap" style="margin-top:12px">
            <div class="ties-roster" id="tiesRoster"></div>
            <canvas id="tiesCanvas"></canvas>
            <aside id="tiesPanel" class="ties-side"><div class="dim small">点击圆环上的角色开始</div></aside>
          </div>
        </div>
      </div>

      <div id="loreLogModal" class="log-modal hidden">
        <div class="log-card">
          <div class="log-head">
            <b>原学家运行日志</b>
            <button class="btn small" id="loreLogClose">关闭</button>
          </div>
          <div id="loreLogSummary" class="hint"></div>
          <div class="log-table-wrap">
            <table class="log-table">
              <thead><tr><th>时间</th><th>问题</th><th>模式</th><th>耗时</th><th>调用</th><th>输入</th><th>输出</th><th>费用</th><th>读取/搜索</th><th>备注</th></tr></thead>
              <tbody id="loreLogBody"></tbody>
            </table>
          </div>
        </div>
      </div>
    `;

    main.querySelectorAll('#loreTabs .tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        loreTab = btn.dataset.tab;
        main.querySelectorAll('#loreTabs .tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === loreTab));
        main.querySelectorAll('.lore-panel').forEach((panel) => {
          panel.classList.toggle('hidden', panel.id !== 'lorePanel' + loreTab[0].toUpperCase() + loreTab.slice(1));
        });
        if (loreTab === 'graph') loadTies();
      });
    });

    const loadTies = async () => {
      const side = $('#tiesPanel');
      try {
        const data = await api('/api/lore/ties');
        initTies(data);
      } catch (err) {
        if (side) side.innerHTML = `<div class="error">加载失败：${esc(err.message)}</div>`;
      }
    };
    if (loreTab === 'graph') loadTies();

    $('#loreBiliBtn').addEventListener('click', async () => {
      const q = $('#loreBiliQ').value.trim();
      const box = $('#loreBiliResults');
      if (!q) {
        box.innerHTML = '<div class="dim small">输入关键词后再搜</div>';
        return;
      }
      box.innerHTML = '<div class="dim small">搜索中（首次约 10 秒）…</div>';
      try {
        const params = new URLSearchParams({ q, limit: '8' });
        const result = await api('/api/lore/bili?' + params);
        const items = result.items || [];
        box.innerHTML = items.length
          ? items.map((v) => `
            <div class="lore-item">
              <div class="lore-head"><a href="${esc(v.url)}" target="_blank" rel="noreferrer">${esc(v.title)}</a></div>
              <div class="dim small">${esc(v.author)} · 播放 ${fmt(v.play)} · ${esc(v.duration)}</div>
              <div class="dim small">${esc((v.description || '').slice(0, 120))}</div>
            </div>`).join('')
          : `<div class="dim small">没有找到相关的原神剧情视频${result.warning ? '：' + esc(result.warning) : ''}</div>`;
      } catch (err) {
        box.innerHTML = `<div class="error">搜索失败：${esc(err.message)}</div>`;
      }
    });

    const RECENT_KEY = 'loreRecent';
    const loadRecent = () => {
      try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]'); } catch { return []; }
    };
    const renderRecent = () => {
      const box = $('#loreRecentList');
      if (!box) return;
      const list = loadRecent();
      box.innerHTML = list.length
        ? list.map((item, index) => `<button class="linkbtn" data-recent="${index}">${esc(item.q)}</button>`).join('')
        : '<div class="dim small">还没有问答记录</div>';
      box.querySelectorAll('[data-recent]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const listNow = loadRecent();
          const item = listNow[Number(btn.dataset.recent)];
          if (!item) return;
          $('#loreAskInput').value = item.q || '';
          if (item.result) {
            loreHistory = [];
            updateHistoryHint();
            renderLoreAnswer($('#loreAnswer'), item.result);
          }
        });
      });
    };
    const saveRecent = (questionText, result) => {
      try {
        const list = loadRecent();
        list.unshift({ q: questionText, result, ts: Date.now() });
        localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 50)));
      } catch { /* ignore quota errors */ }
      renderRecent();
    };
    let loreHistory = [];
    const updateHistoryHint = () => {
      const hint = $('#loreHistoryHint');
      if (hint) hint.textContent = loreHistory.length ? `多轮对话：已保留 ${loreHistory.length} 轮上下文` : '';
    };
    const commitLoreAnswer = (box, questionText, result) => {
      if (result && result.answer) {
        result.question = questionText;
        loreHistory.push({ question: questionText, answer: result.answer });
        if (loreHistory.length > 6) loreHistory = loreHistory.slice(-6);
        updateHistoryHint();
        saveRecent(questionText, result);
      }
      renderLoreAnswer(box, result);
    };
    const renderLoreAnswer = (box, r) => {
      const readCount = ((r.trace || []).filter((t) => t.tool === 'read_doc')).length;
      box.innerHTML = `
        <div class="md">${renderMarkdown(r.answer)}</div>
        <div class="hint" style="margin-top:6px">${readCount ? `检索：读取 ${readCount} 篇，采用 ${(r.sources || []).length} 篇` : `检索：采用 ${(r.sources || []).length} 篇`}${r.cached ? ' · 来自缓存' : ''}</div>
        <div class="hint">本次：${(r.usage && r.usage.calls) || 0} 次模型调用 · 输入 ${(r.usage && r.usage.prompt) || 0} / 输出 ${(r.usage && r.usage.completion) || 0} tokens${r.usage && r.usage.cost_cny ? ` · 约 ¥${Number(r.usage.cost_cny).toFixed(3)}` : ''}</div>
        <div class="feedback-row">
          <button class="btn small" data-vote="up">👍 有用</button>
          <button class="btn small" data-vote="down">👎 不准</button>
        </div>
        ${(r.trace || []).length ? `<div class="hint" style="margin-top:8px">检索过程：${r.trace.map((t) => t.tool === 'read_doc' ? `读取《${esc(t.title)}》` : t.tool === 'search_bili' ? `B站「${esc(t.query)}」` : `搜索「${esc(t.query)}」`).join(' → ')}</div>` : ''}
        ${r.plan && (r.plan.queries || r.plan.keywords) ? `<div class="hint" style="margin-top:8px">检索词：${esc([...(r.plan.keywords || []), ...(r.plan.queries || [])].join(' · '))}</div>` : ''}
        ${r.warning ? `<div class="hint" style="margin-top:8px">${esc(r.warning)}</div>` : ''}
        ${(r.sources || []).length ? `<div class="lore-sources"><span class="dim small">文本引用</span>
          ${r.sources.map((s, i) => `<span class="lore-src" data-id="${s.id}">[${i + 1}] ${esc(s.title)}</span>`).join('')}
        </div>` : ''}
        ${(r.bili || []).length ? `<div class="lore-sources"><span class="dim small">B 站观点（非官方）</span>
          ${r.bili.map((v, i) => `<a class="lore-src" href="${esc(v.url)}" target="_blank" rel="noreferrer">[V${i + 1}] ${esc(v.title)} · ${esc(v.author)}</a>`).join('')}
        </div>` : ''}`;
      box.querySelectorAll('.lore-src[data-id]').forEach((node) => {
        node.addEventListener('click', () => openLoreDoc(Number(node.dataset.id)));
      });
      box.querySelectorAll('[data-vote]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const vote = btn.dataset.vote;
          try {
            await api('/api/lore/feedback', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                vote,
                question: r.question || '',
                answer: r.answer || '',
                mode: r.mode || '',
                sources: (r.sources || []).length,
              }),
            });
            box.querySelectorAll('[data-vote]').forEach((item) => { item.disabled = true; });
            btn.textContent = vote === 'up' ? '已记录 👍' : '已记录 👎';
            toast('反馈已记录，可在日志弹窗查看统计');
          } catch (err) {
            toast('反馈失败：' + err.message, true);
          }
        });
      });
    };

    const renderLogs = async () => {
      const modal = $('#loreLogModal');
      const body = $('#loreLogBody');
      const summary = $('#loreLogSummary');
      if (!modal || !body) return;
      modal.classList.remove('hidden');
      summary.textContent = '加载中…';
      body.innerHTML = '';
      try {
        const data = await api('/api/lore/logs?limit=50');
        const stats = data.summary || {};
        const items = data.items || [];
        const fb = stats.feedback || { up: 0, down: 0 };
        summary.textContent = `最近 ${stats.count || 0} 次 · 合计 ¥${(stats.total_cost_cny || 0).toFixed(3)} · 今日 ${stats.today_count || 0} 次 ¥${(stats.today_cost_cny || 0).toFixed(3)} · 平均 ${Math.round((stats.avg_ms || 0) / 1000)}s · 回退 ${stats.fallback || 0} · 好评 ${fb.up || 0} / 差评 ${fb.down || 0} · 累计输入 ${stats.total_prompt || 0} / 输出 ${stats.total_completion || 0} tokens`;
        body.innerHTML = items.length ? items.map((item) => {
          const time = new Date((item.ts || 0) * 1000).toLocaleString('zh-CN');
          const cost = Number(item.cost_cny || 0);
          const mode = item.mode || '-';
          const note = [item.cached ? '缓存' : '', item.warning ? item.warning : ''].filter(Boolean).join(' / ');
          const hasUsage = item.llm_calls !== undefined && item.llm_calls !== null && item.prompt_tokens !== undefined;
          const dash = '—';
          return `<tr>
            <td>${esc(time)}</td>
            <td class="log-q" title="${esc(item.question || '')}">${esc((item.question || '').slice(0, 24))}</td>
            <td>${esc(mode)}</td>
            <td>${Math.round((item.ms || 0) / 100) / 10}s</td>
            <td>${hasUsage ? item.llm_calls : dash}</td>
            <td>${hasUsage ? item.prompt_tokens : dash}</td>
            <td>${hasUsage ? item.completion_tokens : dash}</td>
            <td>${hasUsage ? '¥' + cost.toFixed(3) : dash}</td>
            <td>${item.reads || 0}/${item.searches || 0}</td>
            <td class="log-note" title="${esc(note)}">${esc(note.slice(0, 18))}</td>
          </tr>`;
        }).join('') : '<tr><td colspan="10" class="dim small">还没有日志，先问几个问题</td></tr>';
      } catch (err) {
        summary.textContent = '加载失败：' + err.message;
      }
    };
    $('#loreLogBtn').addEventListener('click', renderLogs);
    $('#loreLogClose').addEventListener('click', () => $('#loreLogModal').classList.add('hidden'));
    $('#loreLogModal').addEventListener('click', (event) => {
      if (event.target === $('#loreLogModal')) $('#loreLogModal').classList.add('hidden');
    });

    const quickBox = $('#loreQuick');
    if (quickBox) quickBox.addEventListener('change', () => localStorage.setItem('loreQuick', quickBox.checked ? '1' : '0'));

    renderRecent();
    $('#loreHistoryClear').addEventListener('click', () => {
      loreHistory = [];
      updateHistoryHint();
      $('#loreAnswer').innerHTML = '';
    });

    $('#loreAskBtn').addEventListener('click', async (e) => {
      const q = $('#loreAskInput').value.trim();
      if (!q) return toast('先输入问题', true);
      const btn = e.currentTarget;
      const box = $('#loreAnswer');
      const quick = $('#loreQuick')?.checked;
      const payload = {
        question: q,
        include_bili: $('#loreBili').checked,
        mode: quick ? 'quick' : ($('#loreSmart').checked ? 'agent' : 'classic'),
        history: loreHistory.slice(-3),
      };
      btn.disabled = true;
      btn.textContent = '思考中…';
      box.innerHTML = '<div class="dim small" id="loreStreamStatus">检索资料…</div><div class="md" id="loreStreamText"></div>';
      let final = null;
      try {
        await streamAsk(payload, (event) => {
          if (event.type === 'status') {
            const status = $('#loreStreamStatus');
            if (status) status.textContent = event.text || '检索资料…';
          } else if (event.type === 'delta') {
            const live = $('#loreStreamText');
            if (live) live.textContent += event.text || '';
          } else if (event.type === 'done') {
            final = event;
          } else if (event.type === 'error') {
            toast(event.text || '生成失败', true);
          }
        });
        if (!final) {
          final = await api('/api/lore/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
        }
        commitLoreAnswer(box, q, final);
      } catch (err) {
        try {
          final = await api('/api/lore/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          commitLoreAnswer(box, q, final);
        } catch (fallbackErr) {
          box.innerHTML = `<div class="error">回答失败：${esc(fallbackErr.message)}</div>`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = '提问';
      }
    });
  }

  const REL_COLORS = {
    火: '#e06c4f', 水: '#4f9be0', 冰: '#7fd3e6', 雷: '#b07fe0',
    风: '#5fd3a6', 岩: '#d9b45f', 草: '#8fd05f', 物理: '#b9c2cf',
  };

  let tiesToken = 0;

  function initTies(data) {
    const canvas = document.getElementById('tiesCanvas');
    const side = document.getElementById('tiesPanel');
    if (!canvas || !side) return;
    tiesToken += 1;
    const ctx = canvas.getContext('2d');
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.clientWidth || 900;
    const H = 680;
    canvas.width = W * dpr;
    canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    canvas.style.height = H + 'px';

    const total = data.nodes.length;
    const innerCount = Math.ceil(total * 0.4);
    const innerRadius = Math.min(W, H) * 0.30;
    const outerRadius = Math.min(W, H) * 0.45;
    const nodes = data.nodes.map((node, i) => {
      const onInner = i < innerCount;
      const index = onInner ? i : i - innerCount;
      const count = onInner ? innerCount : total - innerCount;
      const ring = onInner ? innerRadius : outerRadius;
      const angle = -Math.PI / 2 + (index / count) * Math.PI * 2 + (onInner ? 0 : Math.PI / count);
      return { ...node, x: W / 2 + Math.cos(angle) * ring, y: H / 2 + Math.sin(angle) * ring };
    });
    const byName = new Map(nodes.map((node) => [node.name, node]));
    const roster = document.getElementById('tiesRoster');
    const avatars = new Map();
    nodes.forEach((node) => {
      if (!node.avatar) return;
      const img = new Image();
      img.src = node.avatar;
      avatars.set(node.name, img);
    });
    const links = data.links
      .map((link) => ({ ...link, s: byName.get(link.source), t: byName.get(link.target) }))
      .filter((link) => link.s && link.t);
    const colors = { 火: '#e06c4f', 水: '#4f9be0', 冰: '#7fd3e6', 雷: '#b07fe0', 风: '#5fd3a6', 岩: '#d9b45f', 草: '#8fd05f', 物理: '#b9c2cf' };
    let selected = null;
    let second = null;
    let hover = null;

    const outgoing = (name) => links.filter((link) => link.s.name === name);

    const renderRoster = () => {
      if (!roster) return;
      roster.innerHTML = nodes
        .map((node) => `<button class="ties-roster-item ${node === selected ? 'active' : ''}" data-name="${esc(node.name)}">${node.avatar ? `<img src="${esc(node.avatar)}" alt="" loading="lazy" />` : '<span class="ties-dot"></span>'}${esc(node.name)}</button>`)
        .join('');
      roster.querySelectorAll('[data-name]').forEach((btn) => {
        btn.addEventListener('click', () => {
          selected = byName.get(btn.dataset.name) || null;
          second = null;
          renderRoster();
          renderPanel();
          draw();
        });
      });
    };

    const draw = () => {
      ctx.clearRect(0, 0, W, H);
      links.forEach((link) => {
        const lit = selected && (link.s === selected || link.t === selected);
        const lit2 = second && (link.s === second || link.t === second);
        if (!selected) {
          ctx.strokeStyle = 'rgba(150,170,200,.045)';
          ctx.lineWidth = 0.6;
        } else if (lit || lit2) {
          ctx.strokeStyle = link.s === selected ? 'rgba(230,211,163,.85)' : 'rgba(120,190,255,.65)';
          ctx.lineWidth = 1.3;
        } else {
          ctx.strokeStyle = 'rgba(150,170,200,.04)';
          ctx.lineWidth = 0.5;
        }
        ctx.beginPath();
        ctx.moveTo(link.s.x, link.s.y);
        ctx.lineTo(link.t.x, link.t.y);
        ctx.stroke();
      });
      if (selected && second) {
        ctx.strokeStyle = '#f0e6cf';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(selected.x, selected.y);
        ctx.lineTo(second.x, second.y);
        ctx.stroke();
      }
      nodes.forEach((node) => {
        const active = node === selected || node === second;
        const r = active ? 17 : 12;
        const img = avatars.get(node.name);
        ctx.save();
        ctx.beginPath();
        ctx.arc(node.x, node.y, r, 0, Math.PI * 2);
        ctx.closePath();
        ctx.clip();
        if (img && img.complete && img.naturalWidth) {
          ctx.drawImage(img, node.x - r, node.y - r, r * 2, r * 2);
        } else {
          ctx.fillStyle = colors[node.element] || '#8a94a6';
          ctx.fillRect(node.x - r, node.y - r, r * 2, r * 2);
          ctx.fillStyle = '#0b0f15';
          ctx.font = '11px system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.fillText(node.name.slice(0, 1), node.x, node.y + 4);
        }
        ctx.restore();
        ctx.beginPath();
        ctx.arc(node.x, node.y, r, 0, Math.PI * 2);
        ctx.strokeStyle = active ? '#f0e6cf' : node === hover ? '#d9b45f' : (colors[node.element] || '#8a94a6');
        ctx.lineWidth = active ? 2.4 : 1.6;
        ctx.stroke();
        if (active || node === hover) {
          ctx.fillStyle = '#f0e6cf';
          ctx.font = '11px system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.fillText(node.name, node.x, node.y - r - 5);
        }
      });
    };

    const renderPanel = async () => {
      if (!selected) {
        side.innerHTML = '<div class="dim small">点击圆环上的角色开始</div>';
        return;
      }
      if (!second) {
        const list = outgoing(selected.name);
        side.innerHTML = `
          <div class="ties-name">${esc(selected.name)}</div>
          <div class="dim small">说起过 ${list.length} 人，再点一个人对读原话</div>
          <div class="ties-list">
            ${list.map((link) => `<button class="ties-item" data-name="${esc(link.t.name)}">${esc(link.t.name)}</button>`).join('') || '<div class="dim small">没有关于其他角色的语音</div>'}
          </div>`;
        side.querySelectorAll('[data-name]').forEach((btn) => {
          btn.addEventListener('click', () => {
            const node = byName.get(btn.dataset.name);
            if (node) {
              second = node;
              renderPanel();
              draw();
            }
          });
        });
        return;
      }
      side.innerHTML = '<div class="dim small">加载原话…</div>';
      try {
        const params = new URLSearchParams({ a: selected.name, b: second.name });
        const result = await api('/api/lore/ties/pair?' + params);
        side.innerHTML = `
          <div class="ties-pair">
            <div class="ties-col">
              <div class="ties-name">${esc(selected.name)}</div>
              <div class="ties-quote">${result.ab ? '“' + esc(result.ab) + '”' : '（没有相关语音）'}</div>
            </div>
            <div class="ties-col">
              <div class="ties-name">${esc(second.name)}</div>
              <div class="ties-quote">${result.ba ? '“' + esc(result.ba) + '”' : '（没有相关语音）'}</div>
            </div>
          </div>`;
      } catch (err) {
        side.innerHTML = `<div class="error">加载失败：${esc(err.message)}</div>`;
      }
    };

    canvas.onclick = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      let hit = null;
      let best = 16;
      nodes.forEach((node) => {
        const d = Math.hypot(node.x - mx, node.y - my);
        if (d < best) { best = d; hit = node; }
      });
      if (!hit) {
        selected = null;
        second = null;
      } else if (!selected || second) {
        selected = hit;
        second = null;
      } else if (hit === selected) {
        selected = null;
        second = null;
      } else {
        second = hit;
      }
      renderRoster();
      renderPanel();
      draw();
    };

    canvas.onmousemove = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      let hit = null;
      let best = 16;
      nodes.forEach((node) => {
        const d = Math.hypot(node.x - mx, node.y - my);
        if (d < best) { best = d; hit = node; }
      });
      if (hit !== hover) {
        hover = hit;
        canvas.style.cursor = hit ? 'pointer' : 'default';
        draw();
      }
    };

    renderRoster();
    renderPanel();
    draw();
  }

  async function openLoreDoc(id) {
    try {
      const r = await api('/api/lore/doc/' + id);
      const d = r.doc;
      if (!d) return;
      $('#drawerBody').innerHTML = `
        <div class="badge">${esc(d.kind)}</div>
        <h2 style="margin:10px 0 6px">${esc(d.title)}</h2>
        ${d.character ? `<div class="dim small" style="margin-bottom:12px">${esc(d.character)}</div>` : ''}
        <div class="lore-text">${esc(d.text)}</div>`;
      $('#drawer').classList.remove('hidden');
    } catch (err) {
      toast('读取失败：' + err.message, true);
    }
  }

  /* ---------------- 抽卡 ---------------- */
  async function renderWishes() {
    const d = await api('/api/wishes/summary');
    const hasData = d.total > 0;
    main.innerHTML = `
      <div class="page-head">
        <div>
          <h1>抽卡</h1>
          <div class="sub">${hasData
            ? `${fmt(d.total)} 抽 · ${esc(d.range?.[0] || '')} ~ ${esc(d.range?.[1] || '')}${d.uid ? ' · UID ' + esc(d.uid) : ''}`
            : '导入 UIGF 格式的抽卡记录后开始统计'}</div>
        </div>
        <div style="display:flex;gap:8px">
          ${hasData ? '<button class="btn" id="wishClear">清空记录</button>' : ''}
          <button class="btn" id="wishImportBtn">导入 UIGF</button>
          <button class="btn gold" id="wishLocalBtn" title="先在游戏内打开一次「祈愿历史」页面，再点这里">从本机导入</button>
          <input type="file" id="wishFile" accept=".json,application/json" hidden />
        </div>
      </div>
      ${hasData ? renderWishBody(d) : renderWishEmpty()}
    `;

    const file = $('#wishFile');
    $('#wishImportBtn').addEventListener('click', () => file.click());
    file.addEventListener('change', () => doWishImport(file.files[0]));
    $('#wishLocalBtn').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const label = btn.textContent;
      btn.disabled = true;
      btn.textContent = '读取中…';
      try {
        const r = await api('/api/wishes/import-local', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}',
        });
        toast(`已从本机导入 ${r.added} 条（读取 ${fmt(r.fetched || 0)} 条）`);
        await renderWishes();
      } catch (err) {
        toast('导入失败：' + err.message, true);
        btn.disabled = false;
        btn.textContent = label;
      }
    });
    const clearBtn = $('#wishClear');
    if (clearBtn) {
      clearBtn.addEventListener('click', async () => {
        if (!confirm('确定清空全部抽卡记录？此操作不可撤销。')) return;
        try {
          const r = await api('/api/wishes/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
          toast(`已清空 ${r.removed} 条记录`);
          await renderWishes();
        } catch (err) {
          toast('清空失败：' + err.message, true);
        }
      });
    }
    const drop = $('#wishDrop');
    if (drop) {
      drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('hover'); });
      drop.addEventListener('dragleave', () => drop.classList.remove('hover'));
      drop.addEventListener('drop', (e) => {
        e.preventDefault();
        drop.classList.remove('hover');
        doWishImport(e.dataTransfer.files[0]);
      });
    }
  }

  function renderWishEmpty() {
    return `
      <div class="card">
        <h2>导入抽卡记录（UIGF）</h2>
        <div class="drop" id="wishDrop">把 UIGF 的 JSON 文件拖到这里，或点右上角「导入 UIGF」</div>
        <div class="hint" style="margin-top:14px">
          支持 UIGF v2 / v3 / v4（<code>hk4e[].list</code> 或 <code>list</code>）。<br/>
          也可以直接点右上角「<b>从本机导入</b>」：先在游戏里打开一次「祈愿」→「历史记录」，
          工具会从游戏日志里取祈愿链接并拉取全部记录（不读内存、不需要账号密码）。<br/>
        兼容旧版 getGachaLog 链接和新版 webview 祈愿页面（7.x）。打开「祈愿 → 历史记录」停留几秒再点即可。<br/>
          导入完全在本地，数据存在 <code>data/app.db</code>；重复导入按记录 id 自动去重。
        </div>
      </div>`;
  }

  const WISH_POOL_NAMES = { '100': '新手祈愿', '200': '常驻祈愿', '301': '角色活动', '302': '武器活动', '400': '集录祈愿' };

  function wishProbCells(map, cls = '') {
    return [10, 20, 30, 50]
      .filter((n) => map && map[String(n)] != null)
      .map((n) => `<div class="prob-cell ${cls}"><span>${n} 抽</span><b>${map[String(n)]}%</b></div>`)
      .join('');
  }

  function wishPoolCard(p) {
    const up = p.up_probability || {};
    const hasUp = Object.keys(up).length > 0;
    return `<div class="card wish-card">
      <div class="wc-head"><span class="wc-name">${esc(p.name)}</span><span class="badge">${fmt(p.total)} 抽</span></div>
      <div class="wc-pity"><b>${p.current_pity}</b><span>当前垫抽 · ${p.hard_pity} 抽硬保底</span></div>
      <div class="wc-row"><span>距软保底</span><b>${p.pity_to_soft} 抽</b></div>
      <div class="wc-row"><span>期望剩余</span><b>${p.expected_remaining} 抽</b></div>
      <div class="wc-row"><span>五星 / 平均</span><b>${p.five_count} / ${p.avg_pity ?? '—'}</b></div>
      <div class="wc-row"><span>中位数 · 欧非</span><b>${p.median_pity ?? '—'} · ${p.luck}</b></div>
      <div class="wc-guarantee">${esc(p.guarantee_text)}</div>
      <div class="wc-prob-label">出金概率</div>
      <div class="prob-row">${wishProbCells(p.probability)}</div>
      ${hasUp ? `<div class="wc-prob-label">${p.key === '302' ? '拿到 UP 武器概率' : '拿到 UP 概率'}</div><div class="prob-row">${wishProbCells(up, 'up')}</div>` : ''}
    </div>`;
  }

  function wishDistribution(p) {
    const max = Math.max(1, ...p.distribution.map((item) => item.count));
    return `<div class="dist-block">
      <div class="dim small">${esc(p.name)} 出金分布（${p.five_count} 个五星）</div>
      ${p.distribution.map((item) => `<div class="dist-row">
        <span>${item.label}</span>
        <div class="dist-track"><i style="width:${Math.round((item.count / max) * 100)}%"></i></div>
        <b>${item.count}</b>
      </div>`).join('')}
    </div>`;
  }

  function renderWishBody(d) {
    const byKey = Object.fromEntries(d.pools.map((p) => [p.key, p]));
    const predictionKeys = ['301', '302', '200', '400'];
    const prediction = predictionKeys.map((key) => (
      byKey[key]
        ? wishPoolCard(byKey[key])
        : `<div class="card wish-card empty"><div class="wc-head"><span class="wc-name">${WISH_POOL_NAMES[key]}</span><span class="badge">0 抽</span></div><div class="dim small">这个卡池还没有记录</div></div>`
    )).join('');

    const a = d.analysis || {};
    const charPool = byKey['301'];
    const weaponPool = byKey['302'];
    const last = a.last_five;
    const daysSince = last && last.ts ? Math.max(0, Math.round((Date.now() / 1000 - last.ts) / 86400)) : null;

    const fiveRows = d.five_stars.map((f) => {
      const result = (f.pool === '301' || f.pool === '302')
        ? (f.standard ? '<span class="badge red">歪</span>' : '<span class="badge gold">UP</span>')
        : '<span class="badge">常驻</span>';
      return `<tr>
        <td class="dim small">${esc((f.time || '').slice(0, 16))}</td>
        <td class="name">${esc(f.name)}</td>
        <td class="dim">${esc(f.pool_name)}</td>
        <td><b>${f.pity}</b> 抽</td>
        <td>${result}</td>
      </tr>`;
    }).join('');

    const maxMonth = Math.max(1, ...d.monthly.map((m) => m.count));
    const bars = d.monthly.map((m) => {
      const h = Math.max(4, Math.round((m.count / maxMonth) * 120));
      return `<div class="chart-col" title="${esc(m.month)} · ${m.count} 抽">
        <div class="chart-bar" style="height:${h}px"></div>
        <div class="chart-label">${esc(m.month.slice(2))}</div>
      </div>`;
    }).join('');

    const luckLines = [];
    if (charPool) {
      luckLines.push(`<div class="luck-line"><b>角色池 50/50</b>：UP ${charPool.up_count} / 歪 ${charPool.lost_count}${charPool.up_rate != null ? ` · 胜率 ${charPool.up_rate}%` : ''} · ${esc(charPool.guarantee_text)}</div>`);
    }
    if (weaponPool) {
      luckLines.push(`<div class="luck-line"><b>武器池 75/25</b>：UP ${weaponPool.up_count} / 歪 ${weaponPool.lost_count}${weaponPool.up_rate != null ? ` · 胜率 ${weaponPool.up_rate}%` : ''} · ${esc(weaponPool.guarantee_text)}</div>`);
    }

    return `
      <div class="card">
        <h2>出金预测 <span class="badge">概率估算</span></h2>
        <div class="hint">按当前垫抽和公开软保底曲线估算：角色池 74 抽起概率提升、90 抽硬保底；武器池 63 抽起、80 抽硬保底。实际以官方为准，不构成抽卡建议。</div>
        <div class="grid c4 wish-cards" style="margin-top:12px">${prediction}</div>
      </div>

      <div class="card" style="margin-top:16px">
        <h2>欧非分析</h2>
        <div class="stat-grid">
          <div class="stat"><b>${a.five_count ?? d.five_stars.length}</b><span>五星总数</span></div>
          <div class="stat"><b>${a.overall_rate ?? '—'}%</b><span>五星率（期望 1.6%）</span></div>
          <div class="stat"><b>${a.avg_pity ?? '—'}</b><span>平均出金</span></div>
          <div class="stat"><b>${a.median_pity ?? '—'}</b><span>出金中位数</span></div>
          <div class="stat"><b>${fmt(a.primogems || 0)}</b><span>折合原石（160/抽）</span></div>
          <div class="stat"><b>${a.per_day ?? '—'}</b><span>日均抽数 · ${a.days || 0} 天</span></div>
        </div>
        ${last ? `<div class="hint" style="margin-top:10px">最近五星：<b>${esc(last.name)}</b> · ${esc((last.time || '').slice(0, 16))} · ${last.pity} 抽${daysSince != null ? ` · ${daysSince} 天前` : ''}</div>` : ''}
        ${luckLines.join('')}
        <div class="hint" style="margin-top:8px">UP/歪按常驻五星名单启发式判断，新加入常驻的角色或武器可能误判；概率为估算值，未计入捕获明光、定轨等额外机制。</div>
        <div class="dist-grid">
          ${charPool ? wishDistribution(charPool) : ''}
          ${weaponPool ? wishDistribution(weaponPool) : ''}
        </div>
      </div>

      <div class="card" style="margin-top:16px">
        <h2>五星记录 <span class="badge">${fmt(d.five_stars.length)}</span></h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>时间</th><th>名称</th><th>卡池</th><th>抽数</th><th>结果</th></tr></thead>
            <tbody>${fiveRows || '<tr><td colspan="5" class="dim" style="text-align:center;padding:24px">还没有五星记录</td></tr>'}</tbody>
          </table>
        </div>
      </div>
      <div class="card" style="margin-top:16px">
        <h2>每月抽数</h2>
        <div class="chart">${bars || '<div class="muted">暂无数据</div>'}</div>
      </div>`;
  }

  async function doWishImport(file) {
    if (!file) return;
    try {
      const text = await file.text();
      const payload = JSON.parse(text);
      const r = await api('/api/wishes/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payload }),
      });
      toast(`导入成功：新增 ${r.added} 条${r.skipped ? `，去重 ${r.skipped} 条` : ''}`);
      await renderWishes();
    } catch (err) {
      toast('导入失败：' + err.message, true);
    }
  }

  /* ---------------- 状态栏 ---------------- */  async function refreshSidebar() {
    try {
      const d = await loadOverview();
      $('#gameInfo').innerHTML = `游戏 ${esc(d.game_version || '—')}<br/>成就 ${fmt(d.totals.done)} / ${fmt(d.totals.total)}`;
    } catch { /* ignore */ }
  }

  refreshSidebar();
  initPlayer();
  render();
})();
