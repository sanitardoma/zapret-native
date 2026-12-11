/* Рантайм web-UI: мост к Python, опрос состояния и события.
   Структура дерева приходит из Python (порт native/src/Screens.cs),
   здесь только доставка кликов, ввод и точечное обновление статусов. */
(function () {
  "use strict";

  var app = document.getElementById("app");
  var pending = null;

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  /* Окно создаётся в физических пикселях (DIP × DPI), поэтому CSS-пиксель
     уже равен WPF DIP: масштабировать страницу не нужно. */
  function zoom() {}

  function scrollTop() {
    var el = document.querySelector(".content");
    return el ? el.scrollTop : 0;
  }

  function apply(doc, keepScroll) {
    if (!doc || !doc.html) return;
    var top = keepScroll ? scrollTop() : 0;
    document.documentElement.dataset.theme = doc.theme || "dark";
    app.innerHTML = doc.html;
    var content = document.querySelector(".content");
    if (content) content.scrollTop = top;
    var input = document.getElementById("paletteInput");
    if (input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }

  async function render(keepScroll) {
    var p = api();
    if (!p) return;
    try {
      apply(await p.render(), keepScroll);
    } catch (e) {
      /* окно закрывается — молча */
    }
  }

  function patch(snap) {
    if (!snap) return;
    if (snap.text) {
      for (var key in snap.text) {
        var el = document.querySelector('[data-k="' + key + '"]');
        if (el && el.textContent !== snap.text[key]) el.textContent = snap.text[key];
      }
    }
    if (snap.color) {
      for (var ckey in snap.color) {
        var cel = document.querySelector('[data-k="' + ckey + '"]');
        if (cel) cel.style.color = snap.color[ckey];
      }
    }
    if (snap.fg) {
      for (var fkey in snap.fg) {
        var fel = document.querySelector('[data-k="' + fkey + '"]');
        if (fel) fel.style.color = snap.fg[fkey];
      }
    }
    if (snap.bg) {
      for (var bkey in snap.bg) {
        var bel = document.querySelector('[data-k="' + bkey + '"]');
        if (bel) bel.style.background = snap.bg[bkey];
      }
    }
    if (snap.border) {
      for (var rkey in snap.border) {
        var rel = document.querySelector('[data-k="' + rkey + '"]');
        if (rel) rel.style.borderColor = snap.border[rkey];
      }
    }
    if (snap.stroke) {
      for (var skey in snap.stroke) {
        var sel = document.querySelector('[data-k="' + skey + '"]');
        if (!sel) continue;
        var shapes = sel.tagName === "svg" ? sel.querySelectorAll("path") : sel.querySelectorAll("svg path");
        for (var i = 0; i < shapes.length; i++) shapes[i].setAttribute("stroke", snap.stroke[skey]);
      }
    }
    if (snap.value) {
      for (var vkey in snap.value) {
        var vel = document.querySelector('[data-k="' + vkey + '"]');
        if (vel && vel.value !== snap.value[vkey]) vel.value = snap.value[vkey];
      }
    }
    if (snap.width) {
      for (var wkey in snap.width) {
        var wel = document.querySelector('[data-k="' + wkey + '"]');
        if (wel) wel.style.width = snap.width[wkey];
      }
    }
    if (snap.hidden) {
      for (var h = 0; h < snap.hidden.length; h++) {
        var hel = document.querySelector('[data-k="' + snap.hidden[h] + '"]');
        if (hel) hel.classList.add("hidden");
      }
    }
    if (snap.shown) {
      for (var s = 0; s < snap.shown.length; s++) {
        var sh = document.querySelector('[data-k="' + snap.shown[s] + '"]');
        if (sh) sh.classList.remove("hidden");
      }
    }
  }

  async function call(name, args) {
    var p = api();
    if (!p) return null;
    if (pending) return pending;
    try {
      pending = p.call(name, args || []);
      var res = await pending;
      pending = null;
      // C# спрашивает подтверждение через MessageBox; здесь — через confirm().
      if (res && res.confirm) {
        if (window.confirm(res.confirm.text)) await call(res.confirm.action, []);
        return res;
      }
      if (res && res.error) {
        toast(res.error);
        return res;
      }
      if (res && res.render) {
        await render(!(res && res.reset_scroll));
      } else if (res && res.keep_scroll) {
        await render(true);
      }
      if (res && res.snap) patch(res.snap);
      return res;
    } catch (e) {
      pending = null;
      return null;
    }
  }

  function toast(message) {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.toast) {
      window.pywebview.api.toast(message).catch(function () {});
    }
  }

  app.addEventListener("click", function (e) {
    var el = e.target.closest("[data-a]");
    if (!el) return;
    e.preventDefault();
    var args = [];
    if (el.dataset.args) {
      try {
        args = JSON.parse(el.dataset.args);
      } catch (err) {
        args = [];
      }
    }
    call(el.dataset.a, args);
  });

  app.addEventListener("input", function (e) {
    var el = e.target.closest("[data-in]");
    if (!el) return;
    clearTimeout(el._timer);
    el._timer = setTimeout(function () {
      var p = api();
      if (p) p.call("set_text", [el.dataset.in, el.value]).catch(function () {});
    }, 350);
  });

  app.addEventListener("change", function (e) {
    var el = e.target.closest("[data-ch]");
    if (!el) return;
    var p = api();
    if (p) p.call("set_text", [el.dataset.ch, el.value]).catch(function () {});
  });

  var dragState = null;
  var resizeState = null;
  function ratio() { return window.devicePixelRatio || 1; }
  app.addEventListener("mousedown", function (e) {
    if (e.button !== 0) return;
    var handle = e.target.closest("[data-resize]");
    var bar = e.target.closest("[data-drag]");
    if (!handle && !bar) return;
    var p = api();
    if (!p) return;
    e.preventDefault();
    p.call("window_rect", []).then(function (rect) {
      if (handle) {
        resizeState = { edge: handle.dataset.resize, x: e.screenX, y: e.screenY,
                        w: rect.width, h: rect.height };
      } else {
        dragState = { x: e.screenX, y: e.screenY, left: rect.left, top: rect.top };
      }
    }).catch(function () {});
  });
  document.addEventListener("mousemove", function (e) {
    var p = api();
    if (!p) return;
    var k = ratio();
    if (dragState) {
      p.call("move_window", [Math.round(dragState.left + (e.screenX - dragState.x) * k),
                             Math.round(dragState.top + (e.screenY - dragState.y) * k)])
        .catch(function () {});
    } else if (resizeState) {
      var width = resizeState.w;
      var height = resizeState.h;
      if (resizeState.edge.indexOf("r") >= 0) width = resizeState.w + (e.screenX - resizeState.x) * k;
      if (resizeState.edge.indexOf("b") >= 0) height = resizeState.h + (e.screenY - resizeState.y) * k;
      p.call("resize_window", [Math.round(width), Math.round(height)]).catch(function () {});
    }
  });
  document.addEventListener("mouseup", function () {
    dragState = null;
    resizeState = null;
  });
  app.addEventListener("dblclick", function (e) {
    if (!e.target.closest("[data-drag]")) return;
    call("maximize", []);
  });

  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) {
      e.preventDefault();
      call("show_palette", []);
    } else if (e.key === "Escape") {
      call("escape", []);
    } else if (e.target && e.target.id === "paletteInput") {
      if (e.key === "Enter") {
        e.preventDefault();
        call("palette_enter", []);
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        call("palette_move", [e.key === "ArrowDown" ? 1 : -1]);
      }
    }
  });

  var paletteTimer = null;
  document.addEventListener("input", function (e) {
    if (!e.target || e.target.id !== "paletteInput") return;
    clearTimeout(paletteTimer);
    var value = e.target.value;
    paletteTimer = setTimeout(function () {
      call("palette_filter", [value]);
    }, 120);
  });

  async function tick() {
    var p = api();
    if (!p) return;
    try {
      var snap = await p.tick();
      patch(snap);
      if (snap && snap.render) await render(true);
    } catch (e) {
      /* окно закрывается */
    }
  }

  async function boot() {
    zoom();
    window.addEventListener("resize", function () {
      var p = api();
      if (p) p.call("resized", [window.innerWidth, window.innerHeight]).catch(function () {});
    });
    app.addEventListener("dblclick", function (e) {
      var p = api();
      if (p && e.target.closest("[data-drag]")) p.call("maximize", []).catch(function () {});
    });
    await render(false);
    setInterval(tick, 1000);
    var p = api();
    if (p) p.call("ready", []).catch(function () {});
  }

  if (window.pywebview) {
    boot();
  } else {
    window.addEventListener("pywebviewready", boot);
    setTimeout(function () {
      if (!window.pywebview) boot();
    }, 900);
  }
})();

  // Клавиатура: элементы с data-a получают tabindex и срабатывают по Enter/Space.
  function armKeyboard() {
    var nodes = document.querySelectorAll('[data-a]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') continue;
      if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
    }
  }

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    var target = event.target;
    if (!target || !target.closest) return;
    if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA') return;
    var el = target.closest('[data-a]');
    if (!el) return;
    event.preventDefault();
    el.click();
  });

  // Поиск по настройкам: скрываем секции без совпадения.
  document.addEventListener('input', function (event) {
    if (!event.target || event.target.id !== 'settings-search') return;
    var query = String(event.target.value || '').toLowerCase();
    var sections = document.querySelectorAll('[data-settings-section]');
    for (var i = 0; i < sections.length; i++) {
      var text = String(sections[i].textContent || '').toLowerCase();
      sections[i].style.display = (!query || text.indexOf(query) >= 0) ? '' : 'none';
    }
  });

  var keyboardTimer = null;
  var keyboardObserver = new MutationObserver(function () {
    clearTimeout(keyboardTimer);
    keyboardTimer = setTimeout(armKeyboard, 60);
  });
  keyboardObserver.observe(document.body, { childList: true, subtree: true });