/* 《立场人生》模拟小剧场前端交互：开演幕布收尾与切幕 GIF 插播调度 */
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
  }

  initCurtainOverlay();
  initTransitionInterlude();
})();
