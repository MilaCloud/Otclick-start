/*
 * Выпадающие списки в стиле сайта.
 * Настоящий <select> остаётся в DOM (скрыт): страничные скрипты по-прежнему читают
 * и задают select.value, слушают событие change, переключают disabled и подменяют
 * <option>. Скрипт лишь рисует вместо него кнопку и список.
 * Пустые варианты (value="") считаются подсказкой вроде «Переместить в…»
 * и в раскрытом списке не показываются.
 */
(function () {
  "use strict";

  var CHEVRON = '<svg class="icon icon-sm cs-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
  var CHECK = '<svg class="icon icon-sm cs-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>';
  var valueDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  var indexDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "selectedIndex");
  var uid = 0;
  var openInstance = null;

  function enhance(select) {
    if (select.dataset.csReady || select.multiple) return;
    select.dataset.csReady = "1";
    var id = ++uid;

    var wrap = document.createElement("div");
    wrap.className = "cs" + (select.classList.contains("job-move-select") ? " cs--compact" : "");
    var btn = document.createElement("button");
    btn.type = "button";
    btn.id = "cs-btn-" + id;
    btn.className = "cs-btn";
    btn.setAttribute("aria-haspopup", "listbox");
    btn.setAttribute("aria-expanded", "false");
    var text = document.createElement("span");
    text.className = "cs-text";

    var label = select.id ? document.querySelector('label[for="' + select.id + '"]') : null;
    if (label) {
      if (!label.id) label.id = "cs-label-" + id;
      btn.setAttribute("aria-labelledby", label.id + " " + btn.id);
      label.addEventListener("click", function (event) {
        if (!wrap.contains(event.target)) btn.focus();
      });
    } else if (select.getAttribute("aria-label")) {
      var name = document.createElement("span");
      name.className = "sr";
      name.textContent = select.getAttribute("aria-label") + ": ";
      btn.appendChild(name);
    }
    btn.appendChild(text);
    btn.insertAdjacentHTML("beforeend", CHEVRON);

    var list = document.createElement("ul");
    list.className = "cs-list" + (wrap.classList.contains("cs--compact") ? " cs-list--compact" : "");
    list.id = "cs-list-" + id;
    list.setAttribute("role", "listbox");
    list.hidden = true;
    btn.setAttribute("aria-controls", list.id);

    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(btn);
    wrap.appendChild(select);
    select.classList.add("cs-native");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");

    var active = -1;
    var api = { list: list, wrap: wrap, close: close };

    function choices() {
      return Array.prototype.filter.call(select.options, function (o) { return o.value !== "" && !o.hidden; });
    }

    function sync() {
      var current = select.options[select.selectedIndex];
      text.textContent = current ? current.textContent : "";
      btn.classList.toggle("is-placeholder", !current || current.value === "");
      btn.disabled = select.disabled;
    }

    function build() {
      list.textContent = "";
      choices().forEach(function (option, i) {
        var li = document.createElement("li");
        li.className = "cs-opt";
        li.id = list.id + "-" + i;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", String(option.selected));
        li.dataset.index = String(i);
        var span = document.createElement("span");
        span.textContent = option.textContent;
        li.appendChild(span);
        li.insertAdjacentHTML("beforeend", CHECK);
        list.appendChild(li);
      });
    }

    function setActive(i, scroll) {
      var items = list.children;
      if (!items.length) return;
      active = Math.max(0, Math.min(items.length - 1, i));
      Array.prototype.forEach.call(items, function (li, n) { li.classList.toggle("is-active", n === active); });
      btn.setAttribute("aria-activedescendant", items[active].id);
      if (scroll) items[active].scrollIntoView({ block: "nearest" });
    }

    function place() {
      var rect = btn.getBoundingClientRect();
      var gap = 6;
      var below = window.innerHeight - rect.bottom - gap - 8;
      var above = rect.top - gap - 8;
      list.style.width = rect.width + "px";
      list.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - rect.width - 8)) + "px";
      list.style.maxHeight = "260px";
      var height = Math.min(list.scrollHeight, 260);
      var up = height > below && above > below;
      list.style.maxHeight = Math.max(120, Math.min(260, up ? above : below)) + "px";
      height = Math.min(list.scrollHeight, parseInt(list.style.maxHeight, 10));
      list.style.top = (up ? rect.top - gap - height : rect.bottom + gap) + "px";
    }

    function open() {
      if (btn.disabled || !list.hidden) return;
      if (openInstance && openInstance !== api) openInstance.close();
      build();
      // Внутри модального <dialog> список должен находиться в самом диалоге, иначе он окажется под ним.
      (btn.closest("dialog") || document.body).appendChild(list);
      list.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      wrap.classList.add("is-open");
      place();
      var selected = choices().indexOf(select.options[select.selectedIndex]);
      setActive(selected < 0 ? 0 : selected, true);
      openInstance = api;
    }

    function close(focusButton) {
      if (list.hidden) return;
      list.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      btn.removeAttribute("aria-activedescendant");
      wrap.classList.remove("is-open");
      if (list.parentNode) list.parentNode.removeChild(list);
      if (openInstance === api) openInstance = null;
      if (focusButton === true) btn.focus();
    }

    function choose(i) {
      var option = choices()[i];
      if (option && option.value !== select.value) {
        select.value = option.value;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
      sync();
      close(true);
    }

    btn.addEventListener("click", function () { if (list.hidden) open(); else close(); });
    btn.addEventListener("keydown", function (event) {
      var key = event.key;
      if (list.hidden) {
        if (key === "ArrowDown" || key === "ArrowUp" || key === "Enter" || key === " ") {
          event.preventDefault();
          open();
        }
        return;
      }
      if (key === "ArrowDown") { event.preventDefault(); setActive(active + 1, true); }
      else if (key === "ArrowUp") { event.preventDefault(); setActive(active - 1, true); }
      else if (key === "Home") { event.preventDefault(); setActive(0, true); }
      else if (key === "End") { event.preventDefault(); setActive(list.children.length - 1, true); }
      else if (key === "Enter" || key === " ") { event.preventDefault(); choose(active); }
      else if (key === "Escape") { event.preventDefault(); event.stopPropagation(); close(true); }
      else if (key === "Tab") { close(false); }
    });
    list.addEventListener("mousedown", function (event) { event.preventDefault(); });
    list.addEventListener("mousemove", function (event) {
      var li = event.target.closest(".cs-opt");
      if (li) setActive(Number(li.dataset.index), false);
    });
    list.addEventListener("click", function (event) {
      var li = event.target.closest(".cs-opt");
      if (li) choose(Number(li.dataset.index));
    });

    // Скрипты страницы задают значение напрямую (select.value = ...): без события, поэтому перехватываем.
    Object.defineProperty(select, "value", {
      configurable: true,
      get: function () { return valueDesc.get.call(select); },
      set: function (v) { valueDesc.set.call(select, v); sync(); }
    });
    Object.defineProperty(select, "selectedIndex", {
      configurable: true,
      get: function () { return indexDesc.get.call(select); },
      set: function (v) { indexDesc.set.call(select, v); sync(); }
    });
    new MutationObserver(function () { sync(); if (!list.hidden) { build(); place(); } })
      .observe(select, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["disabled", "selected"] });

    sync();
  }

  function enhanceAll(root) {
    if (root.nodeType !== 1) return;
    if (root.tagName === "SELECT") enhance(root);
    Array.prototype.forEach.call(root.querySelectorAll("select"), enhance);
  }

  document.addEventListener("pointerdown", function (event) {
    if (openInstance && !openInstance.wrap.contains(event.target) && !openInstance.list.contains(event.target)) openInstance.close();
  });
  document.addEventListener("scroll", function (event) {
    if (openInstance && !openInstance.list.contains(event.target)) openInstance.close();
  }, true);
  window.addEventListener("resize", function () { if (openInstance) openInstance.close(); });

  enhanceAll(document.body);
  // Списки, которые страница создаёт позже (например, «Переместить в…» на карточках трекера).
  new MutationObserver(function (records) {
    records.forEach(function (record) { Array.prototype.forEach.call(record.addedNodes, enhanceAll); });
  }).observe(document.body, { childList: true, subtree: true });
})();
