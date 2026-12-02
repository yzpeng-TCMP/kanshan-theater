/* 「这两个数能比吗？」· 引数核对台 · 前端 */
(function () {
  'use strict';

  var state = {
    corpus: null,
    health: null,
    lastQuery: '',
    assumptions: [],
    busy: false,
    showingClean: false,
    sampleText: '',
    cleanText: '',
    transferDone: false,
    draftAutoCollapsed: false,
    pendingAsk: false
  };

  var THREAD, ASK_INPUT, SEND_BTN, FIELD_LIST, FIELD_NOTE, SCOPE_SWITCH;

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function $all(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  document.addEventListener('DOMContentLoaded', init);

  function init() {
    THREAD = $('#thread');
    ASK_INPUT = $('#askInput');
    SEND_BTN = $('#sendBtn');
    FIELD_LIST = $('#fieldList');
    FIELD_NOTE = $('#fieldNote');
    SCOPE_SWITCH = $('#scopeSwitch');

    bindChrome();
    bindDesk();
    bindTransfer();
    var initialTab = (location.hash || '').replace('#', '');
    if (initialTab === 'transfer' || initialTab === 'method') switchTab(initialTab, true);
    loadCorpus();
  }

  // ------------------------------------------------------------------
  // 基础工具
  // ------------------------------------------------------------------

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function truncate(text, max) {
    if (!text) return '';
    return text.length > max ? text.slice(0, max) + '…' : text;
  }

  function getJSON(url) {
    return fetch(url, { headers: { Accept: 'application/json' } }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok || data.ok === false) throw new Error(data.error || '请求失败 (' + res.status + ')');
        return data;
      });
    });
  }

  function postJSON(url, payload) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(payload)
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok || data.ok === false) throw new Error(data.error || '请求失败 (' + res.status + ')');
        return data;
      });
    });
  }

  function scrollTo(node) {
    if (!node) return;
    requestAnimationFrame(function () {
      var top = node.getBoundingClientRect().top + window.pageYOffset - 96;
      window.scrollTo({ top: top, behavior: 'smooth' });
    });
  }

  function hideEmptyState() {
    var empty = $('#emptyState');
    if (empty) empty.remove();
  }

  function appendHTML(html) {
    hideEmptyState();
    var holder = document.createElement('div');
    holder.innerHTML = html;
    var nodes = Array.prototype.slice.call(holder.children);
    nodes.forEach(function (node) { THREAD.appendChild(node); });
    return nodes[nodes.length - 1];
  }

  function appendNotice(message, isError) {
    var node = appendHTML(
      '<div class="notice' + (isError ? ' error' : '') + '">' + esc(message) + '</div>'
    );
    return node;
  }

  function appendUser(text, tag) {
    var html =
      '<div class="msg-user">' + esc(text) +
      (tag ? '<span class="assumption-tag">' + esc(tag) + '</span>' : '') +
      '</div>';
    var node = appendHTML(html);
    scrollTo(node);
    return node;
  }

  function appendLoading(label) {
    var node = appendHTML(
      '<div class="card turn-card"><div class="parse-strip"><span>' + esc(label || '正在核对…') + '</span></div></div>'
    );
    scrollTo(node);
    return node;
  }

  function setBusy(busy) {
    state.busy = busy;
    SEND_BTN.disabled = busy;
    SEND_BTN.textContent = busy ? '核对中…' : '核对';
    $('#askForm').classList.toggle('is-busy', busy);
  }

  function renderWarnings(warnings) {
    if (!warnings || !warnings.length) return '';
    return warnings
      .map(function (warning) { return '<div class="notice">' + esc(warning) + '</div>'; })
      .join('');
  }

  function highlightQuote(text, highlights) {
    var safe = esc(text);
    (highlights || []).forEach(function (item) {
      if (!item) return;
      var safeItem = esc(item);
      safe = safe.split(safeItem).join('<mark>' + safeItem + '</mark>');
    });
    return safe;
  }

  // ------------------------------------------------------------------
  // 页面骨架
  // ------------------------------------------------------------------

  function bindChrome() {
    $all('.tab').forEach(function (tab) {
      tab.addEventListener('click', function () { switchTab(tab.dataset.tab); });
    });
    document.addEventListener('click', function (event) {
      var target = event.target.closest('[data-tab-target]');
      if (target) switchTab(target.dataset.tabTarget);
    });
    window.addEventListener('scroll', function () {
      $('#topbar').classList.toggle('scrolled', window.scrollY > 4);
    }, { passive: true });
    $('#resetBtn').addEventListener('click', resetThread);
  }

  function switchTab(name, skipHash) {
    $all('.tab').forEach(function (tab) {
      tab.classList.toggle('active', tab.dataset.tab === name);
    });
    $all('.panel').forEach(function (panel) {
      panel.classList.toggle('active', panel.id === 'panel-' + name);
    });
    if (!skipHash) history.replaceState(null, '', '#' + name);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function bindDesk() {
    $('#askForm').addEventListener('submit', function (event) {
      event.preventDefault();
      var query = ASK_INPUT.value.trim();
      if (!query) {
        ASK_INPUT.focus();
        return;
      }
      ASK_INPUT.value = '';
      ask(query);
    });

    document.addEventListener('click', function (event) {
      var copyBtn = event.target.closest('[data-copy]');
      if (copyBtn) {
        copyText(copyBtn, copyBtn.getAttribute('data-copy') || '');
        return;
      }

      var option = event.target.closest('.option-btn');
      if (option) {
        handleClarifyOption(option);
        return;
      }

      var scopeBtn = event.target.closest('[data-scope]');
      if (scopeBtn) {
        switchScope(scopeBtn.dataset.scope);
        return;
      }

      var queryBtn = event.target.closest('[data-query]');
      if (queryBtn) {
        ask(queryBtn.dataset.query);
        return;
      }

      var draftFollow = event.target.closest('[data-draft-follow]');
      if (draftFollow) {
        var map = {
          city: '2024 年深圳全市轨道交通客运量是多少？',
          operator: '2024 年深铁运营负责的线路客运量是多少？',
          people: '2024 年深圳地铁有多少人坐过？'
        };
        ask(map[draftFollow.dataset.draftFollow]);
      }
    });

    $('#checkDraftBtn').addEventListener('click', checkDraft);
    $('#toggleCleanDraftBtn').addEventListener('click', toggleDraftVariant);
    $('#collapseDraftBtn').addEventListener('click', toggleDraftBanner);
  }

  function resetThread() {
    state.draftAutoCollapsed = false;
    if (state.showingClean) toggleDraftVariant();
    toggleDraftBanner(false);
    THREAD.innerHTML =
      '<div class="empty-state" id="emptyState">' +
      '<h3>先核范围，再动笔</h3>' +
      '<p>输入一个准备引用的数，或核对左侧草稿。所有回答只基于两份已核材料：深圳市统计局 2024 年统计公报、深铁集团 2024 年年度报告。范围含糊时只追问一次；资料不够时会列出缺哪一项。</p>' +
      '</div>';
    state.lastQuery = '';
    SCOPE_SWITCH.hidden = true;
    FIELD_LIST.innerHTML =
      '<div><dt>时间</dt><dd class="muted">待解析</dd></div>' +
      '<div><dt>统计范围</dt><dd class="muted">待解析</dd></div>' +
      '<div><dt>指标</dt><dd class="muted">待解析</dd></div>' +
      '<div><dt>单位</dt><dd class="muted">待解析</dd></div>';
    FIELD_NOTE.textContent = '先问一个数，或核对左侧草稿。';
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  async function loadCorpus() {
    try {
      var results = await Promise.all([getJSON('/api/health'), getJSON('/api/corpus')]);
      state.health = results[0];
      state.corpus = results[1];
      applyHealth(results[0], results[1]);
      renderSampleDraft(results[1]);
      renderSampleChips(results[1]);
      renderMiniSources(results[1]);
      renderMethod(results[1], results[0]);
      renderCampus(results[1]);
      applyDeepLink();
    } catch (error) {
      appendNotice('材料加载失败：' + error.message + '。请确认本地服务已启动。', true);
    }
  }

  function applyDeepLink() {
    var params = new URLSearchParams(location.search);
    if (params.get('draft') === '1') {
      switchTab('desk', true);
      setTimeout(checkDraft, 150);
      return;
    }
    var query = params.get('q');
    if (query) {
      switchTab('desk', true);
      setTimeout(function () { ask(query); }, 150);
    }
  }

  function applyHealth(health, corpus) {
    var badge = $('#modeBadge');
    if (health.model_configured) {
      badge.textContent = '模型增强模式';
      badge.classList.add('is-model');
    } else {
      badge.textContent = '规则核对模式';
      badge.classList.remove('is-model');
    }
    var cutoff = (corpus.data_cutoff || '2024 年').replace('（', ' ').replace('）', ' ');
    $('#cutoffBadge').textContent = '材料截止 ' + cutoff.split(' ')[0];
    var modelText = $('#modelStatusText');
    if (modelText) {
      if (health.model_configured) {
        modelText.innerHTML =
          '当前为模型增强模式：自由问法由模型提取字段，数字、证据与判定仍由规则引擎和已核材料控制。' +
          '未使用时每次请求只调用一次模型。';
      } else {
        modelText.innerHTML =
          '当前为规则核对模式：未配置模型密钥，自由问法由规则解析。配置 ' +
          '<code>DEMO_LLM_BASE_URL / DEMO_LLM_API_KEY / DEMO_LLM_MODEL</code> ' +
          '后启用模型提取；模型不可用时自动回退到规则核对。';
      }
    }
  }

  // ------------------------------------------------------------------
  // 提问主流程
  // ------------------------------------------------------------------

  function ask(query) {
    state.assumptions = [];
    runAsk(query, false);
  }

  function continueAsk(assumption) {
    state.assumptions = state.assumptions.concat([assumption]).slice(-5);
    runAsk(state.lastQuery, true);
  }

  function switchScope(scope) {
    state.assumptions = state.assumptions
      .filter(function (item) {
        return item !== 'city' && item !== 'operator';
      })
      .concat([scope])
      .slice(-5);
    appendUser('换主语：' + (scope === 'city' ? '全市轨道交通' : '深铁运营网络'));
    runAsk(state.lastQuery, true);
  }

  async function runAsk(query, skipUser) {
    if (state.busy) {
      if (!state.pendingAsk) {
        state.pendingAsk = true;
        setTimeout(function () {
          state.pendingAsk = false;
          runAsk(query, skipUser);
        }, 260);
      }
      return;
    }
    var text = (query || '').trim();
    if (!text) {
      appendNotice('先输入一个准备核对的问题，或点一个示例。', true);
      return;
    }

    state.lastQuery = text;
    if (!skipUser) appendUser(text);

    setBusy(true);
    var loading = appendLoading('正在解析字段并核对材料…');
    try {
      var payload = { query: text };
      if (state.assumptions.length) payload.assumptions = state.assumptions.slice();
      var data = await postJSON('/api/analyze', payload);
      loading.remove();
      renderTurn(data, text);
    } catch (error) {
      loading.remove();
      appendNotice('核对失败：' + error.message, true);
    } finally {
      setBusy(false);
    }
  }

  function handleClarifyOption(button) {
    if (state.busy) return;
    var group = button.parentElement;
    $all('.option-btn', group).forEach(function (item) { item.disabled = true; });
    var label = button.querySelector('.opt-label');
    var labelText = label ? label.textContent : '已选择';
    var query = button.getAttribute('data-query');
    if (query) {
      ask(query);
    } else {
      appendUser('选择：' + labelText);
      continueAsk(button.getAttribute('data-value'));
    }
  }

  function toggleDraftBanner(forceCollapsed) {
    var banner = document.querySelector('.draft-banner');
    if (!banner) return;
    var collapsed = typeof forceCollapsed === 'boolean' ? forceCollapsed : !banner.classList.contains('collapsed');
    banner.classList.toggle('collapsed', collapsed);
    $('#collapseDraftBtn').textContent = collapsed ? '展开草稿' : '收起';
    $('#draftHint').textContent = collapsed ? '示例草稿已收起' : '看哪一句不能这样引用';
  }

  function renderTurn(data, query, skipParse) {
    var parsed = data.parsed || {};
    if (query) state.lastQuery = query;
    var html = '';
    if (parsed && parsed.scope) html += renderParseStrip(parsed, data.mode);
    html += renderTurnBody(data);
    html += renderWarnings(data.warnings);
    var node = appendHTML(html);
    updateFields(parsed);
    if (!state.draftAutoCollapsed) {
      state.draftAutoCollapsed = true;
      toggleDraftBanner(true);
    }
    scrollTo(node);
  }

  function renderParseStrip(parsed, mode) {
    var notes = (parsed.notes || []).join('；');
    var yearText = parsed.year + ' 年';
    if (parsed.year_kind === 'default') yearText += '（默认）';
    if (parsed.year_kind === 'relative') yearText += '（相对时间解析）';
    var unit = parsed.unit || '—';
    return (
      '<div class="parse-strip">' +
      '<span>理解为</span>' +
      '<span class="tag"><em>时间</em>' + esc(yearText) + '</span>' +
      '<span class="tag"><em>范围</em>' + esc(parsed.scope_label) + '</span>' +
      '<span class="tag"><em>指标</em>' + esc(parsed.metric_label) + '</span>' +
      '<span class="tag"><em>单位</em>' + esc(unit) + '</span>' +
      '<span class="mode">' + esc(notes || (mode === 'model' ? '模型提取字段' : '规则核对')) + '</span>' +
      '</div>'
    );
  }

  function renderTurnBody(data) {
    switch (data.turn) {
      case 'answer': return renderAnswerCard(data);
      case 'clarify': return renderClarifyCard(data);
      case 'insufficient': return renderInsufficientCard(data);
      case 'compare': return renderCompareCard(data);
      case 'guide': return renderGuideCard(data);
      case 'draft': return renderDraftCard(data);
      default: return renderGuideCard(data);
    }
  }

  // ------------------------------------------------------------------
  // 卡片渲染
  // ------------------------------------------------------------------

  function evidenceStack(evidence) {
    var list = [];
    var seen = {};
    (evidence || []).forEach(function (item) {
      var key = (item.source_id || '') + '|' + (item.quote_id || '');
      if (seen[key]) return;
      seen[key] = true;
      list.push(item);
    });
    if (!list.length) return '';
    return (
      '<div class="evidence-stack">' +
      list.map(function (item) {
        var statusClass = item.status === 'link_broken' ? ' status-warn' : '';
        var link = item.url
          ? '<a href="' + esc(item.url) + '" target="_blank" rel="noopener">查看来源 ↗</a>'
          : '<span>合成材料，无外部链接</span>';
        return (
          '<details class="evidence-item">' +
          '<summary><span class="src-badge ' + esc(item.tone || 'official') + '">' + esc(item.badge) + '</span>' +
          '<span>' + esc(item.short) + '</span>' +
          '<span class="card-sub">' + esc(item.locator) + '</span></summary>' +
          '<div class="evidence-body">' +
          '<blockquote class="evidence-quote">' + highlightQuote(item.quote, item.highlights) + '</blockquote>' +
          '<div class="evidence-meta">' +
          '<span>' + esc(item.org) + '</span>' +
          link +
          (item.value_display ? '<span>对应数值：' + esc(item.value_display) + '</span>' : '') +
          '</div>' +
          '<p class="evidence-note"><span class="' + statusClass + '">' + esc(item.status_note || '') + '</span></p>' +
          (item.quote_note ? '<p class="evidence-note">' + esc(item.quote_note) + '</p>' : '') +
          '</div></details>'
        );
      }).join('') +
      '</div>'
    );
  }

  function renderAnswerCard(data) {
    var answer = data.answer || {};
    var verdictClass = answer.kind === 'derived' || answer.kind === 'judgement' ? ' derived' : '';
    var verdictText = answer.kind === 'derived'
      ? '◐ 计算值 · 公式见下'
      : answer.kind === 'judgement'
        ? '✓ 范围核对结论'
        : '✓ 可引用';
    var caveats = (answer.caveats || []).length
      ? '<ul class="caveats">' + answer.caveats.map(function (item) {
          return '<li>' + esc(item) + '</li>';
        }).join('') + '</ul>'
      : '';
    var extras = (answer.extras || []).length
      ? '<ul class="extras">' + answer.extras.map(function (item) {
          return '<li>' + esc(item) + '</li>';
        }).join('') + '</ul>'
      : '';
    var formula = answer.formula
      ? '<p class="card-sub" style="margin:-6px 0 12px;">公式：' + esc(answer.formula) + '</p>'
      : '';
    return (
      '<section class="card turn-card">' +
      '<div class="card-head"><div class="answer-meta">' +
      '<span class="answer-verdict' + verdictClass + '">' + verdictText + '</span>' +
      '<span class="card-sub">' + esc(answer.kicker) + '</span>' +
      '</div></div>' +
      '<div class="answer-number"><span class="headline">' + esc(answer.headline) + '</span>' +
      '<span class="unit">' + esc(answer.unit) + '</span></div>' +
      '<div class="sentence-block"><span class="label">可以这样写</span>' + esc(answer.sentence) + '</div>' +
      '<div class="sentence-actions">' +
      '<button class="copy-btn" type="button" data-copy="' + esc(answer.sentence) + '">复制这句话</button>' +
      '<span class="card-sub">主语、时间、指标、单位和出处都在句子里</span>' +
      '</div>' +
      formula + caveats + extras + evidenceStack(data.evidence) +
      '</section>'
    );
  }

  function renderClarifyCard(data) {
    var clarify = data.clarify || {};
    var options = (clarify.options || []).map(function (option, index) {
      return (
        '<button class="option-btn" type="button" data-value="' + esc(option.value || '') + '"' +
        (option.query ? ' data-query="' + esc(option.query) + '"' : '') + '>' +
        '<span class="opt-index">' + (index + 1) + '</span>' +
        '<span class="opt-label">' + esc(option.label) + '</span>' +
        (option.hint ? '<span class="opt-hint">' + esc(option.hint) + '</span>' : '') +
        '</button>'
      );
    }).join('');
    return (
      '<section class="card turn-card clarify">' +
      '<div class="card-head"><h3 class="card-title">需要确认一次</h3>' +
      '<span class="card-sub">中性澄清 · 只问一次</span></div>' +
      '<h4 class="clarify-question">' + esc(clarify.question) + '</h4>' +
      '<p class="clarify-reason">' + esc(clarify.reason) + '</p>' +
      '<div class="clarify-options">' + options + '</div>' +
      '</section>'
    );
  }

  function renderInsufficientCard(data) {
    var info = data.insufficient || {};
    var missing = (info.missing || []).map(function (item) {
      return (
        '<div class="missing-item">' +
        '<div class="missing-field">' + esc(item.field) + '</div>' +
        '<p>' + esc(item.why) + '</p>' +
        (item.need ? '<p class="need"><strong>要补：</strong>' + esc(item.need) + '</p>' : '') +
        '</div>'
      );
    }).join('');
    var kept = (info.kept || []).length
      ? '<div class="kept-row">' + info.kept.map(function (item) {
          return '<span class="kept-chip">' + esc(item) + '</span>';
        }).join('') + '</div>'
      : '';
    var canSay = (info.can_say || []).length
      ? '<div class="can-say"><h4>能这样写</h4><ul>' + info.can_say.map(function (item) {
          return '<li>' + esc(item) + '</li>';
        }).join('') + '</ul></div>'
      : '';
    return (
      '<section class="card turn-card insufficient">' +
      '<div class="card-head"><h3 class="card-title">资料不足</h3>' +
      '<span class="card-sub">不编造 · 保留用户指定字段</span></div>' +
      '<h4 class="insufficient-title">' + esc(info.title) + '</h4>' +
      '<p class="insufficient-reason">' + esc(info.reason) + '</p>' +
      '<div class="missing-list">' + missing + '</div>' +
      kept + canSay + evidenceStack(data.evidence) +
      '</section>'
    );
  }

  function renderCompareCard(data) {
    var compare = data.compare || {};
    var rows = (compare.rows || []).map(function (row) {
      var label = row.status === 'same' ? '一致' : row.status === 'diff' ? '不同' : '缺';
      return (
        '<tr>' +
        '<td>' + esc(row.field) + '</td>' +
        '<td>' + esc(row.a) + '</td>' +
        '<td>' + esc(row.b) + '</td>' +
        '<td><span class="status-pill ' + esc(row.status) + '">' + label + '</span></td>' +
        '</tr>'
      );
    }).join('');
    var difference = compare.difference
      ? '<div class="diff-box">' +
        '<div class="diff-value">' + esc(compare.difference.value) + ' ' + esc(compare.difference.unit) + '</div>' +
        '<div class="diff-note">' + esc(compare.difference.note) +
        (compare.difference.formula ? ' 公式：' + esc(compare.difference.formula) + '。' : '') + '</div>' +
        '</div>'
      : '';
    var canSay = (compare.can_say || []).length
      ? '<div class="can-say"><h4>能这样写</h4><ul>' + compare.can_say.map(function (item) {
          return '<li>' + esc(item) + '</li>';
        }).join('') + '</ul></div>'
      : '';
    var missing = (compare.missing || []).length
      ? '<div class="missing-list" style="margin-top:14px;">' + compare.missing.map(function (item) {
          return '<div class="missing-item"><div class="missing-field">' + esc(item.field) + '</div>' +
            '<p>' + esc(item.why) + '</p>' +
            (item.need ? '<p class="need"><strong>要补：</strong>' + esc(item.need) + '</p>' : '') +
            '</div>';
        }).join('') + '</div>'
      : '';
    return (
      '<section class="card turn-card compare">' +
      '<div class="card-head"><h3 class="card-title">' + esc(compare.title || '两个数能比吗') + '</h3>' +
      '<span class="card-sub">先对齐四个字段</span></div>' +
      '<div class="compare-verdict">' + esc(compare.verdict) + '</div>' +
      '<table class="compare-table"><thead><tr><th>字段</th><th>A · 全市</th><th>B · 运营方</th><th>判断</th></tr></thead>' +
      '<tbody>' + rows + '</tbody></table>' +
      difference + canSay + missing + evidenceStack(data.evidence) +
      '</section>'
    );
  }

  function renderGuideCard(data) {
    var guide = data.guide || { title: '从一句真实问题开始', text: '', options: [] };
    var options = (guide.options || []).map(function (option, index) {
      return (
        '<button class="option-btn" type="button" data-query="' + esc(option.query || '') + '">' +
        '<span class="opt-index">' + (index + 1) + '</span>' +
        '<span class="opt-label">' + esc(option.label) + '</span></button>'
      );
    }).join('');
    return (
      '<section class="card turn-card clarify">' +
      '<div class="card-head"><h3 class="card-title">' + esc(guide.title) + '</h3></div>' +
      '<p class="clarify-reason">' + esc(guide.text) + '</p>' +
      '<div class="clarify-options">' + options + '</div>' +
      '</section>'
    );
  }

  function renderDraftCard(data) {
    var draft = data.draft || {};
    var annotations = (draft.annotations || []).map(function (item) {
      return (
        '<div class="annotation ' + esc(item.severity) + '">' +
        '<div class="annotation-head">' +
        '<span class="severity-dot"></span>' +
        '<strong>' + esc(item.title) + '</strong>' +
        '<span class="annotation-quote">' + esc(item.quote) + '</span>' +
        '</div>' +
        '<p class="annotation-detail">' + esc(item.detail) + '</p>' +
        (item.suggestion ? '<p class="annotation-suggestion">改法：' + esc(item.suggestion) + '</p>' : '') +
        '</div>'
      );
    }).join('');
    var supported = (draft.supported || []).length
      ? '<div class="supported-box"><h4>数字与原文对得上</h4><div class="supported-chips">' +
        draft.supported.map(function (item) {
          return '<span class="supported-chip" title="' + esc(item.note) + '">' + esc(item.claim) + '</span>';
        }).join('') + '</div></div>'
      : '';
    var corrected = draft.corrected
      ? '<div class="corrected-box"><h4>按已核材料改写的版本</h4><p>' + esc(draft.corrected) + '</p></div>'
      : '';
    var followups = draft.is_sample
      ? '<div class="draft-followups">' +
        '<button class="btn btn-soft" type="button" data-draft-follow="city">查全市客运量</button>' +
        '<button class="btn btn-ghost" type="button" data-draft-follow="operator">查深铁运营</button>' +
        '<button class="btn btn-ghost" type="button" data-draft-follow="people">看人数缺什么</button>' +
        '</div>'
      : '';
    return (
      '<section class="card turn-card draft-result">' +
      '<div class="card-head"><h3 class="card-title">草稿核对</h3>' +
      '<span class="card-sub">' + (draft.is_sample ? '示例草稿 · 逐句标注' : '逐句标注') + '</span></div>' +
      '<div class="draft-summary">' + esc(draft.summary) +
      '<span class="counts">' +
      '<span class="count-chip error">' + (draft.error_count || 0) + ' 处必改</span>' +
      '<span class="count-chip warning">' + (draft.warning_count || 0) + ' 处要限定</span>' +
      '<span class="count-chip ok">' + (draft.supported || []).length + ' 处可保留</span>' +
      '</span></div>' +
      annotations + supported + corrected + followups +
      '</section>'
    );
  }

  // ------------------------------------------------------------------
  // 草稿核对
  // ------------------------------------------------------------------

  function renderSampleDraft(corpus) {
    state.sampleText = corpus.sample_draft || '';
    state.cleanText = corpus.sample_draft_clean || '';
    $('#sampleDraftText').textContent = state.sampleText;
  }

  function toggleDraftVariant() {
    state.showingClean = !state.showingClean;
    $('#sampleDraftText').textContent = state.showingClean ? state.cleanText : state.sampleText;
    $('#toggleCleanDraftBtn').textContent = state.showingClean
      ? '换回有问题的草稿'
      : '换成一段干净的草稿';
    $('#checkDraftBtn').textContent = state.showingClean ? '核对干净草稿' : '核对这段草稿';
  }

  async function checkDraft() {
    if (state.busy) return;
    var text = state.showingClean ? state.cleanText : state.sampleText;
    appendUser('核对草稿：' + truncate(text, 40));
    setBusy(true);
    var loading = appendLoading('正在逐句核对草稿…');
    try {
      var data = await postJSON('/api/draft', { text: text });
      loading.remove();
      var node = appendHTML(renderDraftCard(data) + renderWarnings(data.warnings));
      scrollTo(node);
    } catch (error) {
      loading.remove();
      appendNotice('草稿核对失败：' + error.message, true);
    } finally {
      setBusy(false);
    }
  }

  // ------------------------------------------------------------------
  // 侧栏与示例
  // ------------------------------------------------------------------

  function renderSampleChips(corpus) {
    var holder = $('#sampleChips');
    holder.innerHTML = (corpus.sample_queries || []).map(function (item) {
      return (
        '<button class="chip" type="button" data-query="' + esc(item.query) + '">' +
        esc(item.label) + '<span class="chip-tag">' + esc(item.tag) + '</span></button>'
      );
    }).join('');
  }

  function renderMiniSources(corpus) {
    var holder = $('#miniSources');
    var ids = ['A', 'B'];
    holder.innerHTML = ids.map(function (id) {
      var source = corpus.sources[id];
      if (!source) return '';
      var statusClass = source.status === 'link_broken' ? 'warn' : source.status === 'synthetic' ? 'syn' : 'ok';
      var statusText = source.status === 'link_broken' ? 'PDF 链接待恢复' : '链接可访问';
      return (
        '<div class="mini-source">' +
        '<div class="mini-source-top">' +
        '<span class="src-badge ' + esc(source.tone) + '">' + esc(source.badge) + '</span>' +
        '<span class="card-sub">' + esc(source.locator) + '</span>' +
        '</div>' +
        '<div class="mini-source-title">' + esc(source.title) + '</div>' +
        '<div class="mini-source-meta">' +
        '<span class="status-dot ' + statusClass + '"></span>' + esc(statusText) +
        (source.url
          ? '<a href="' + esc(source.url) + '" target="_blank" rel="noopener">原文 ↗</a>'
          : '<span>虚构练习</span>') +
        '</div></div>'
      );
    }).join('');
  }

  function updateFields(parsed) {
    if (!parsed) return;
    var yearText = parsed.year + ' 年';
    if (parsed.year_kind === 'default') yearText += '（默认）';
    if (parsed.year_kind === 'relative') yearText += '（相对解析）';
    FIELD_LIST.innerHTML =
      '<div><dt>时间</dt><dd>' + esc(yearText) + '</dd></div>' +
      '<div><dt>统计范围</dt><dd>' + esc(parsed.scope_label || '待确认') + '</dd></div>' +
      '<div><dt>指标</dt><dd>' + esc(parsed.metric_label || '待确认') + '</dd></div>' +
      '<div><dt>单位</dt><dd>' + esc(parsed.unit || '—') + '</dd></div>';
    var notes = (parsed.notes || []).join('；');
    FIELD_NOTE.textContent = notes || '字段由程序解析；换主语或换年份会重新核对。';
    SCOPE_SWITCH.hidden = !state.lastQuery;
    $all('[data-scope]', SCOPE_SWITCH).forEach(function (button) {
      button.classList.toggle('active', button.dataset.scope === parsed.scope);
    });
  }

  // ------------------------------------------------------------------
  // 迁移测试
  // ------------------------------------------------------------------

  function renderCampus(corpus) {
    var campus = corpus.campus;
    if (!campus) return;
    $('#campusIntro').textContent = campus.intro;
    $('#campusMaterials').innerHTML = campus.materials.map(function (material) {
      return (
        '<article class="card material-card">' +
        '<h3><span class="material-id">' + esc(material.id) + '</span>' + esc(material.title) + '</h3>' +
        '<p>' + esc(material.text) + '</p>' +
        '<p class="material-meta">统计范围：' + esc(material.scope) + ' · 指标：' + esc(material.metric) +
        ' · 虚构练习材料</p></article>'
      );
    }).join('');

    $('#campusQuestions').innerHTML = campus.questions.map(function (question, index) {
      var body = '';
      if (question.inputs && question.inputs.length) {
        body = '<div class="question-inputs">' + question.inputs.map(function (input) {
          return '<label>' + esc(input.label) +
            '<input type="number" step="any" data-transfer-input="' + esc(input.key) +
            '" placeholder="' + esc(input.placeholder || '') + '" /></label>';
        }).join('') + '</div>';
      }
      if (question.options && question.options.length) {
        body = '<div class="option-list">' + question.options.map(function (option) {
          return '<label class="option-radio" data-option-label="' + esc(question.id) + ':' + esc(option.value) + '">' +
            '<input type="radio" name="' + esc(question.id) + '" value="' + esc(option.value) + '" />' +
            '<span>' + esc(option.label) + '</span></label>';
        }).join('') + '</div>';
      }
      return (
        '<article class="card question-card" data-question="' + esc(question.id) + '">' +
        '<div class="question-head"><span class="question-index">' + (index + 1) + '</span>' +
        '<div><h3>' + esc(question.title) + '</h3><p>' + esc(question.prompt) + '</p></div></div>' +
        body +
        '<div class="question-actions"><button class="btn btn-soft" type="button" data-check-transfer="' +
        esc(question.id) + '">判定这一题</button></div>' +
        '<div data-feedback="' + esc(question.id) + '"></div>' +
        '</article>'
      );
    }).join('');
  }

  function bindTransfer() {
    document.addEventListener('click', function (event) {
      if (event.target.closest('[data-check-transfer]')) {
        checkTransfer();
      }
    });
    $('#transferResetBtn').addEventListener('click', resetTransfer);
    $('#transferDemoBtn').addEventListener('click', fillTransferDemo);
  }

  function gatherTransfer() {
    function inputValue(key) {
      var input = document.querySelector('[data-transfer-input="' + key + '"]');
      return input ? input.value.trim() : '';
    }
    function checkedValue(name) {
      var input = document.querySelector('input[name="' + name + '"]:checked');
      return input ? input.value : '';
    }
    return {
      q1_increment: inputValue('increment'),
      q1_growth: inputValue('growth'),
      q2: checkedValue('q2'),
      q3: checkedValue('q3')
    };
  }

  async function checkTransfer() {
    var payload = gatherTransfer();
    try {
      var data = await postJSON('/api/transfer/check', payload);
      renderTransferFeedback(data);
      state.transferDone = true;
    } catch (error) {
      appendNotice('迁移测试判定失败：' + error.message, true);
    }
  }

  function renderTransferFeedback(data) {
    (data.results || []).forEach(function (result) {
      var holder = document.querySelector('[data-feedback="' + result.id + '"]');
      if (!holder) return;
      holder.innerHTML =
        '<div class="question-feedback ' + (result.correct ? 'ok' : 'bad') + '">' +
        '<strong>' + (result.correct ? '✓ 正确' : '✗ 还差一步') + '</strong>' +
        '<span>' + esc(result.detail) + '</span>' +
        '<p class="answer-line">参考答案：' + esc(result.answer) + '</p>' +
        '<p class="answer-line">依据：' + esc(result.basis) + '</p>' +
        '</div>';
    });

    // 选项着色
    ['q2', 'q3'].forEach(function (name) {
      var result = (data.results || []).filter(function (item) { return item.id === name; })[0];
      if (!result) return;
      $all('[data-option-label^="' + name + ':"]').forEach(function (label) {
        label.classList.remove('correct', 'wrong');
        var radio = label.querySelector('input');
        if (!radio || !radio.checked) return;
        label.classList.add(result.correct ? 'correct' : 'wrong');
      });
      var correctOption = (data.results || []).filter(function (item) { return item.id === name; })[0];
      if (correctOption) {
        // 标出正确选项，方便对照
        var answerKey = name === 'q2' ? 'B' : 'C';
        var correctLabel = document.querySelector('[data-option-label="' + name + ':' + answerKey + '"]');
        if (correctLabel) correctLabel.classList.add('correct');
      }
    });

    var resultBox = $('#campusResult');
    var score = data.correct_count || 0;
    var summary =
      score === 3
        ? '三项都用了同一套方法：同范围比较、分母取对、缺失数据不硬凑。方法能从深圳材料迁移到陌生材料。'
        : score === 2
          ? '两项正确，一项还差一步。对照上方判定依据，看是哪一步被带偏了。'
          : '先回到材料：甲覆盖全馆，乙只覆盖自助服务台；册次不是人数。';
    resultBox.innerHTML =
      '<div class="campus-score"><div class="score">' + score + '/3</div>' +
      '<p>' + esc(summary) + '</p></div>';
    resultBox.hidden = false;
    scrollTo(resultBox);
  }

  function fillTransferDemo() {
    var increment = document.querySelector('[data-transfer-input="increment"]');
    var growth = document.querySelector('[data-transfer-input="growth"]');
    if (increment) increment.value = '250';
    if (growth) growth.value = '25';
    var q2 = document.querySelector('input[name="q2"][value="B"]');
    var q3 = document.querySelector('input[name="q3"][value="C"]');
    if (q2) q2.checked = true;
    if (q3) q3.checked = true;
    checkTransfer();
  }

  function resetTransfer() {
    $all('[data-transfer-input]').forEach(function (input) { input.value = ''; });
    $all('input[type="radio"]').forEach(function (radio) { radio.checked = false; });
    $all('[data-option-label]').forEach(function (label) { label.classList.remove('correct', 'wrong'); });
    $all('[data-feedback]').forEach(function (holder) { holder.innerHTML = ''; });
    $('#campusResult').hidden = true;
    $('#campusResult').innerHTML = '';
    state.transferDone = false;
  }

  // ------------------------------------------------------------------
  // 方法页
  // ------------------------------------------------------------------

  function renderMethod(corpus, health) {
    var method = corpus.method || {};
    $('#methodWhy').textContent = method.why || '';
    if (method.zhihu_question) {
      $('#zhihuLink').innerHTML =
        '<span>' + esc(method.zhihu_question.text) + '</span>' +
        '<a href="' + esc(method.zhihu_question.url) + '" target="_blank" rel="noopener">打开知乎讨论 ↗</a>';
    }

    $('#methodSources').innerHTML = Object.keys(corpus.sources).map(function (id) {
      var source = corpus.sources[id];
      var statusClass = source.status === 'link_broken' ? 'warn' : source.status === 'synthetic' ? 'syn' : 'ok';
      var quotes = source.quotes.map(function (quote) {
        return '<blockquote class="quote">' + highlightQuote(quote.text, quote.highlights) +
          (quote.note ? '<p class="evidence-note">' + esc(quote.note) + '</p>' : '') + '</blockquote>';
      }).join('');
      return (
        '<article class="source-card">' +
        '<div class="source-card-head"><span class="src-badge ' + esc(source.tone) + '">' + esc(source.badge) + '</span>' +
        '<h4>' + esc(source.title) + '</h4></div>' +
        quotes +
        '<div class="source-card-meta"><span>' + esc(source.org) + '</span>' +
        '<span>' + esc(source.published) + '</span>' +
        '<span>' + esc(source.locator) + '</span>' +
        (source.url ? '<a href="' + esc(source.url) + '" target="_blank" rel="noopener">原文链接 ↗</a>' : '') +
        '</div>' +
        '<div class="source-status ' + statusClass + '">' + esc(source.status_note) + '</div>' +
        '</article>'
      );
    }).join('');

    $('#principleList').innerHTML = (method.principles || []).map(function (item) {
      return '<li>' + esc(item) + '</li>';
    }).join('');
    $('#limitsList').innerHTML = (method.limits || []).map(function (item) {
      return '<li>' + esc(item) + '</li>';
    }).join('');
  }

  // ------------------------------------------------------------------
  // 复制
  // ------------------------------------------------------------------

  function copyText(button, text) {
    function done() {
      var old = button.textContent;
      button.textContent = '已复制';
      button.classList.add('done');
      setTimeout(function () {
        button.textContent = old;
        button.classList.remove('done');
      }, 1600);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () {
        fallbackCopy(text);
        done();
      });
    } else {
      fallbackCopy(text);
      done();
    }
  }

  function fallbackCopy(text) {
    var textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.top = '-9999px';
    document.body.appendChild(textarea);
    textarea.select();
    try { document.execCommand('copy'); } catch (error) { /* ignore */ }
    document.body.removeChild(textarea);
  }
})();
