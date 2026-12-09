(function () {
  "use strict";

  var STATUS_LABELS = {
    planned: "Планирую",
    sent: "Отклик отправлен",
    interview: "Интервью",
    result: "Результат"
  };
  var ICONS = {
    analysis: "assets/icon_analys.svg",
    interview: "assets/icon_clock.svg",
    job: "assets/icon_checkmark.svg"
  };
  var TIME_FORMAT = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" });
  var DAY_FORMAT = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long" });
  var FULL_FORMAT = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" });

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function plural(count, one, few, many) {
    var mod10 = count % 10;
    var mod100 = count % 100;
    if (mod10 === 1 && mod100 !== 11) return one;
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
    return many;
  }

  function formatWhen(value) {
    var date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    var today = new Date();
    var startOfToday = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    var startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    var days = Math.round((startOfToday - startOfDate) / 86400000);
    if (days === 0) return "Сегодня, " + TIME_FORMAT.format(date);
    if (days === 1) return "Вчера, " + TIME_FORMAT.format(date);
    if (date.getFullYear() === today.getFullYear()) return DAY_FORMAT.format(date);
    return FULL_FORMAT.format(date);
  }

  function jobLabel(item) {
    return [item.title, item.company].filter(Boolean).join(" · ");
  }

  function describeActivity(item) {
    switch (item.type) {
      case "analysis":
        return {
          icon: ICONS.analysis,
          title: item.title ? "Анализ «" + item.title + "» завершён" : "Анализ резюме завершён",
          note: [item.company, item.score !== null && item.score !== undefined ? "соответствие " + item.score + "%" : ""]
            .filter(Boolean).join(" · ")
        };
      case "interview_finished":
        return {
          icon: ICONS.interview,
          title: "Тренировка собеседования завершена",
          note: [item.score !== null && item.score !== undefined ? "Результат " + item.score + "%" : "", item.rating || ""]
            .filter(Boolean).join(" · ")
        };
      case "interview_started":
        return {
          icon: ICONS.interview,
          title: "Тренировка собеседования начата",
          note: "Отвечено вопросов: " + (item.answered_questions || 0) + " из 4"
        };
      case "job_updated":
        return {
          icon: ICONS.job,
          title: "Вакансия в статусе «" + (STATUS_LABELS[item.status] || item.status) + "»",
          note: jobLabel(item)
        };
      default:
        return {
          icon: ICONS.job,
          title: "Вакансия добавлена в трекер",
          note: [jobLabel(item), STATUS_LABELS[item.status] || ""].filter(Boolean).join(" · ")
        };
    }
  }

  function describeAction(action) {
    switch (action.kind) {
      case "first_analysis":
        return { title: "Проведите первый анализ", text: "Вставьте резюме и вакансию: получите оценку соответствия, а вакансия сама попадёт в трекер.", href: "analysis.html" };
      case "prepare_interview":
        return {
          title: "Подготовьтесь к интервью: " + jobLabel(action),
          text: action.count > 1
            ? "В статусе «Интервью» " + action.count + " " + plural(action.count, "вакансия", "вакансии", "вакансий") + ". Пройдите тренировку по требованиям каждой."
            : "Пройдите тренировку по требованиям этой вакансии.",
          href: "interview.html"
        };
      case "send_planned":
        return {
          title: "Отправьте отклики",
          text: "В колонке «Планирую» " + action.count + " " + plural(action.count, "вакансия", "вакансии", "вакансий") + ".",
          href: "tracker.html"
        };
      case "improve_resume":
        return { title: action.title || "Усильте резюме", text: action.text || "", href: "analysis.html" };
      case "first_interview":
        return { title: "Пройдите тренировку собеседования", text: "Четыре вопроса по требованиям вакансии из вашего анализа.", href: "interview.html" };
      case "add_job":
        return { title: "Добавьте вакансию в трекер", text: "Так удобнее следить за откликами и интервью.", href: "tracker.html" };
      default:
        return null;
    }
  }

  function renderStats(stats) {
    document.getElementById("statAnalyses").textContent = String(stats.analyses || 0);
    document.getElementById("statActiveJobs").textContent = String(stats.active_jobs || 0);
    var average = document.getElementById("statAverage");
    var hasAverage = stats.average_score !== null && stats.average_score !== undefined;
    average.textContent = hasAverage ? stats.average_score + "%" : "Нет данных";
    average.classList.toggle("is-empty", !hasAverage);
    document.getElementById("statAverageHint").hidden = hasAverage;
  }

  function renderActivity(items) {
    var list = document.getElementById("activityList");
    list.textContent = "";
    if (!items.length) {
      list.appendChild(el("p", "dash-empty", "Пока ничего нет. Здесь появятся ваши анализы, тренировки и вакансии."));
      return;
    }
    items.forEach(function (item) {
      var info = describeActivity(item);
      var row = el("div", "feed");
      var dot = el("span", "feed-dot");
      var ico = document.createElement("img");
      ico.className = "ico";
      ico.src = info.icon;
      ico.alt = "";
      ico.width = 16;
      ico.height = 16;
      dot.appendChild(ico);
      var body = el("div");
      body.appendChild(el("b", "", info.title));
      if (info.note) {
        body.appendChild(document.createElement("br"));
        body.appendChild(el("span", "td-note", info.note));
      }
      var time = el("time", "", formatWhen(item.at));
      time.setAttribute("datetime", item.at);
      row.appendChild(dot);
      row.appendChild(body);
      row.appendChild(time);
      list.appendChild(row);
    });
  }

  function renderActions(actions) {
    var list = document.getElementById("actionsList");
    list.textContent = "";
    var described = actions.map(describeAction).filter(Boolean);
    if (!described.length) {
      list.appendChild(el("p", "dash-empty", "Срочных задач нет. Проверьте новую вакансию, когда найдёте подходящую."));
      return;
    }
    described.forEach(function (action, index) {
      var row = el("div", "rec");
      row.appendChild(el("span", "rec-no", String(index + 1).padStart(2, "0")));
      var body = el("div");
      var heading = el("h4");
      var link = el("a", "", action.title);
      link.href = action.href;
      heading.appendChild(link);
      body.appendChild(heading);
      if (action.text) body.appendChild(el("p", "", action.text));
      row.appendChild(body);
      list.appendChild(row);
    });
  }

  function showError(message) {
    var notice = document.getElementById("dashNotice");
    notice.textContent = message;
    notice.hidden = false;
    ["statAnalyses", "statActiveJobs", "statAverage"].forEach(function (id) {
      document.getElementById(id).textContent = "?";
    });
    ["activityList", "actionsList"].forEach(function (id) {
      var list = document.getElementById(id);
      list.textContent = "";
      list.appendChild(el("p", "dash-empty", "Данные не загружены."));
    });
  }

  async function load() {
    try {
      var response = await fetch("/api/dashboard", { cache: "no-store" });
      if (response.status === 401) {
        window.location.href = "/login.html?next=/dashboard.html";
        return;
      }
      var payload = {};
      try { payload = await response.json(); } catch (_error) { /* empty response */ }
      if (!response.ok) throw new Error(payload.error || "Не удалось загрузить данные кабинета.");
      renderStats(payload.stats || {});
      renderActivity(payload.activity || []);
      renderActions(payload.next_actions || []);
    } catch (error) {
      showError(error.message || "Не удалось загрузить данные кабинета.");
    }
  }

  load();
/* Удаление аккаунта: подтверждение паролем и диалогом браузера. */
var deleteForm = document.getElementById("deleteAccountForm");
if (deleteForm) {
  deleteForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    var errorBox = document.getElementById("deleteAccountError");
    var button = document.getElementById("deleteAccountBtn");
    var password = document.getElementById("deletePassword").value;
    errorBox.hidden = true;
    if (!password) return;
    if (!window.confirm("Удалить аккаунт и все данные без возможности восстановления?")) return;
    button.disabled = true;
    try {
      var response = await fetch("/api/auth/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: password })
      });
      var data = {};
      try { data = await response.json(); } catch (_error) { /* пустой ответ */ }
      if (!response.ok) throw new Error(data.error || "Не удалось удалить аккаунт.");
      try { localStorage.removeItem("fitly_header_user"); } catch (_error) { /* кэш шапки очистит auth.js */ }
      window.location.assign("/index.html");
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      button.disabled = false;
    }
  });
}
})();
