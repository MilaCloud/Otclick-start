(function () {
  "use strict";

  var API_URL = "/api/tracker/jobs";
  var STATUS_LABELS = {
    planned: "Планирую",
    sent: "Отклик отправлен",
    interview: "Интервью",
    result: "Результат"
  };
  var jobs = [];
  var dialog = document.getElementById("jobDialog");
  var form = document.getElementById("jobForm");
  var titleEl = document.getElementById("jobTitle");
  var companyEl = document.getElementById("jobCompany");
  var statusEl = document.getElementById("jobStatus");
  var errorEl = document.getElementById("jobError");
  var saveButton = document.getElementById("saveJob");
  var notice = document.getElementById("trackerNotice");
  var lastFocus = null;
  var draggedJobId = null;

  // Информационные и «успешные» сообщения не показываем; видны только ошибки.
  function showNotice(message, kind) {
    if (kind !== "error") {
      notice.textContent = "";
      notice.hidden = true;
      return;
    }
    notice.textContent = message;
    notice.className = "tracker-notice is-error";
    notice.hidden = false;
  }

  async function request(url, options) {
    var response = await fetch(url, Object.assign({
      headers: { "Content-Type": "application/json" },
      cache: "no-store"
    }, options || {}));
    var payload = {};
    try { payload = await response.json(); } catch (_error) { /* empty response */ }
    if (!response.ok) {
      throw new Error(payload.error || "Не удалось выполнить запрос. Попробуйте ещё раз.");
    }
    return payload;
  }

  function formatDate(value) {
    if (!value) return "Дата не указана";
    var date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Дата не указана";
    return new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
  }

  function createMoveSelect(job) {
    var label = document.createElement("label");
    label.className = "job-move-label";
    var select = document.createElement("select");
    select.className = "job-move-select";
    select.setAttribute("aria-label", "Переместить вакансию «" + job.title + "» в другую категорию");
    var placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = "Переместить в…";
    placeholder.selected = true;
    select.appendChild(placeholder);
    Object.keys(STATUS_LABELS).forEach(function (status) {
      if (status === job.status) return;
      var option = document.createElement("option");
      option.value = status;
      option.textContent = STATUS_LABELS[status];
      select.appendChild(option);
    });
    select.addEventListener("change", function () {
      if (select.value) moveJob(job.id, select.value, select);
    });
    label.appendChild(select);
    return label;
  }

  function createJobCard(job) {
    var card = document.createElement("article");
    card.className = "job";
    card.draggable = true;
    card.dataset.jobId = job.id;
    card.setAttribute("aria-label", job.title + ", " + job.company + ". Можно перетащить в другую категорию.");

    var handle = document.createElement("div");
    handle.className = "job-handle";
    handle.textContent = "⠿ Перетащить";
    handle.setAttribute("aria-hidden", "true");

    var title = document.createElement("b");
    title.className = "job-title";
    title.textContent = job.title;

    var company = document.createElement("p");
    company.className = "job-company";
    company.textContent = job.company;

    var meta = document.createElement("div");
    meta.className = "job-meta";
    var statusText = document.createElement("span");
    statusText.textContent = STATUS_LABELS[job.status] || "Вакансия";
    var dateText = document.createElement("time");
    dateText.dateTime = job.created_at || "";
    dateText.textContent = formatDate(job.created_at);
    meta.appendChild(statusText);
    meta.appendChild(dateText);

    card.appendChild(handle);
    card.appendChild(title);
    card.appendChild(company);
    card.appendChild(meta);
    card.appendChild(createMoveSelect(job));

    card.addEventListener("dragstart", function (event) {
      if (event.target.closest("select, button, input, a")) {
        event.preventDefault();
        return;
      }
      draggedJobId = job.id;
      card.classList.add("is-dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", job.id);
    });
    card.addEventListener("dragend", function () {
      draggedJobId = null;
      card.classList.remove("is-dragging");
      document.querySelectorAll(".col.is-over").forEach(function (column) { column.classList.remove("is-over"); });
    });
    return card;
  }

  function render() {
    Object.keys(STATUS_LABELS).forEach(function (status) {
      var list = document.querySelector('[data-list="' + status + '"]');
      var count = document.querySelector('[data-count="' + status + '"]');
      if (!list || !count) return;
      list.replaceChildren();
      jobs.filter(function (job) { return job.status === status; }).forEach(function (job) {
        list.appendChild(createJobCard(job));
      });
      count.textContent = String(list.children.length);
      if (!list.children.length) {
        var empty = document.createElement("p");
        empty.className = "job-empty";
        empty.textContent = "Пока нет вакансий";
        list.appendChild(empty);
      }
    });
  }

  async function loadJobs() {
    showNotice("Загружаем вакансии…");
    try {
      var payload = await request(API_URL, { method: "GET", headers: {} });
      jobs = Array.isArray(payload.jobs) ? payload.jobs : [];
      render();
      showNotice(jobs.length ? "Вакансии загружены. Перемещайте карточки между категориями." : "Пока нет вакансий. Добавьте первую карточку.");
    } catch (error) {
      showNotice(error.message, "error");
      Object.keys(STATUS_LABELS).forEach(function (status) {
        var list = document.querySelector('[data-list="' + status + '"]');
        var count = document.querySelector('[data-count="' + status + '"]');
        if (list) list.replaceChildren();
        if (count) count.textContent = "0";
      });
    }
  }

  function openDialog(status) {
    lastFocus = document.activeElement;
    form.reset();
    statusEl.value = status || "planned";
    errorEl.classList.remove("is-shown");
    saveButton.disabled = false;
    saveButton.textContent = "Сохранить";
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    titleEl.focus();
  }

  function closeDialog() {
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
    if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
  }

  async function saveJob(event) {
    if (event) event.preventDefault();
    var title = titleEl.value.trim();
    var company = companyEl.value.trim();
    if (!title || !company) {
      errorEl.textContent = "Заполните должность и компанию.";
      errorEl.classList.add("is-shown");
      (title ? companyEl : titleEl).focus();
      return;
    }
    errorEl.classList.remove("is-shown");
    saveButton.disabled = true;
    saveButton.textContent = "Сохраняем…";
    try {
      var payload = await request(API_URL, {
        method: "POST",
        body: JSON.stringify({ title: title, company: company, status: statusEl.value })
      });
      jobs.unshift(payload.job);
      render();
      showNotice("Вакансия «" + payload.job.title + "» сохранена.", "success");
      closeDialog();
    } catch (error) {
      errorEl.textContent = error.message;
      errorEl.classList.add("is-shown");
    } finally {
      saveButton.disabled = false;
      saveButton.textContent = "Сохранить";
    }
  }

  async function moveJob(jobId, nextStatus, selectEl) {
    var job = jobs.find(function (item) { return item.id === jobId; });
    if (!job || !STATUS_LABELS[nextStatus] || job.status === nextStatus) return;
    var previousStatus = job.status;
    if (selectEl) selectEl.disabled = true;
    try {
      var payload = await request(API_URL + "/" + encodeURIComponent(jobId), {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus })
      });
      var updated = payload.job;
      jobs = jobs.map(function (item) { return item.id === jobId ? updated : item; });
      render();
      showNotice("Вакансия «" + updated.title + "» перемещена: «" + STATUS_LABELS[previousStatus] + "» → «" + STATUS_LABELS[nextStatus] + "».", "success");
    } catch (error) {
      if (selectEl) { selectEl.value = ""; selectEl.disabled = false; }
      showNotice(error.message, "error");
    }
  }

  document.querySelectorAll("[data-dropzone]").forEach(function (column) {
    column.addEventListener("dragover", function (event) {
      if (!draggedJobId) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      column.classList.add("is-over");
    });
    column.addEventListener("dragleave", function (event) {
      if (!column.contains(event.relatedTarget)) column.classList.remove("is-over");
    });
    column.addEventListener("drop", function (event) {
      event.preventDefault();
      column.classList.remove("is-over");
      var jobId = draggedJobId || event.dataTransfer.getData("text/plain");
      var nextStatus = column.dataset.dropzone;
      if (jobId) moveJob(jobId, nextStatus, null);
    });
  });

  document.getElementById("addJobBtn").addEventListener("click", function () { openDialog("planned"); });
  document.querySelectorAll(".col-add").forEach(function (button) {
    button.addEventListener("click", function () { openDialog(button.dataset.status); });
  });
  document.getElementById("cancelJob").addEventListener("click", closeDialog);
  form.addEventListener("submit", saveJob);
  dialog.addEventListener("click", function (event) { if (event.target === dialog) closeDialog(); });
  dialog.addEventListener("cancel", function () {
    if (lastFocus && typeof lastFocus.focus === "function") setTimeout(function () { lastFocus.focus(); }, 0);
  });

  loadJobs();
})();
