/* 背对背讲图 Demo · 前端逻辑
   零依赖、无构建；所有图表用内联 SVG 现场绘制。
   隔离边界：目标数列只用于左栏画图；揭晓前页面不显示目标槽位/标签，
   右栏候选卡也不会根据 speaker_target 被标记。 */
'use strict';

(function () {
  const SLOTS = ['甲', '乙'];
  const MAX_TEXT = 800;

  const MODE_LABELS = {
    online: '在线模型',
    local: '本地规则（离线兜底）',
    manual: '手动选关系',
  };

  const MODE_HINTS = {
    online: '当前由在线模型抽取关系；请求正文只含讲稿与固定抽取说明',
    local: '未配置在线模型，使用本地规则兜底（不联网）',
    manual: '讲者手动勾选关系，不调用模型',
  };

  const STATUS_INFO = {
    ambiguous: { short: '多解', tag: '还留下 2 张', cls: 'is-ambiguous' },
    unique: { short: '唯一', tag: '只剩 1 张', cls: 'is-unique' },
    zero: { short: '零匹配', tag: '零匹配', cls: 'is-zero' },
    unparsed: { short: '待澄清', tag: '无法判断', cls: 'is-unparsed' },
  };

  const STATUS_DESCS = {
    ambiguous: '搭档还没能排除任何一张，需要一句能区分两张图的关系。',
    unique: '两张候选图只剩一张，搭档已经能锁定。',
    zero: '两张候选图都被排除，搭档没有图可以留下。',
    unparsed: '这句话里没有可核对的关系，两张图都先保留为待判断。',
  };

  const OUTCOME_META = {
    unique_target: { cls: 'reveal-good' },
    ambiguous: { cls: 'reveal-warn' },
    wrong_target: { cls: 'reveal-bad' },
    zero: { cls: 'reveal-bad' },
  };

  const state = {
    health: null,
    demoMeta: null,
    round: null,
    target: null,
    analysis: null,
    history: [],
    revealed: null,
    followupLeft: 1,
    followupUsed: false,
    mode: 'auto',
    autoBadgeMode: 'local',
    fallback: null,
    busy: false,
    manualSelected: new Map(),
    demoStep: null,
    autodemoActive: false,
    errorTimer: null,
  };

  // ---------------------------------------------------------------- //
  // 小工具
  // ---------------------------------------------------------------- //

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => {
      switch (ch) {
        case '&': return '&amp;';
        case '<': return '&lt;';
        case '>': return '&gt;';
        case '"': return '&quot;';
        default: return '&#39;';
      }
    });
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function sortSlots(list) {
    const arr = Array.isArray(list) ? list.map(String) : [];
    const known = SLOTS.filter((slot) => arr.includes(slot));
    const unknown = arr.filter((slot) => !SLOTS.includes(slot));
    return known.concat(unknown);
  }

  function unionWeeks(arrays) {
    const set = new Set();
    (arrays || []).forEach((arr) => {
      (arr || []).forEach((week) => {
        const num = Number(week);
        if (Number.isFinite(num)) set.add(num);
      });
    });
    return Array.from(set).sort((a, b) => a - b);
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function debounce(fn, wait) {
    let timer = null;
    return function debounced() {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fn();
      }, wait);
    };
  }

  class ApiError extends Error {
    constructor(message, code, status) {
      super(message);
      this.name = 'ApiError';
      this.code = code;
      this.status = status;
    }
  }

  async function api(path, options = {}) {
    const method = options.method || 'GET';
    const init = { method, credentials: 'same-origin', headers: {} };
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (err) {
      throw new ApiError('无法连接服务，请确认 python3 app.py 已启动', null, 0);
    }
    let data = null;
    try {
      data = await response.json();
    } catch (err) {
      data = null;
    }
    if (!response.ok) {
      const message = (data && (data.error || data.code)) || ('请求失败（HTTP ' + response.status + '）');
      throw new ApiError(message, data && data.code, response.status);
    }
    return data;
  }

  // ---------------------------------------------------------------- //
  // 错误提示
  // ---------------------------------------------------------------- //

  function showError(message) {
    const bar = $('errorBar');
    const text = $('errorText');
    if (!bar || !text) return;
    text.textContent = message;
    bar.hidden = false;
    if (state.errorTimer) clearTimeout(state.errorTimer);
    state.errorTimer = setTimeout(() => {
      state.errorTimer = null;
      bar.hidden = true;
    }, 9000);
  }

  function hideError() {
    const bar = $('errorBar');
    if (bar) bar.hidden = true;
    if (state.errorTimer) {
      clearTimeout(state.errorTimer);
      state.errorTimer = null;
    }
  }

  // ---------------------------------------------------------------- //
  // 加载与开局
  // ---------------------------------------------------------------- //

  async function init() {
    bindEvents();

    const params = new URLSearchParams(window.location.search);
    const autodemoKinds = ['ambiguous', 'distinguish', 'contradict', 'reveal'];
    const requested = params.get('autodemo');
    state.autodemoKind = autodemoKinds.includes(requested) ? requested : null;

    await Promise.allSettled([loadHealth(), loadDemoMeta()]);
    renderModeBadge();
    renderSetTabs();
    renderDemoSteps();

    if (state.autodemoKind) {
      state.autodemoActive = true;
      try {
        await runAutodemo(state.autodemoKind);
      } catch (err) {
        showError('自动演示失败：' + (err && err.message ? err.message : String(err)));
      }
      state.autodemoActive = false;
    } else {
      await startRound(null);
    }
  }

  async function loadHealth() {
    try {
      const data = await api('/api/health');
      if (!data || typeof data !== 'object') return;
      state.health = data;
      if (data.model && data.model.configured) state.autoBadgeMode = 'online';
    } catch (err) {
      // 健康检查失败不阻塞开局；模式徽标先显示本地规则。
    }
  }

  async function loadDemoMeta() {
    try {
      const data = await api('/api/demo');
      if (data && Array.isArray(data.steps)) state.demoMeta = data;
    } catch (err) {
      state.demoMeta = null;
    }
  }

  async function startRound(setId) {
    if (state.busy) return false;
    setBusy(true);
    try {
      const payload = {};
      if (setId) payload.set_id = setId;
      const data = await api('/api/round', { method: 'POST', body: payload });
      applyRound(data);
      return true;
    } catch (err) {
      showError('开局失败：' + err.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function startDemoRound() {
    if (state.busy) return false;
    setBusy(true);
    try {
      const data = await api('/api/demo/round', { method: 'POST', body: {} });
      applyRound(data);
      return true;
    } catch (err) {
      showError('演示开局失败：' + err.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function applyRound(data) {
    if (!data || typeof data !== 'object') return;
    state.round = data;
    state.target = data.speaker_target && data.speaker_target.series
      ? { series: data.speaker_target.series }
      : null;
    state.analysis = null;
    state.history = [];
    state.revealed = null;
    state.followupLeft = typeof data.followup_left === 'number' ? data.followup_left : 1;
    state.followupUsed = false;
    state.mode = 'auto';
    state.fallback = null;
    state.manualSelected.clear();
    state.demoStep = null;
    const input = $('scriptInput');
    if (input) input.value = '';
    renderAll();
  }

  function setBusy(busy) {
    state.busy = !!busy;
    document.body.classList.toggle('is-busy', state.busy);
    const bar = $('listeningBar');
    if (bar) bar.hidden = !state.busy;
    renderControls();
  }

  // ---------------------------------------------------------------- //
  // 整页渲染
  // ---------------------------------------------------------------- //

  function renderAll() {
    renderSetTabs();
    renderRoundMeta();
    renderTargetChart();
    renderPartner();
    renderManualPanel();
    renderModeBadge();
    renderFallback();
    renderControls();
    renderCharCount();
    renderDemoSteps();
  }

  function renderSetTabs() {
    const host = $('setTabs');
    if (!host) return;
    const sets = state.health && Array.isArray(state.health.sets) ? state.health.sets : [];
    if (!sets.length) {
      host.innerHTML = '<button type="button" class="set-tab is-active" disabled>第 1 套</button>';
      return;
    }
    const activeId = state.round ? state.round.set_id : null;
    host.innerHTML = sets
      .map((set) => {
        const active = set.id === activeId;
        return (
          '<button type="button" class="set-tab' + (active ? ' is-active' : '') + '"' +
          ' data-set-id="' + esc(set.id) + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
          '第 ' + esc(set.index) + ' 套</button>'
        );
      })
      .join('');
  }

  function renderRoundMeta() {
    const host = $('roundMeta');
    if (!host) return;
    const round = state.round;
    if (!round) {
      host.innerHTML = '';
      return;
    }
    const chips = [];
    if (round.demo) chips.push('<span class="meta-chip is-demo">演示模式 · 固定目标</span>');
    chips.push('<span class="meta-chip">第 ' + esc(round.set_index) + ' 套</span>');
    chips.push('<span class="meta-chip">' + esc((round.weeks || []).length) + ' 个周次</span>');
    chips.push('<span class="meta-chip">纵轴 0–' + esc(round.y_max) + ' ' + esc(round.unit || '') + '</span>');
    host.innerHTML = chips.join('');
  }

  function renderModeBadge() {
    const badge = $('modeBadge');
    const text = $('modeBadgeText');
    if (!badge || !text) return;
    let mode = state.mode === 'manual' ? 'manual' : state.autoBadgeMode;
    if (mode !== 'manual' && state.analysis && state.analysis.mode_used) {
      mode = state.analysis.mode_used;
    }
    badge.dataset.mode = mode;
    badge.title = MODE_HINTS[mode] || '当前关系抽取来源';
    text.textContent = MODE_LABELS[mode] || mode;

    const autoBtn = $('modeAutoBtn');
    const manualBtn = $('modeManualBtn');
    if (autoBtn) {
      autoBtn.classList.toggle('is-active', state.mode === 'auto');
      autoBtn.setAttribute('aria-pressed', state.mode === 'auto' ? 'true' : 'false');
    }
    if (manualBtn) {
      manualBtn.classList.toggle('is-active', state.mode === 'manual');
      manualBtn.setAttribute('aria-pressed', state.mode === 'manual' ? 'true' : 'false');
    }
  }

  function renderFallback() {
    const bar = $('fallbackBar');
    if (!bar) return;
    if (!state.fallback) {
      bar.hidden = true;
      bar.innerHTML = '';
      return;
    }
    bar.hidden = false;
    bar.className = 'banner banner-warning';
    bar.innerHTML =
      '<span class="banner-icon" aria-hidden="true">!</span>' +
      '<span class="banner-text"><strong>已发生模式兜底。</strong>' +
      esc(state.fallback) + '。本次结果由「' + esc(MODE_LABELS.local) + '」生成，不冒充在线结果。</span>';
  }

  function renderControls() {
    const busy = state.busy;
    const revealed = !!state.revealed;
    const manual = state.mode === 'manual';
    const hasAnalysis = state.history.length > 0;

    const submit = $('submitBtn');
    if (submit) {
      submit.disabled = busy || revealed || manual;
      submit.textContent = busy ? '搭档正在听…' : '交给搭档';
    }

    const resubmit = $('resubmitBtn');
    if (resubmit) resubmit.disabled = busy || revealed || manual || !hasAnalysis;

    const reveal = $('revealBtn');
    if (reveal) {
      reveal.disabled = busy || revealed || !hasAnalysis;
      reveal.textContent = revealed ? '已揭晓' : '揭晓目标';
    }

    const input = $('scriptInput');
    if (input) input.disabled = revealed;

    ['newRoundBtn', 'shuffleBtn', 'demoStartBtn'].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = busy;
    });

    ['modeAutoBtn', 'modeManualBtn'].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = busy || revealed;
    });

    document.querySelectorAll('#setTabs .set-tab').forEach((btn) => {
      btn.disabled = busy || !state.health;
    });

    document.querySelectorAll('#demoSteps [data-demo-step]').forEach((btn) => {
      btn.disabled = busy;
    });

    const applyBtn = $('manualApplyBtn');
    if (applyBtn) applyBtn.disabled = busy || revealed || state.manualSelected.size === 0;
    const clearBtn = $('manualClearBtn');
    if (clearBtn) clearBtn.disabled = busy || state.manualSelected.size === 0;
  }

  function renderCharCount() {
    const input = $('scriptInput');
    const host = $('charCount');
    if (!input || !host) return;
    const len = input.value.length;
    host.textContent = len + ' / ' + MAX_TEXT;
    host.style.color = len > MAX_TEXT * 0.94 ? '#b45309' : '';
  }

  // ---------------------------------------------------------------- //
  // 左栏：目标图
  // ---------------------------------------------------------------- //

  function renderTargetChart() {
    const round = state.round;
    const title = $('targetChartTitle');
    const sub = $('targetChartSub');
    const legend = $('targetLegend');
    const holder = $('targetChart');
    if (!holder) return;

    if (round) {
      if (title) title.textContent = round.title || '每周完成练习数（道）';
      if (sub) {
        let text = '第 ' + (round.set_index || 1) + ' 套 · ' + ((round.weeks || []).length) + ' 个周次';
        if (state.revealed) {
          text += ' · 已揭晓：' + state.revealed.target_slot + '「' + state.revealed.target_label + '」';
        }
        sub.textContent = text;
      }
      if (legend) legend.innerHTML = legendMarkup();
    }

    if (state.target && state.target.series) {
      paintChart(holder, state.target.series, { compact: false });
    } else if (round) {
      holder.innerHTML =
        '<div class="chart-unavailable">本轮目标图数据未下发。<br>' +
        '请确认服务端 /api/round 响应带 speaker_target.series。</div>';
    } else {
      holder.innerHTML = '<div class="chart-unavailable">正在开局…</div>';
    }
  }

  // ---------------------------------------------------------------- //
  // 折线图（内联 SVG）
  // ---------------------------------------------------------------- //

  function legendMarkup() {
    return (
      '<span class="legend-item"><svg class="legend-swatch swatch-a" viewBox="0 0 26 10" aria-hidden="true">' +
      '<line x1="1" y1="5" x2="25" y2="5"/><circle cx="13" cy="5" r="3"/></svg>A 组</span>' +
      '<span class="legend-item"><svg class="legend-swatch swatch-b" viewBox="0 0 26 10" aria-hidden="true">' +
      '<line x1="1" y1="5" x2="25" y2="5"/><rect x="10.5" y="2.5" width="5" height="5"/></svg>B 组</span>'
    );
  }

  function paintChart(holder, series, options) {
    if (!holder || !series || !state.round) return;
    const opts = options || {};
    const width = Math.max(260, Math.round(holder.clientWidth || 520));
    const compact = !!opts.compact;
    const height = Math.round(clamp(width * (compact ? 0.46 : 0.5), compact ? 168 : 200, compact ? 300 : 336));
    holder.innerHTML = chartSVG(series, {
      width: width,
      height: height,
      weeks: state.round.weeks || [],
      yMax: Number(state.round.y_max) || 14,
      supportWeeks: opts.supportWeeks || [],
      excludeWeeks: opts.excludeWeeks || [],
    });
  }

  function chartSVG(series, cfg) {
    const width = cfg.width;
    const height = cfg.height;
    const weeks = cfg.weeks;
    const yMax = cfg.yMax;
    const padL = 36;
    const padR = 16;
    const padT = 16;
    const padB = 32;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const count = weeks.length || 5;
    const xAt = (index) => padL + (count <= 1 ? plotW / 2 : (plotW * index) / (count - 1));
    const yAt = (value) => padT + plotH * (1 - value / yMax);
    const weekLabel = (week) => String(week || '').replace(/\s+/g, '');

    const support = new Set((cfg.supportWeeks || []).map(Number));
    const exclude = new Set((cfg.excludeWeeks || []).map(Number));
    const bandW = Math.min(64, (plotW / Math.max(count - 1, 1)) * 0.56);

    const parts = [];
    parts.push(
      '<svg class="chart-svg" viewBox="0 0 ' + width + ' ' + height + '" width="' + width + '" height="' + height +
      '" style="max-width:100%;height:auto" role="img" aria-label="每周完成练习数折线图">'
    );
    parts.push('<title>每周完成练习数折线图：A 组深蓝实线圆点，B 组灰蓝虚线方点</title>');

    support.forEach((week) => {
      const index = week - 1;
      if (index < 0 || index >= count) return;
      parts.push(
        '<rect class="band-support" x="' + (xAt(index) - bandW / 2) + '" y="' + padT +
        '" width="' + bandW + '" height="' + plotH + '" rx="5"/>'
      );
    });
    exclude.forEach((week) => {
      const index = week - 1;
      if (index < 0 || index >= count) return;
      parts.push(
        '<rect class="band-exclude" x="' + (xAt(index) - bandW / 2) + '" y="' + padT +
        '" width="' + bandW + '" height="' + plotH + '" rx="5"/>'
      );
    });

    for (let value = 0; value <= yMax; value += 2) {
      const y = yAt(value);
      parts.push(
        '<line class="grid-line" x1="' + padL + '" y1="' + y + '" x2="' + (width - padR) + '" y2="' + y + '"/>'
      );
      parts.push(
        '<text class="axis-label" x="' + (padL - 8) + '" y="' + (y + 3.5) + '" text-anchor="end">' + value + '</text>'
      );
    }

    parts.push(
      '<line class="axis-line" x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (width - padR) +
      '" y2="' + (padT + plotH) + '"/>'
    );

    weeks.forEach((week, index) => {
      parts.push(
        '<text class="week-label" x="' + xAt(index) + '" y="' + (height - 10) + '" text-anchor="middle">' +
        esc(weekLabel(week)) + '</text>'
      );
    });

    ['A', 'B'].forEach((group) => {
      const values = Array.isArray(series[group]) ? series[group] : [];
      const points = values.slice(0, count).map((value, index) => xAt(index) + ',' + yAt(Number(value) || 0));
      parts.push(
        '<polyline class="' + (group === 'A' ? 'line-a' : 'line-b') + '" points="' + points.join(' ') + '"/>'
      );
    });

    ['A', 'B'].forEach((group) => {
      const values = Array.isArray(series[group]) ? series[group] : [];
      values.slice(0, count).forEach((raw, index) => {
        const value = Number(raw) || 0;
        const x = xAt(index);
        const y = yAt(value);
        const week = index + 1;
        let hlClass = '';
        if (support.has(week)) hlClass = ' dot-hl-support';
        else if (exclude.has(week)) hlClass = ' dot-hl-exclude';
        if (group === 'A') {
          const radius = hlClass ? 5.2 : 3.4;
          parts.push(
            '<circle class="' + (hlClass ? 'dot-hl' + hlClass : 'dot-a') + '" cx="' + x + '" cy="' + y +
            '" r="' + radius + '"/>'
          );
        } else {
          const size = hlClass ? 8.4 : 5.8;
          parts.push(
            '<rect class="' + (hlClass ? 'dot-hl' + hlClass : 'dot-b') + '" x="' + (x - size / 2) +
            '" y="' + (y - size / 2) + '" width="' + size + '" height="' + size + '" rx="1"/>'
          );
        }
      });
    });

    parts.push('</svg>');
    return parts.join('');
  }

  // ---------------------------------------------------------------- //
  // 右栏：空状态 / 分析结果 / 揭晓
  // ---------------------------------------------------------------- //

  function renderPartner() {
    const host = $('partnerContent');
    if (!host) return;

    if (!state.round) {
      host.innerHTML = '<div class="empty-state"><p class="empty-loading">正在连接服务…</p></div>';
      return;
    }

    if (state.revealed) {
      host.innerHTML = revealMarkup(state.revealed);
      paintRevealChart();
      paintCandidateCharts();
      return;
    }

    if (!state.analysis) {
      host.innerHTML = emptyStateMarkup();
      return;
    }

    host.innerHTML = analysisMarkup(state.analysis);
    paintCandidateCharts();
  }

  function emptyStateMarkup() {
    return (
      '<div class="empty-state">' +
      emptyArtMarkup() +
      '<h3>搭档在另一侧</h3>' +
      '<p>搭档只听到你的文字，看不到这张图。</p>' +
      '<p class="empty-sub">在左侧写下讲稿，点「交给搭档」：ta 会复述听到的关系，' +
      '保留所有仍然成立的候选图，并指出支持或排除它的周次。</p>' +
      '<div class="empty-points">' +
      '<span class="empty-point">先说两张图共有的走势</span>' +
      '<span class="empty-point">再补能区分它们的时间、幅度或峰值细节</span>' +
      '</div>' +
      '<div class="empty-outcomes" aria-label="搭档可能给出的三种结果">' +
      '<span class="empty-outcome is-ambiguous">还留下 2 张</span>' +
      '<span class="empty-outcome is-unique">只剩 1 张</span>' +
      '<span class="empty-outcome is-zero">零匹配</span>' +
      '</div>' +
      '<p class="empty-outcome-note">搭档每听一版，都会给出其中一种结果。</p>' +
      '</div>'
    );
  }

  function emptyArtMarkup() {
    return (
      '<svg class="empty-art" viewBox="0 0 320 148" role="img" aria-label="左栏讲者看目标图，右栏搭档只读到文字">' +
      '<rect x="12" y="22" width="124" height="104" rx="12" fill="#fff" stroke="#d9e2ec"/>' +
      '<text x="74" y="43" text-anchor="middle" font-size="11" font-weight="700" fill="#627d98">讲者 · 目标图</text>' +
      '<path d="M28 104 L52 84 L76 92 L100 68 L120 58" fill="none" stroke="#243b53" stroke-width="2.4" ' +
      'stroke-linecap="round" stroke-linejoin="round"/>' +
      '<path d="M28 112 L52 106 L76 110 L100 94 L120 88" fill="none" stroke="#8b9bb4" stroke-width="2.4" ' +
      'stroke-dasharray="6 4" stroke-linecap="round"/>' +
      '<circle cx="76" cy="92" r="3" fill="#243b53"/>' +
      '<rect x="184" y="22" width="124" height="104" rx="12" fill="#fff" stroke="#c6d3e1" stroke-dasharray="5 4"/>' +
      '<text x="246" y="43" text-anchor="middle" font-size="11" font-weight="700" fill="#829ab1">搭档 · 只读文字</text>' +
      '<rect x="198" y="58" width="96" height="18" rx="9" fill="#eef4fb"/>' +
      '<rect x="198" y="82" width="78" height="18" rx="9" fill="#eef4fb"/>' +
      '<rect x="198" y="106" width="88" height="18" rx="9" fill="#eef4fb"/>' +
      '<line x1="160" y1="14" x2="160" y2="134" stroke="#c3cfdd" stroke-width="2" stroke-dasharray="4 5"/>' +
      '<circle cx="160" cy="14" r="3" fill="#c3cfdd"/>' +
      '</svg>'
    );
  }

  function analysisMarkup(analysis, options) {
    const opts = options || {};
    const parts = [];
    parts.push(heardMarkup(analysis));
    parts.push(statusMarkup(analysis, opts));
    parts.push(candidatesMarkup(analysis));
    if (analysis.status === 'zero') parts.push(zeroMarkup(analysis));
    if (analysis.status === 'unparsed') parts.push(unparsedMarkup(analysis));
    if (!opts.hideAsk && analysis.ask && state.followupLeft > 0) parts.push(askMarkup(analysis));
    return parts.join('');
  }

  function heardMarkup(analysis) {
    const facts = Array.isArray(analysis.facts) ? analysis.facts : [];
    const unsupported = Array.isArray(analysis.unsupported) ? analysis.unsupported : [];
    const chips = facts
      .map((fact) => {
        return (
          '<div class="heard-chip">' +
          '<span class="heard-main">' + esc(fact.text) + '</span>' +
          (fact.quote ? '<span class="heard-quote">「' + esc(fact.quote) + '」</span>' : '') +
          '</div>'
        );
      })
      .join('');
    return (
      '<section class="subcard heard-card">' +
      '<div class="section-head"><h3>我听到的是</h3>' +
      '<span class="count-badge">' + facts.length + ' 条关系</span></div>' +
      '<div class="chip-list">' + (chips || '<div class="heard-empty">没有抽到可核对的关系</div>') + '</div>' +
      (unsupported.length
        ? '<div class="unsupported"><span class="unsupported-label">没听懂 / 无法判断</span>' +
          unsupported.map((item) => '<span class="unsupported-item">' + esc(item) + '</span>').join('') +
          '</div>'
        : '') +
      '</section>'
    );
  }

  function statusInfo(analysis) {
    const meta = STATUS_INFO[analysis.status] || STATUS_INFO.unparsed;
    const remaining = Array.isArray(analysis.remaining) ? analysis.remaining.slice() : [];
    let tag = meta.tag;
    if (analysis.status === 'ambiguous') tag = '还留下 ' + remaining.length + ' 张';
    return { meta: meta, remaining: remaining, tag: tag };
  }

  function statusMarkup(analysis, options) {
    const opts = options || {};
    const info = statusInfo(analysis);
    const meta = info.meta;
    const remaining = sortSlots(info.remaining);
    const remainingHtml = remaining.length
      ? remaining.map((slot) => '<span class="slot-mini">' + esc(slot) + '</span>').join('')
      : '<span class="zero-text">没有图留下</span>';
    const modeLabel = analysis.mode_label || MODE_LABELS[analysis.mode_used] || '';
    return (
      '<section class="status-bar ' + meta.cls + '">' +
      '<div class="status-main">' +
      '<span class="status-pill">' + esc(info.tag) + '</span>' +
      '<span class="status-desc">' + esc(STATUS_DESCS[analysis.status] || '') + '</span>' +
      '</div>' +
      '<span class="status-meta">第 ' + esc(analysis.analysis_index) + ' 次分析 · ' + esc(modeLabel) + '</span>' +
      '</section>' +
      '<p class="status-remaining">搭档留下：' + remainingHtml + '</p>' +
      (opts.hideTrail ? '' : trailMarkup()) +
      (analysis.status !== 'unparsed' ? suggestionsMarkup(analysis) : '')
    );
  }

  function trailMarkup() {
    if (state.history.length < 2) return '';
    const items = state.history
      .map((entry) => {
        const info = STATUS_INFO[entry.status] || STATUS_INFO.unparsed;
        const count = Array.isArray(entry.remaining) ? entry.remaining.length : 0;
        const suffix = entry.status === 'zero' ? '' : '（' + count + ' 张）';
        return (
          '<li class="trail-item ' + info.cls + '"><span class="trail-dot"></span>' +
          '第 ' + esc(entry.n) + ' 次 · ' + esc(info.short) + suffix + '</li>'
        );
      })
      .join('');
    return '<div class="trail"><span class="trail-label">分析轨迹</span><ol class="trail-list">' + items + '</ol></div>';
  }

  function suggestionsMarkup(analysis) {
    const items = Array.isArray(analysis.suggestions) ? analysis.suggestions : [];
    if (!items.length) return '';
    const text = items.map((item) => String(item).replace(/[；;]\s*$/, '')).join(' ');
    return '<p class="status-suggestion">下一步：' + esc(text) + '</p>';
  }

  function candidatesMarkup(analysis) {
    const candidates = Array.isArray(analysis.candidates) ? analysis.candidates : [];
    const remaining = Array.isArray(analysis.remaining) ? analysis.remaining : [];
    return (
      '<div class="candidates-head"><h3>候选图</h3>' +
      '<span>搭档留下 ' + remaining.length + ' 张 · 证据周次已在图上高亮</span></div>' +
      candidates.map((candidate) => candidateMarkup(candidate)).join('')
    );
  }

  function candidateMarkup(candidate) {
    const holds = candidate.holds;
    const stateCls = holds === null ? 'is-unknown' : holds ? 'is-holds' : 'is-excluded';
    const badge = holds === null ? '待判断' : holds ? '仍成立' : '已排除';
    const supports = Array.isArray(candidate.supports) ? candidate.supports : [];
    const excludes = Array.isArray(candidate.excludes) ? candidate.excludes : [];
    const supportWeeks = unionWeeks(supports.map((item) => item.weeks));
    const excludeWeeks = unionWeeks(excludes.map((item) => item.weeks));

    let evidence = '';
    if (holds === null) {
      evidence += '<p class="evidence-empty">这句话还无法核对，这张图先不判断。</p>';
    }
    if (supports.length) evidence += evidenceBlock('支持它的关系', supports, 'support');
    if (excludes.length) evidence += evidenceBlock('排除它的关系', excludes, 'exclude');
    if (holds === true && !supports.length) evidence += '<p class="evidence-empty">没有单独支持它的关系。</p>';

    return (
      '<article class="candidate-card ' + stateCls + '" data-slot="' + esc(candidate.slot) + '">' +
      '<header class="candidate-head">' +
      '<div class="candidate-id"><span class="slot-badge">' + esc(candidate.slot) + '</span>' +
      '<span class="candidate-name">候选图 ' + esc(candidate.slot) + '</span></div>' +
      '<span class="candidate-state ' + stateCls + '">' + badge + '</span>' +
      '</header>' +
      '<div class="candidate-chart-head">' +
      '<span class="candidate-chart-title">' + esc((state.round && state.round.title) || '每周完成练习数（道）') + '</span>' +
      '<span class="candidate-chart-legend">' + legendMarkup() + '</span>' +
      '</div>' +
      '<div class="candidate-chart" data-chart-slot="' + esc(candidate.slot) + '"' +
      ' data-support-weeks="' + supportWeeks.join(',') + '"' +
      ' data-exclude-weeks="' + excludeWeeks.join(',') + '"' +
      ' role="img" aria-label="候选图 ' + esc(candidate.slot) + ' 的折线图"></div>' +
      '<div class="candidate-evidence">' + evidence + '</div>' +
      '</article>'
    );
  }

  function evidenceBlock(title, items, kind) {
    const label = kind === 'support' ? '✓' : '✗';
    const list = items
      .map((item) => {
        const weeks = Array.isArray(item.weeks) ? item.weeks : [];
        return (
          '<li class="evidence-item">' +
          '<div class="ev-head"><span class="ev-text">' + esc(item.text) + '</span>' +
          (weeks.length
            ? '<span class="week-chips">' +
              weeks.map((week) => '<span class="week-chip">第 ' + esc(week) + ' 周</span>').join('') +
              '</span>'
            : '') +
          '</div>' +
          (item.readings ? '<p class="ev-readings">读数：' + esc(item.readings) + '</p>' : '') +
          (item.why ? '<p class="ev-why">' + esc(item.why) + '</p>' : '') +
          '</li>'
        );
      })
      .join('');
    return (
      '<div class="evidence-block evidence-' + kind + '">' +
      '<h4><span class="evidence-icon">' + label + '</span>' + esc(title) + '</h4>' +
      '<ul class="evidence-list">' + list + '</ul>' +
      '</div>'
    );
  }

  function zeroMarkup(analysis) {
    const zero = analysis.zero_reason;
    if (!zero) return '';
    const facts = Array.isArray(zero.facts) ? zero.facts : [];
    const failLines = uniqueFailLines(analysis);
    return (
      '<section class="subcard zero-card">' +
      '<div class="alert-title"><span class="alert-icon">×</span>零匹配 · 两张候选图都不成立</div>' +
      '<p class="alert-summary">' + esc(zero.summary || '') + '</p>' +
      '<div class="zero-facts">' +
      facts
        .map((fact) => {
          return (
            '<div class="zero-fact">' +
            '<p class="zero-fact-text">' + esc(fact.text) + '</p>' +
            (fact.quote ? '<p class="zero-fact-quote">原话：「' + esc(fact.quote) + '」</p>' : '') +
            '</div>'
          );
        })
        .join('') +
      '</div>' +
      (failLines.length
        ? '<div class="zero-fails">' +
          failLines.map((line) => '<p class="zero-fail">' + esc(line) + '</p>').join('') +
          '</div>'
        : '') +
      (zero.hint ? '<p class="alert-hint">' + esc(zero.hint) + '</p>' : '') +
      '</section>'
    );
  }

  function uniqueFailLines(analysis) {
    const lines = [];
    const candidates = Array.isArray(analysis.candidates) ? analysis.candidates : [];
    candidates.forEach((candidate) => {
      (candidate.excludes || []).forEach((item) => {
        const why = item && item.why ? String(item.why) : '';
        if (why && !lines.includes(why)) lines.push(why);
      });
    });
    return lines;
  }

  function unparsedMarkup(analysis) {
    const unsupported = Array.isArray(analysis.unsupported) ? analysis.unsupported : [];
    const suggestions = Array.isArray(analysis.suggestions) ? analysis.suggestions : [];
    return (
      '<section class="subcard unparsed-card">' +
      '<div class="alert-title"><span class="alert-icon">?</span>这句话还无法判断</div>' +
      '<p class="alert-summary">搭档没有从这句话里抽到能核对的关系，两张候选图都保留为「待判断」。</p>' +
      (unsupported.length
        ? '<div class="unparsed-list">' +
          unsupported.map((item) => '<span class="unparsed-item">' + esc(item) + '</span>').join('') +
          '</div>'
        : '') +
      (suggestions.length
        ? '<div class="suggestions">' +
          suggestions.map((item) => '<p class="suggestion-item">' + esc(item) + '</p>').join('') +
          '</div>'
        : '') +
      '<div class="alert-actions">' +
      '<button type="button" class="secondary-btn secondary-btn-sm" data-action="focus-script">去改稿</button>' +
      '<button type="button" class="secondary-btn secondary-btn-sm" data-action="switch-manual">切到手动选关系</button>' +
      '</div>' +
      '</section>'
    );
  }

  function askMarkup(analysis) {
    const ask = analysis.ask;
    if (!ask || !Array.isArray(ask.options) || !ask.options.length) return '';
    const options = ask.options
      .map((option, index) => {
        return (
          '<button type="button" class="ask-option" data-ask-index="' + index + '">' +
          '<span class="ask-option-label">' + esc(option.label) + '</span>' +
          '<span class="ask-option-sentence">' + esc(option.sentence) + '</span>' +
          '</button>'
        );
      })
      .join('');
    return (
      '<section class="subcard ask-card">' +
      '<div class="section-head"><h3>搭档的追问</h3>' +
      '<span class="count-badge count-badge-amber">每局仅一次</span></div>' +
      '<p class="ask-question">' + esc(ask.question) + '</p>' +
      (ask.basis ? '<p class="ask-basis">' + esc(ask.basis) + '</p>' : '') +
      '<div class="ask-options">' + options + '</div>' +
      '<form class="ask-free" data-form="ask-free">' +
      '<input type="text" maxlength="300" placeholder="也可以自己补一句能区分两张图的话" ' +
      'aria-label="自由补充一句" autocomplete="off" />' +
      '<button type="submit" class="secondary-btn secondary-btn-sm">补上这句</button>' +
      '</form>' +
      '<p class="ask-hint">点击标准句或自己补一句，会追加到原讲稿后重新筛选；本局追问只有一次。</p>' +
      '</section>'
    );
  }

  function paintCandidateCharts() {
    const holders = document.querySelectorAll('#partnerContent .candidate-chart');
    const analysisCandidates = state.analysis && Array.isArray(state.analysis.candidates)
      ? state.analysis.candidates
      : [];
    const roundCandidates = state.round && Array.isArray(state.round.candidates)
      ? state.round.candidates
      : [];
    holders.forEach((holder) => {
      const slot = holder.getAttribute('data-chart-slot');
      const candidate =
        analysisCandidates.find((item) => String(item.slot) === String(slot)) ||
        roundCandidates.find((item) => String(item.slot) === String(slot));
      const series = candidate && candidate.series;
      if (!series) return;
      const supportWeeks = (holder.getAttribute('data-support-weeks') || '')
        .split(',')
        .filter(Boolean)
        .map(Number);
      const excludeWeeks = (holder.getAttribute('data-exclude-weeks') || '')
        .split(',')
        .filter(Boolean)
        .map(Number);
      paintChart(holder, series, {
        compact: true,
        supportWeeks: supportWeeks,
        excludeWeeks: excludeWeeks,
      });
    });
  }

  // ---------------------------------------------------------------- //
  // 右栏：揭晓
  // ---------------------------------------------------------------- //

  function revealMarkup(reveal) {
    const meta = OUTCOME_META[reveal.outcome] || OUTCOME_META.ambiguous;
    const history = Array.isArray(reveal.history) ? reveal.history : [];
    const lastFilter = state.analysis
      ? analysisMarkup(state.analysis, { hideAsk: true, hideTrail: true, hideSuggestions: true })
      : '';
    return (
      '<section class="reveal-hero ' + meta.cls + '">' +
      '<span class="reveal-kicker">揭晓 · 目标图</span>' +
      '<div class="reveal-target">' +
      '<span class="reveal-slot">' + esc(reveal.target_slot) + '</span>' +
      '<span class="reveal-label">「' + esc(reveal.target_label) + '」</span>' +
      '</div>' +
      '<p class="reveal-outcome">' + esc(reveal.outcome_label) + '</p>' +
      '<div class="reveal-meta">' +
      '<span>目标槽位：' + esc(reveal.target_slot) + '</span>' +
      '<span>共分析 ' + esc(reveal.analysis_count) + ' 次</span>' +
      '<span>搭档最新留下：' + slotText(reveal.latest_remaining) + '</span>' +
      '</div>' +
      '</section>' +
      '<section class="subcard reveal-chart-card">' +
      '<div class="chart-head">' +
      '<div class="chart-head-text"><h3>目标图：' + esc(reveal.target_slot) + '「' + esc(reveal.target_label) + '」</h3>' +
      '<span class="chart-sub">现在可以给搭档看这张图了</span></div>' +
      '<div class="chart-legend">' + legendMarkup() + '</div>' +
      '</div>' +
      '<div class="chart-holder" id="revealChart" role="img" aria-label="揭晓的目标图折线图"></div>' +
      '</section>' +
      '<section class="subcard history-card">' +
      '<div class="section-head"><h3>每一步的历史</h3>' +
      '<span class="count-badge">' + history.length + ' 步</span></div>' +
      '<ol class="history-list">' + history.map(historyItemMarkup).join('') + '</ol>' +
      '</section>' +
      (lastFilter
        ? '<details class="last-filter"><summary>查看最后一次筛选的候选图</summary>' +
          '<div class="last-filter-body">' + lastFilter + '</div></details>'
        : '') +
      '<div class="reveal-actions">' +
      '<button type="button" class="primary-btn" data-action="new-round">重开一轮</button>' +
      '<button type="button" class="secondary-btn" data-action="shuffle-set">换一题</button>' +
      '</div>'
    );
  }

  function slotText(list) {
    const slots = sortSlots(list);
    if (!slots.length) return '零张';
    return slots
      .map((slot) => '<span class="slot-mini">' + esc(slot) + '</span>')
      .join('');
  }

  function historyItemMarkup(entry) {
    const info = STATUS_INFO[entry.status] || STATUS_INFO.unparsed;
    const remaining = sortSlots(entry.remaining || []);
    const heard = Array.isArray(entry.heard) ? entry.heard : [];
    return (
      '<li class="history-item ' + info.cls + '">' +
      '<div class="history-head">' +
      '<span class="history-n">第 ' + esc(entry.n) + ' 步</span>' +
      (entry.is_followup ? '<span class="tag">追问补充</span>' : '') +
      '<span class="candidate-state ' + info.cls + '">' + esc(info.short) + '</span>' +
      '</div>' +
      '<p class="history-added">' + (entry.is_followup ? '补充' : '这一稿') + '：' +
      '<span>' + esc(entry.added || '') + '</span></p>' +
      (heard.length
        ? '<div class="history-heard">' +
          heard.map((fact) => '<span class="mini-fact">' + esc(fact.text) + '</span>').join('') +
          '</div>'
        : '') +
      '<p class="history-remaining">留下：' +
      (remaining.length
        ? remaining.map((slot) => '<span class="slot-mini">' + esc(slot) + '</span>').join('')
        : '<span class="zero-text">零张</span>') +
      '</p>' +
      '</li>'
    );
  }

  function paintRevealChart() {
    const holder = $('revealChart');
    if (!holder || !state.revealed || !state.revealed.target_series) return;
    paintChart(holder, state.revealed.target_series, { compact: false });
  }

  // ---------------------------------------------------------------- //
  // 手动选关系
  // ---------------------------------------------------------------- //

  function renderManualPanel() {
    const host = $('manualPanel');
    const hint = $('manualInlineHint');
    if (!host) return;
    const manual = state.mode === 'manual' && !!state.round && !state.revealed;
    host.hidden = !manual;
    if (hint) hint.hidden = !manual;
    if (!manual) {
      host.innerHTML = '';
      return;
    }

    const quick = Array.isArray(state.round.manual_quick) ? state.round.manual_quick : [];
    const catalog = Array.isArray(state.round.manual_catalog) ? state.round.manual_catalog : [];
    const groups = catalog
      .map((group) => {
        const options = Array.isArray(group.options) ? group.options : [];
        return (
          '<div class="manual-group"><h4>' + esc(group.title) + '</h4>' +
          '<div class="manual-options">' + options.map(manualChipMarkup).join('') + '</div></div>'
        );
      })
      .join('');

    host.innerHTML =
      '<div class="manual-head"><h3>手动选关系</h3>' +
      '<span class="manual-count" id="manualCount">已选 ' + state.manualSelected.size + ' 条</span></div>' +
      '<p class="manual-desc">勾选你想表达的关系（不经过模型），再用这些关系筛图。</p>' +
      (quick.length
        ? '<div class="manual-quick"><span class="manual-label">快捷断言</span>' +
          '<div class="manual-quick-list">' + quick.map(manualChipMarkup).join('') + '</div></div>'
        : '') +
      '<div class="manual-catalog">' + groups + '</div>' +
      '<div class="manual-actions">' +
      '<button type="button" class="primary-btn" id="manualApplyBtn"' +
      (state.manualSelected.size ? '' : ' disabled') + '>用这些关系筛图</button>' +
      '<button type="button" class="ghost-btn ghost-btn-sm" id="manualClearBtn"' +
      (state.manualSelected.size ? '' : ' disabled') + '>清空选择</button>' +
      '<span class="manual-note">手动结果会如实标注「手动选关系」。</span>' +
      '</div>';
  }

  function manualChipMarkup(option) {
    const id = String(option.id);
    const selected = state.manualSelected.has(id);
    return (
      '<button type="button" class="manual-chip' + (selected ? ' is-selected' : '') + '"' +
      ' data-manual-id="' + esc(id) + '" aria-pressed="' + (selected ? 'true' : 'false') + '">' +
      esc(option.label) + '</button>'
    );
  }

  function findManualOption(id) {
    const round = state.round;
    if (!round) return null;
    const pools = [round.manual_quick, round.manual_catalog.flatMap((group) => group.options || [])];
    for (const pool of pools) {
      if (!Array.isArray(pool)) continue;
      const found = pool.find((option) => String(option.id) === String(id));
      if (found) return found;
    }
    return null;
  }

  function toggleManual(id) {
    const option = findManualOption(id);
    if (!option) return;
    if (state.manualSelected.has(id)) state.manualSelected.delete(id);
    else state.manualSelected.set(id, option.fact);
    const chips = Array.from(document.querySelectorAll('#manualPanel [data-manual-id]'));
    chips.forEach((chip) => {
      const selected = state.manualSelected.has(chip.dataset.manualId);
      chip.classList.toggle('is-selected', selected);
      chip.setAttribute('aria-pressed', selected ? 'true' : 'false');
    });
    const count = $('manualCount');
    if (count) count.textContent = '已选 ' + state.manualSelected.size + ' 条';
    renderControls();
  }

  async function applyManual() {
    const facts = Array.from(state.manualSelected.values());
    if (!facts.length) {
      showError('先勾选至少一条关系，再用这些关系筛图。');
      return;
    }
    const input = $('scriptInput');
    const text = (input && input.value.trim()) || '（手动模式）我确认了下面这些关系。';
    await runAnalyze({ text: text, mode: 'manual', manualFacts: facts });
  }

  function setMode(mode) {
    if (state.busy || state.revealed) return;
    if (state.mode === mode) return;
    state.mode = mode;
    renderManualPanel();
    renderModeBadge();
    renderControls();
    if (mode === 'manual') {
      const panel = $('manualPanel');
      if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  // ---------------------------------------------------------------- //
  // 分析 / 追问 / 揭晓
  // ---------------------------------------------------------------- //

  async function runAnalyze(options) {
    if (state.busy) return false;
    const opts = options || {};
    const input = $('scriptInput');
    const rawText = opts.text !== undefined ? String(opts.text) : (input ? input.value : '');
    const text = rawText.trim();
    if (!state.round) {
      showError('还没有开局，请稍候或重开一轮。');
      return false;
    }
    if (state.revealed) {
      showError('本局已经揭晓，请重开一轮再继续分析。');
      return false;
    }
    if (!text) {
      showError('讲稿不能为空：先用一两句说说这张图。');
      if (input) input.focus();
      return false;
    }
    if (text.length > MAX_TEXT) {
      showError('讲稿最多 ' + MAX_TEXT + ' 字，请删减后再交给搭档。');
      return false;
    }

    const isManual = opts.mode === 'manual';
    const payload = { text: text.slice(0, MAX_TEXT), followup: !!opts.followup, mode: 'auto' };
    if (isManual) {
      payload.mode = 'manual';
      payload.manual_facts = Array.isArray(opts.manualFacts) ? opts.manualFacts : [];
    }

    setBusy(true);
    try {
      const data = await api('/api/analyze', { method: 'POST', body: payload });
      applyAnalysis(data, { text: text.slice(0, MAX_TEXT), manual: isManual });
      return true;
    } catch (err) {
      if (err.code === 'followup_used') {
        state.followupLeft = 0;
        renderPartner();
        renderControls();
        showError('本局只有一次追问机会，已经用过了。');
      } else {
        showError('分析失败：' + err.message);
      }
      return false;
    } finally {
      setBusy(false);
    }
  }

  function applyAnalysis(data, context) {
    if (!data || typeof data !== 'object') return;
    const ctx = context || {};
    state.analysis = data;
    state.followupLeft = typeof data.followup_left === 'number' ? data.followup_left : state.followupLeft;
    if (data.is_followup) state.followupUsed = true;
    state.fallback = data.fallback || null;
    if (data.mode_used && data.mode_used !== 'manual') state.autoBadgeMode = data.mode_used;
    if (ctx.text && $('scriptInput')) $('scriptInput').value = ctx.text;

    state.history.push({
      n: typeof data.analysis_index === 'number' ? data.analysis_index : state.history.length + 1,
      status: data.status,
      remaining: Array.isArray(data.remaining) ? data.remaining.slice() : [],
      added: data.added_text || ctx.text || '',
      is_followup: !!data.is_followup,
      mode_used: data.mode_used,
      heard: Array.isArray(data.facts) ? data.facts : [],
    });

    renderAll();
    maybeScrollToPartner();
  }

  function maybeScrollToPartner() {
    if (state.autodemoActive) return;
    if (!window.matchMedia || !window.matchMedia('(max-width: 1080px)').matches) return;
    const panel = $('partnerPanel');
    if (panel) {
      try {
        panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      } catch (err) {
        panel.scrollIntoView();
      }
    }
  }

  function appendSentence(sentence) {
    const input = $('scriptInput');
    const base = input ? input.value.trim() : '';
    const extra = String(sentence == null ? '' : sentence).trim();
    if (!extra) return base;
    return base ? base + ' ' + extra : extra;
  }

  async function submitFollowup(sentence) {
    if (!state.analysis || state.busy) return;
    const text = appendSentence(sentence);
    let manualFacts = null;
    if (state.mode === 'manual') {
      manualFacts = Array.from(state.manualSelected.values());
      if (state.analysis.ask && state.analysis.ask.fact) manualFacts.push(state.analysis.ask.fact);
    }
    await runAnalyze({
      text: text,
      followup: true,
      mode: state.mode === 'manual' ? 'manual' : 'auto',
      manualFacts: manualFacts,
    });
  }

  async function doReveal() {
    if (state.busy) return;
    if (!state.round) return;
    if (!state.history.length) {
      showError('至少让搭档听一版讲稿后才能揭晓目标。');
      return;
    }
    setBusy(true);
    try {
      const data = await api('/api/reveal', { method: 'POST', body: {} });
      if (!data || typeof data !== 'object') return;
      state.revealed = data;
      if (!state.target && data.target_series) state.target = { series: data.target_series };
      renderAll();
      const panel = $('partnerPanel');
      if (panel) {
        try {
          panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (err) {
          panel.scrollIntoView();
        }
      }
    } catch (err) {
      showError('揭晓失败：' + err.message);
    } finally {
      setBusy(false);
    }
  }

  // ---------------------------------------------------------------- //
  // 90 秒演示 / 验收辅助 autodemo
  // ---------------------------------------------------------------- //

  function renderDemoSteps() {
    const host = $('demoSteps');
    if (!host) return;
    const steps = state.demoMeta && Array.isArray(state.demoMeta.steps) ? state.demoMeta.steps : null;
    if (!steps) {
      host.innerHTML = '<li class="demo-step-skeleton">演示步骤暂不可用（/api/demo 读取失败）。</li>';
      return;
    }
    host.innerHTML = steps
      .map((step, index) => {
        const active = state.demoStep === step.id;
        return (
          '<li class="demo-step' + (active ? ' is-active' : '') + '">' +
          '<div class="demo-step-top"><span class="demo-step-num">' + (index + 1) + '</span>' +
          '<span class="demo-step-title">' + esc(step.title) + '</span></div>' +
          '<p class="demo-step-text">' + esc(step.text) + '</p>' +
          '<p class="demo-step-expect"><strong>预期</strong>' + esc(step.expect) + '</p>' +
          '<button type="button" class="secondary-btn" data-demo-step="' + esc(step.id) + '"' +
          (state.busy ? ' disabled' : '') + '>跑这一步</button>' +
          '</li>'
        );
      })
      .join('');
  }

  async function runDemoStep(stepId) {
    if (state.busy) return false;
    if (!state.round || !state.round.demo) {
      const started = await startDemoRound();
      if (!started) return false;
    }
    const step = state.demoMeta && Array.isArray(state.demoMeta.steps)
      ? state.demoMeta.steps.find((item) => item.id === stepId)
      : null;
    if (!step) {
      showError('找不到演示步骤：' + stepId);
      return false;
    }
    state.demoStep = step.id;
    const input = $('scriptInput');
    if (input) input.value = step.text;
    renderDemoSteps();
    const ok = await runAnalyze({ text: step.text, followup: false, mode: 'auto' });
    renderDemoSteps();
    return ok;
  }

  async function runAutodemo(kind) {
    const started = await startDemoRound();
    if (!started) return;
    const sequences = {
      ambiguous: ['ambiguous'],
      distinguish: ['ambiguous', 'distinguish'],
      contradict: ['ambiguous', 'distinguish', 'contradict'],
      reveal: ['ambiguous', 'distinguish'],
    };
    const seq = sequences[kind] || sequences.ambiguous;
    for (const stepId of seq) {
      const step = state.demoMeta && Array.isArray(state.demoMeta.steps)
        ? state.demoMeta.steps.find((item) => item.id === stepId)
        : null;
      if (!step) continue;
      state.demoStep = step.id;
      const input = $('scriptInput');
      if (input) input.value = step.text;
      renderDemoSteps();
      const ok = await runAnalyze({ text: step.text, followup: false, mode: 'auto' });
      if (!ok) return;
      await sleep(60);
    }
    if (kind === 'reveal') await doReveal();
    renderDemoSteps();
  }

  // ---------------------------------------------------------------- //
  // 换题 / 重开
  // ---------------------------------------------------------------- //

  function pickShuffleSet() {
    const sets = state.health && Array.isArray(state.health.sets) ? state.health.sets : [];
    if (!sets.length) return null;
    const current = state.round ? state.round.set_id : null;
    const others = sets.filter((set) => set.id !== current);
    const pool = others.length ? others : sets;
    return pool[Math.floor(Math.random() * pool.length)].id;
  }

  async function shuffleSet() {
    if (state.busy) return;
    const setId = pickShuffleSet();
    await startRound(setId);
  }

  function newRound() {
    if (state.busy) return;
    startRound(state.round ? state.round.set_id : null);
  }

  // ---------------------------------------------------------------- //
  // 事件绑定
  // ---------------------------------------------------------------- //

  function bindEvents() {
    const submit = $('submitBtn');
    if (submit) submit.addEventListener('click', () => runAnalyze({ mode: 'auto' }));

    const resubmit = $('resubmitBtn');
    if (resubmit) resubmit.addEventListener('click', () => runAnalyze({ mode: 'auto' }));

    const reveal = $('revealBtn');
    if (reveal) reveal.addEventListener('click', doReveal);

    const newRoundBtn = $('newRoundBtn');
    if (newRoundBtn) newRoundBtn.addEventListener('click', newRound);

    const shuffleBtn = $('shuffleBtn');
    if (shuffleBtn) shuffleBtn.addEventListener('click', shuffleSet);

    const demoStart = $('demoStartBtn');
    if (demoStart) demoStart.addEventListener('click', startDemoRound);

    const autoBtn = $('modeAutoBtn');
    if (autoBtn) autoBtn.addEventListener('click', () => setMode('auto'));

    const manualBtn = $('modeManualBtn');
    if (manualBtn) manualBtn.addEventListener('click', () => setMode('manual'));

    const errorClose = $('errorClose');
    if (errorClose) errorClose.addEventListener('click', hideError);

    const setTabs = $('setTabs');
    if (setTabs) {
      setTabs.addEventListener('click', (event) => {
        const btn = event.target.closest('[data-set-id]');
        if (!btn || btn.disabled) return;
        const setId = btn.dataset.setId;
        if (state.round && state.round.set_id === setId) return;
        startRound(setId);
      });
    }

    const demoSteps = $('demoSteps');
    if (demoSteps) {
      demoSteps.addEventListener('click', (event) => {
        const btn = event.target.closest('[data-demo-step]');
        if (!btn || btn.disabled) return;
        runDemoStep(btn.dataset.demoStep);
      });
    }

    const manualPanel = $('manualPanel');
    if (manualPanel) manualPanel.addEventListener('click', onManualClick);

    const input = $('scriptInput');
    if (input) {
      input.addEventListener('input', renderCharCount);
      input.addEventListener('keydown', (event) => {
        if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
          event.preventDefault();
          runAnalyze({ mode: 'auto' });
        }
      });
    }

    const partner = $('partnerContent');
    if (partner) {
      partner.addEventListener('click', onPartnerClick);
      partner.addEventListener('submit', onPartnerSubmit);
      partner.addEventListener('toggle', (event) => {
        const target = event.target;
        if (target && target.classList && target.classList.contains('last-filter') && target.open) {
          paintCandidateCharts();
        }
      }, true);
    }

    window.addEventListener('resize', debounce(() => {
      if (!state.round) return;
      renderTargetChart();
      renderPartner();
    }, 200));
  }

  function onManualClick(event) {
    const chip = event.target.closest('[data-manual-id]');
    if (chip) {
      toggleManual(chip.dataset.manualId);
      return;
    }
    if (event.target.closest('#manualApplyBtn')) {
      applyManual();
      return;
    }
    if (event.target.closest('#manualClearBtn')) {
      state.manualSelected.clear();
      renderManualPanel();
      renderControls();
    }
  }

  function onPartnerClick(event) {
    const askBtn = event.target.closest('[data-ask-index]');
    if (askBtn) {
      if (state.busy) return;
      const index = Number(askBtn.dataset.askIndex);
      const ask = state.analysis && state.analysis.ask;
      const option = ask && Array.isArray(ask.options) ? ask.options[index] : null;
      if (option) submitFollowup(option.sentence);
      return;
    }

    const action = event.target.closest('[data-action]');
    if (!action) return;
    const name = action.dataset.action;
    if (name === 'focus-script') {
      const input = $('scriptInput');
      if (input) {
        input.focus();
        input.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    } else if (name === 'switch-manual') {
      setMode('manual');
      const panel = $('manualPanel');
      if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else if (name === 'new-round') {
      newRound();
    } else if (name === 'shuffle-set') {
      shuffleSet();
    }
  }

  function onPartnerSubmit(event) {
    const form = event.target.closest('[data-form="ask-free"]');
    if (!form) return;
    event.preventDefault();
    const input = form.querySelector('input');
    const sentence = input ? input.value.trim() : '';
    if (!sentence) {
      showError('先写一句能区分两张图的话，再补上。');
      if (input) input.focus();
      return;
    }
    submitFollowup(sentence);
  }

  // ---------------------------------------------------------------- //

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
