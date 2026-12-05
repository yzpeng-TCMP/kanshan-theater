/* 《立场人生》模拟小剧场前端交互：开演幕布收尾、切幕 GIF 插播调度与候场进度轮询 */
(function () {
  var reducedMotion =
    window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function initCurtainOverlay() {
    var curtain = document.querySelector('[data-curtain-overlay]');
    if (!curtain) return;

    function finishCurtain() {
      curtain.classList.add('is-done');
      curtain.setAttribute('aria-hidden', 'true');
    }

    if (reducedMotion) {
      finishCurtain();
      return;
    }

    var skipBtn = curtain.querySelector('[data-curtain-skip]');
    if (skipBtn) {
      skipBtn.addEventListener('click', finishCurtain);
    }

    var leftPanel = curtain.querySelector('.curtain-panel-left');
    if (leftPanel) {
      leftPanel.addEventListener('animationend', finishCurtain, { once: true });
    }
    window.setTimeout(finishCurtain, 1500);
  }

  function loadTransitionsMap() {
    var el = document.getElementById('theater-transitions-data');
    if (!el) return {};
    try {
      return JSON.parse(el.textContent || '{}');
    } catch (_err) {
      return {};
    }
  }

  function initTransitionInterlude() {
    var overlay = document.getElementById('theater-transition-overlay');
    if (!overlay) return;

    var transitions = loadTransitionsMap();
    var gifEl = overlay.querySelector('[data-transition-gif]');
    var placeholderEl = overlay.querySelector('[data-transition-placeholder]');
    var captionEl = overlay.querySelector('[data-transition-caption]');
    var slotNoteEl = overlay.querySelector('[data-transition-slot-note]');
    var skipBtn = overlay.querySelector('[data-transition-skip]');

    var activeTimer = null;
    var activeCallback = null;

    function resetOverlay() {
      if (activeTimer) {
        window.clearTimeout(activeTimer);
        activeTimer = null;
      }
      activeCallback = null;
      overlay.setAttribute('hidden', 'hidden');
      if (gifEl) {
        gifEl.setAttribute('hidden', 'hidden');
        gifEl.removeAttribute('src');
      }
      if (placeholderEl) {
        placeholderEl.removeAttribute('hidden');
      }
    }

    function completeTransition() {
      var cb = activeCallback;
      resetOverlay();
      if (typeof cb === 'function') {
        cb();
      }
    }

    function playTransition(slotId, onComplete) {
      var spec = transitions[slotId];
      if (!spec || reducedMotion) {
        onComplete();
        return;
      }
      if (activeTimer) {
        window.clearTimeout(activeTimer);
      }
      activeCallback = onComplete;

      if (captionEl) {
        captionEl.textContent = spec.caption || '正在进入下一幕……';
      }
      if (gifEl && placeholderEl) {
        if (spec.url) {
          gifEl.src = spec.url;
          gifEl.alt = spec.alt || slotId;
          gifEl.removeAttribute('hidden');
          placeholderEl.setAttribute('hidden', 'hidden');
          if (slotNoteEl) {
            slotNoteEl.textContent = '';
          }
        } else {
          gifEl.setAttribute('hidden', 'hidden');
          placeholderEl.removeAttribute('hidden');
          if (slotNoteEl) {
            slotNoteEl.textContent = '已预留 GIF 槽位：' + slotId;
          }
        }
      }

      overlay.removeAttribute('hidden');
      var duration = Number(spec.duration_ms) || 1350;
      activeTimer = window.setTimeout(completeTransition, duration);
    }

    if (skipBtn) {
      skipBtn.addEventListener('click', completeTransition);
    }

    document.addEventListener('click', function (event) {
      var previewBtn = event.target.closest('[data-preview-transition-slot]');
      if (previewBtn) {
        var previewSlot = previewBtn.getAttribute('data-preview-transition-slot');
        playTransition(previewSlot, function () {});
        return;
      }

      var link = event.target.closest('a[data-transition-slot]');
      if (link) {
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey
        ) {
          return;
        }
        var linkSlot = link.getAttribute('data-transition-slot');
        if (!linkSlot || !transitions[linkSlot] || reducedMotion) return;
        event.preventDefault();
        playTransition(linkSlot, function () {
          window.location.assign(link.href);
        });
        return;
      }

      var submitBtn = event.target.closest('button[data-transition-slot]');
      if (submitBtn && submitBtn.form) {
        submitBtn.form._lastTransitionSubmitter = submitBtn;
      }
    });

    document.addEventListener('submit', function (event) {
      var form = event.target;
      if (!form || form.dataset.transitionBypass === '1') return;

      var submitter = event.submitter || form._lastTransitionSubmitter;
      if (!submitter) return;
      var slotId = submitter.getAttribute('data-transition-slot');
      if (!slotId || !transitions[slotId] || reducedMotion) return;

      event.preventDefault();

      if (submitter.name) {
        var hidden = form.querySelector('input[data-transition-hidden="1"]');
        if (!hidden) {
          hidden = document.createElement('input');
          hidden.type = 'hidden';
          hidden.setAttribute('data-transition-hidden', '1');
          form.appendChild(hidden);
        }
        hidden.name = submitter.name;
        hidden.value = submitter.value;
      }

      var allButtons = form.querySelectorAll('button[type="submit"]');
      for (var i = 0; i < allButtons.length; i++) {
        allButtons[i].disabled = true;
      }

      playTransition(slotId, function () {
        form.dataset.transitionBypass = '1';
        form.submit();
      });
    });

    window.addEventListener('pageshow', function () {
      resetOverlay();
      var forms = document.querySelectorAll('form');
      for (var i = 0; i < forms.length; i++) {
        delete forms[i].dataset.transitionBypass;
        var btns = forms[i].querySelectorAll('button[type="submit"]');
        for (var j = 0; j < btns.length; j++) {
          btns[j].disabled = false;
        }
      }
    });

    return {
      playTransition: playTransition,
    };
  }

  function initWaitingMonitor(transitionApi) {
    var box = document.querySelector('[data-waiting-monitor]');
    if (!box) return;

    var elapsedEl = box.querySelector('[data-waiting-elapsed]');
    var phaseEl = box.querySelector('[data-waiting-phase]');
    var overtimeEl = box.querySelector('[data-waiting-overtime]');
    var stepDots = box.querySelectorAll('[data-waiting-step]');

    var isPreview = box.getAttribute('data-is-preview') === '1';
    var initialStatus = box.getAttribute('data-initial-status') || '';
    var pollUrl = box.getAttribute('data-poll-url') || '';
    var fallbackResultUrl = box.getAttribute('data-result-url') || '';
    var readySlot = box.getAttribute('data-ready-transition-slot') || 'enter_act1';

    var POLL_INTERVAL_MS = 2500;
    var TERMINAL_STATUSES = {
      ready: true,
      insufficient_material: true,
      error: true,
    };

    var startedAt = Date.now();
    var elapsedTimer = null;
    var pollTimer = null;
    var stopped = false;
    var inFlight = false;

    function formatTwoDigits(sec) {
      return sec < 10 ? '0' + sec : String(sec);
    }

    function resolvePhase(sec) {
      if (sec < 8) {
        return {
          index: 0,
          text: '正在梳理知乎当事人的处境与时间线…',
        };
      }
      if (sec < 20) {
        return {
          index: 1,
          text: 'AI 正在推演第一幕取舍与第二幕后续分支…',
        };
      }
      return {
        index: 2,
        text: '正在独立复核出处与防剧透规则，马上开场…',
      };
    }

    function renderWaitingProgress() {
      if (stopped) return;
      var elapsedSec = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      var phase = resolvePhase(elapsedSec);

      if (elapsedEl) {
        elapsedEl.textContent =
          '已思考 ' + formatTwoDigits(elapsedSec) + ' 秒 / 预计约 30 秒';
      }
      if (phaseEl) {
        phaseEl.textContent = phase.text;
      }
      for (var i = 0; i < stepDots.length; i++) {
        var dot = stepDots[i];
        var isActive = i <= phase.index;
        var isCurrent = i === phase.index;
        dot.classList.toggle('is-active', isActive);
        dot.classList.toggle('is-current', isCurrent);
      }
      if (overtimeEl) {
        if (elapsedSec >= 45) {
          overtimeEl.removeAttribute('hidden');
        } else {
          overtimeEl.setAttribute('hidden', 'hidden');
        }
      }
    }

    function stopTimers() {
      stopped = true;
      if (elapsedTimer) {
        window.clearInterval(elapsedTimer);
        elapsedTimer = null;
      }
      if (pollTimer) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
    }

    function navigateWithStatus(status, targetUrl) {
      if (!targetUrl) return;
      stopTimers();
      if (status === 'ready') {
        if (phaseEl) {
          phaseEl.textContent = '剧本已准备就绪，即将开场…';
        }
        if (transitionApi && typeof transitionApi.playTransition === 'function') {
          transitionApi.playTransition(readySlot, function () {
            window.location.assign(targetUrl);
          });
          return;
        }
      } else if (phaseEl) {
        phaseEl.textContent = '已取得最新状态，正在跳转…';
      }
      window.location.assign(targetUrl);
    }

    function scheduleNextPoll() {
      if (stopped || isPreview || !pollUrl || typeof window.fetch !== 'function') {
        return;
      }
      pollTimer = window.setTimeout(pollOnce, POLL_INTERVAL_MS);
    }

    function pollOnce() {
      if (stopped || inFlight || isPreview || !pollUrl) return;
      inFlight = true;
      window
        .fetch(pollUrl, {
          method: 'GET',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { Accept: 'application/json' },
        })
        .then(function (resp) {
          if (!resp.ok) return null;
          return resp.json();
        })
        .then(function (data) {
          inFlight = false;
          if (stopped) return;
          if (data && data.ok === true && data.status && TERMINAL_STATUSES[data.status]) {
            navigateWithStatus(data.status, data.next_url || fallbackResultUrl);
            return;
          }
          scheduleNextPoll();
        })
        .catch(function () {
          inFlight = false;
          scheduleNextPoll();
        });
    }

    function startMonitor() {
      stopTimers();
      stopped = false;
      inFlight = false;
      startedAt = Date.now();
      renderWaitingProgress();
      elapsedTimer = window.setInterval(renderWaitingProgress, 1000);
      if (!isPreview && pollUrl) {
        if (TERMINAL_STATUSES[initialStatus]) {
          pollTimer = window.setTimeout(pollOnce, 120);
        } else {
          scheduleNextPoll();
        }
      }
    }

    startMonitor();
    window.addEventListener('pagehide', stopTimers);
    window.addEventListener('pageshow', function (event) {
      if (event && event.persisted) {
        startMonitor();
      }
    });
  }

  initCurtainOverlay();
  var transitionApi = initTransitionInterlude();
  initWaitingMonitor(transitionApi);
})();
