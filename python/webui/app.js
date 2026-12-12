/* Рантайм web-UI: мост к Python, опрос состояния и события.
   Дерево приходит из Python, здесь доставка кликов/ввода, точечное обновление
   статусов и отрисовка SVG-линий схемы (порт dashboard.js образца). */
(function () {
  "use strict";

  var app = document.getElementById("app");

  var profileFilter = "all";

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function scrollTop() {
    var view = document.querySelector(".view");
    return view ? view.scrollTop : 0;
  }

  function apply(doc, keepScroll) {
    if (!doc || !doc.html) return;
    var top = keepScroll ? scrollTop() : 0;
    document.documentElement.dataset.theme = doc.theme || "dark";
    app.innerHTML = doc.html;
    if (document.querySelector("[data-filter]")) applyProfileFilter(profileFilter);
    var view = document.querySelector(".view");
    if (view) view.scrollTop = top;
    var input = document.getElementById("paletteInput");
    if (input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
    scheduleDraw();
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

  function setAll(selector, keys, fn) {
    for (var key in keys) {
      var nodes = document.querySelectorAll('[data-k="' + key + '"]');
      for (var i = 0; i < nodes.length; i++) fn(nodes[i], keys[key]);
    }
  }

  function patch(snap) {
    if (!snap) return;
    if (snap.text) setAll("text", snap.text, function (el, value) {
      if (el.textContent !== value) el.textContent = value;
    });
    if (snap.color) setAll("color", snap.color, function (el, value) { el.style.color = value; });
    if (snap.bg) setAll("bg", snap.bg, function (el, value) { el.style.background = value; });
    if (snap.border) setAll("border", snap.border, function (el, value) {
      el.style.borderColor = value;
    });
    if (snap.value) setAll("value", snap.value, function (el, value) {
      if (el.value !== value) el.value = value;
    });
    if (snap.hidden) {
      for (var h = 0; h < snap.hidden.length; h++) {
        var nodes = document.querySelectorAll('[data-k="' + snap.hidden[h] + '"]');
        for (var i = 0; i < nodes.length; i++) nodes[i].classList.add("hidden");
      }
    }
    if (snap.shown) {
      for (var s = 0; s < snap.shown.length; s++) {
        var shown = document.querySelectorAll('[data-k="' + snap.shown[s] + '"]');
        for (var j = 0; j < shown.length; j++) shown[j].classList.remove("hidden");
      }
    }
  }

  async function call(name, args) {
    var p = api();
    if (!p) return null;
    try {
      var res = await p.call(name, args || []);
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
      scheduleDraw();
      return res;
    } catch (e) {
      return null;
    }
  }

  function toast(message) {
    if (!message) return;
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = message;
    el.className = "toast toast--warn";
    el.hidden = false;
    clearTimeout(toast._timer);
    toast._timer = setTimeout(function () { el.hidden = true; }, 3500);
  }

  function argsOf(el) {
    if (!el.dataset.args) return [];
    try {
      return JSON.parse(el.dataset.args);
    } catch (err) {
      return [];
    }
  }

  // Клиентский фильтр карточек профилей: раньше чипы с data-filter ничего не делали.
  function applyProfileFilter(key) {
    profileFilter = key || "all";
    var chips = document.querySelectorAll("[data-filter]");
    for (var i = 0; i < chips.length; i++) {
      var active = chips[i].dataset.filter === key;
      chips[i].setAttribute("aria-pressed", active ? "true" : "false");
      chips[i].classList.toggle("is-active", active);
    }
    var cards = document.querySelectorAll("[data-card]");
    var shown = 0;
    for (var j = 0; j < cards.length; j++) {
      var card = cards[j];
      var kind = card.dataset.kind || "";
      var vpn = card.dataset.vpn === "1";
      // Ключи чипов латиницей, а вид карточки — по-русски.
      var kinds = {video: "видео", voice: "голос", games: "игра"};
      var visible = key === "all" || (kinds[key] && kind === kinds[key]) ||
                    (key === "vpn" && vpn);
      card.style.display = visible ? "" : "none";
      if (visible) shown++;
    }
    var counter = document.getElementById("profiles-count");
    if (counter && counter.dataset.total) {
      counter.textContent = "показано " + shown + " из " + counter.dataset.total;
    }
  }

  document.addEventListener("click", function (e) {
    var chip = e.target && e.target.closest ? e.target.closest("[data-filter]") : null;
    if (!chip) return;
    e.preventDefault();
    applyProfileFilter(chip.dataset.filter || "all");
  });

  app.addEventListener("click", function (e) {
    var el = e.target.closest("[data-a]");
    if (!el) return;
    if (el.tagName === "SELECT") return;
    if (el.tagName === "INPUT" && el.type === "checkbox") {
      e.preventDefault();
      call(el.dataset.a, argsOf(el));
      return;
    }
    e.preventDefault();
    call(el.dataset.a, argsOf(el));
  });

  app.addEventListener("change", function (e) {
    var el = e.target.closest("select[data-a]");
    if (el) {
      call(el.dataset.a, argsOf(el).concat([el.value]));
      return;
    }
    var box = e.target.closest("input[type=radio][data-a]");
    if (box) call(box.dataset.a, argsOf(box));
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
    } else if (e.key === "Enter" || e.key === " ") {
      var target = e.target;
      if (!target || !target.closest) return;
      if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return;
      var el = target.closest("[data-a]");
      if (!el) return;
      e.preventDefault();
      el.click();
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

  document.addEventListener("input", function (e) {
    if (!e.target || e.target.id !== "settings-search") return;
    var query = String(e.target.value || "").toLowerCase();
    var sections = document.querySelectorAll("[data-settings-section]");
    for (var i = 0; i < sections.length; i++) {
      var text = String(sections[i].textContent || "").toLowerCase();
      sections[i].style.display = (!query || text.indexOf(query) >= 0) ? "" : "none";
    }
  });

  /* ---- схема подключения: линии между узлами (порт dashboard.js) ---- */

  var drawFrame = 0;

  function scheduleDraw() {
    if (drawFrame) return;
    drawFrame = window.requestAnimationFrame(function () {
      drawFrame = 0;
      drawMap();
    });
  }

  function shiftY(element, delta) {
    if (!element || !delta) return;
    var y = (element._shiftY || 0) + delta;
    element._shiftY = y;
    element.style.transform = Math.abs(y) > 0.5 ? "translateY(" + y.toFixed(1) + "px)" : "";
  }

  function clearShifts(root) {
    var nodes = root.querySelectorAll(".map-chip, .map-tun-panel");
    for (var i = 0; i < nodes.length; i++) {
      nodes[i]._shiftY = 0;
      nodes[i].style.transform = "";
    }
  }

  function drawMap() {
    var svg = document.getElementById("dash-lines");
    var map = svg ? svg.closest(".map") : null;
    if (!svg || !map) return;
    clearShifts(map);
    if (!svg.getClientRects().length) return;
    var width = map.clientWidth;
    var height = map.clientHeight;
    if (width < 2 || height < 2) return;
    var base = map.getBoundingClientRect();
    var rectOf = function (el) {
      if (!el) return null;
      var box = el.getBoundingClientRect();
      return {
        left: box.left - base.left, top: box.top - base.top,
        right: box.right - base.left, bottom: box.bottom - base.top,
        cx: (box.left + box.right) / 2 - base.left,
        cy: (box.top + box.bottom) / 2 - base.top,
        width: box.width
      };
    };
    var rect = function (id) { return rectOf(document.getElementById(id)); };
    var wan = rect("dash-node-wan");
    var tun = rect("dash-node-tun");
    var branches = [
      ["direct", "dash-node-direct", "dash-chip-direct"],
      ["zapret", "dash-node-zapret", "dash-chip-zapret"],
      ["vpn", "dash-node-vpn", "dash-chip-vpn"],
      ["tgws", "dash-node-tgws", "dash-chip-tgws"]
    ].map(function (item) {
      var node = rect(item[1]);
      var el = document.getElementById(item[1]);
      return {
        owner: item[0], box: node, chipId: item[2],
        active: !!(el && el.classList.contains("is-active"))
      };
    }).filter(function (item) { return item.box; });
    if (!wan || !branches.length) return;

    var chipLefts = branches.map(function (item) {
      var chip = rect(item.chipId);
      return chip ? chip.left : 0;
    }).filter(function (value) { return value > 0; });
    if (!chipLefts.length) return;
    var chipLeft = Math.min.apply(null, chipLefts);
    var spine = chipLeft - 20;
    var spineBottom = Math.max.apply(null, branches.map(function (item) { return item.box.cy; }));

    function n(value) { return Number(value).toFixed(1); }
    function line(d, extra) {
      return '<path class="map-line' + (extra ? " " + extra : "") + '" d="' + d + '"/>';
    }
    var parts = [
      line("M " + n(wan.right) + " " + n(wan.cy) + " L " + n(spine) + " " + n(wan.cy)),
      line("M " + n(spine) + " " + n(wan.cy) + " L " + n(spine) + " " + n(spineBottom))
    ];
    branches.forEach(function (item) {
      var flow = item.owner === "direct" || item.active;
      var tone = item.owner === "direct"
        ? "map-line--direct" + (item.active ? " is-active" : "") + (flow ? " map-line--flow" : "")
        : (item.active ? "is-active" : "is-muted") + (flow ? " map-line--flow" : "");
      parts.push(line("M " + n(spine) + " " + n(item.box.cy) + " L " + n(item.box.left) + " "
        + n(item.box.cy), tone));
      var chipEl = document.getElementById(item.chipId);
      var chipBox = rectOf(chipEl);
      if (chipBox) shiftY(chipEl, item.box.cy - chipBox.cy);
    });

    if (tun) {
      var tunEl = document.getElementById("dash-node-tun");
      var tunActive = !!(tunEl && tunEl.classList.contains("is-active"));
      var tunTone = tunActive ? "is-active map-line--flow" : "is-muted";
      parts.push(line("M " + n(wan.cx) + " " + n(wan.bottom) + " L " + n(wan.cx) + " " + n(tun.cy)
        + " L " + n(tun.left) + " " + n(tun.cy), tunTone));
      var panel = document.querySelector(".map-tun-panel");
      var tunChip = rectOf(document.getElementById("dash-chip-tun"));
      if (panel && tunChip) shiftY(panel, tun.cy - tunChip.cy);
    }

    var ownerNodes = {};
    branches.forEach(function (item) { ownerNodes[item.owner] = item; });
    var cards = document.querySelectorAll(".map-dest[data-owner]");
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      var owner = card.dataset.owner;
      var node = ownerNodes[owner];
      var box = rectOf(card);
      if (!node || !box || box.width < 2) continue;
      var elbow = Math.max(node.box.right + 6, box.left - 14);
      var d = "M " + n(node.box.right) + " " + n(node.box.cy) + " L " + n(elbow) + " "
        + n(node.box.cy) + " L " + n(elbow) + " " + n(box.cy) + " L " + n(box.left) + " "
        + n(box.cy);
      var tone = owner === "direct" ? "map-line--dest"
        : "map-line--dest" + (node.active ? " is-active" : " is-muted");
      parts.push('<path class="map-line ' + tone + '" data-owner="' + owner + '" d="' + d + '"/>');
    }

    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    svg.innerHTML = parts.join("");
  }

  window.addEventListener("resize", function () {
    scheduleDraw();
    var p = api();
    if (p) p.call("resized", [window.innerWidth, window.innerHeight]).catch(function () {});
  });

  async function tick() {
    var p = api();
    if (!p) return;
    try {
      var snap = await p.tick();
      patch(snap);
      if (snap && snap.render) await render(true);
      else scheduleDraw();
    } catch (e) {
      /* окно закрывается */
    }
  }

  async function boot() {
    await render(false);
    scheduleDraw();
    if (!api()) return; // статическая отрисовка (демо/скриншот): только схема
    setInterval(tick, 1000);
    api().call("ready", []).catch(function () {});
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
