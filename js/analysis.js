(function () {
"use strict";

var O = window.Otclick;
var resume = document.getElementById("resumeText");
var vacancy = document.getElementById("vacancyText");
var result = document.getElementById("analysisResult");
var recs = document.getElementById("analysisRecs");
var statusBox = document.getElementById("analysisStatus");
var statusText = document.getElementById("analysisStatusText");
var errorBox = document.getElementById("analysisError");
var analyzeBtn = document.getElementById("analyzeBtn");
var rowsBox = document.getElementById("requirementRows");
var recList = document.getElementById("recommendationList");
var requestVersion = 0;
var interviewContextKey = "fitly_interview_requirements";

function clearInterviewContext() {
    try {
        sessionStorage.removeItem(interviewContextKey);
        sessionStorage.removeItem("fitly_interview_session_id");
    } catch (error) {}
}

[resume, vacancy].forEach(function (field) {
    field.addEventListener("input", clearInterviewContext);
});

O.count(resume, "resumeCount");
O.count(vacancy, "vacancyCount");

function make(tag, className, text) {
    var element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = text;
    return element;
}

function clearOutput() {
    result.hidden = true;
    recs.hidden = true;
    result.classList.remove("reveal");
    recs.classList.remove("reveal");
    rowsBox.textContent = "";
    recList.textContent = "";
    document.getElementById("analysisCounts").textContent = "";
    document.getElementById("analysisScore").textContent = "—";
    document.getElementById("analysisSummaryLine").textContent = "";
    document.getElementById("analysisScoreMethod").textContent = "";
    document.getElementById("analysisNotice").textContent = "";
}

function showError(message) {
    errorBox.textContent = message;
    errorBox.classList.add("is-shown");
}

function clearError() {
    errorBox.textContent = "";
    errorBox.classList.remove("is-shown");
}

function statusLabel(value) {
    if (value === "covered") return { text: "Закрыто", className: "ok" };
    if (value === "partial") return { text: "Частично", className: "part" };
    return { text: "Не подтверждено", className: "no" };
}

function renderCounts(summary) {
    var target = document.getElementById("analysisCounts");
    var items = [
        { label: "Закрыто", key: "covered" },
        { label: "Частично", key: "partial" },
        { label: "Не подтверждено", key: "missing" }
    ];
    items.forEach(function (item) {
        var count = Number(summary[item.key] || 0);
        var meter = make("div", "meter");
        meter.appendChild(make("span", "", item.label));
        var track = make("div", "meter-track");
        var fill = make("div", "meter-fill");
        fill.style.setProperty("--w", (summary.total ? count / summary.total * 100 : 0) + "%");
        track.appendChild(fill);
        meter.appendChild(track);
        meter.appendChild(make("b", "", String(count)));
        target.appendChild(meter);
    });
}

function renderRequirements(requirements) {
    requirements.forEach(function (item) {
        var tr = make("tr");
        var requirementCell = make("td");
        requirementCell.appendChild(make("strong", "", item.requirement));
        tr.appendChild(requirementCell);

        var stateCell = make("td");
        var label = statusLabel(item.status);
        stateCell.appendChild(make("span", "badge " + label.className, label.text));
        tr.appendChild(stateCell);

        var evidenceCell = make("td", "td-note");
        if (item.evidence) {
            evidenceCell.textContent = "Найдено в резюме: «" + item.evidence + "»";
        } else {
            evidenceCell.textContent = "Явное подтверждение в тексте резюме не найдено.";
        }
        tr.appendChild(evidenceCell);
        rowsBox.appendChild(tr);
    });
}

function renderRecommendations(items) {
    if (!items.length) {
        recList.appendChild(make("p", "hint", "Все извлечённые требования имеют текстовое подтверждение. Дополнительные рекомендации не сформированы."));
        return;
    }
    items.forEach(function (item, index) {
        var rec = make("div", "rec");
        rec.appendChild(make("span", "rec-no", String(index + 1).padStart(2, "0")));
        var content = make("div");
        content.appendChild(make("h4", "", item.title));
        content.appendChild(make("p", "", item.text));
        rec.appendChild(content);
        recList.appendChild(rec);
    });
}

function renderResult(data) {
    document.getElementById("analysisScore").textContent = String(data.score);
    document.getElementById("analysisSummaryLine").textContent =
        "Из вакансии извлечено требований: " + data.summary.total + ". Оценка рассчитана по найденным подтверждениям в резюме.";
    document.getElementById("analysisScoreMethod").textContent = data.score_method || "Баллы рассчитываются на основании статуса каждого требования.";
    var saveNotice = data.history_id ? "Результат сохранён в базе данных." : "";
    document.getElementById("analysisNotice").textContent = [data.notice || "", saveNotice].filter(Boolean).join(" ");
    renderCounts(data.summary);
    renderRequirements(data.requirements);
    renderRecommendations(data.recommendations || []);

    result.hidden = false;
    recs.hidden = false;
    O.replay(result, "reveal");
    O.replay(recs, "reveal");
    result.scrollIntoView({ block: "start", behavior: "smooth" });
}

document.getElementById("exampleBtn").addEventListener("click", function () {
    requestVersion += 1;
    statusBox.classList.remove("is-shown");
    analyzeBtn.disabled = false;
    resume.value = "Junior Data Engineer. Разработал на Python учебный ETL-пайплайн для обработки CSV-файлов объёмом до 2 ГБ. Писал аналитические запросы в PostgreSQL. Использовал Docker для локального запуска базы данных. Участвовал в командном учебном проекте из четырёх человек, работал с Git.";
    vacancy.value = "Junior Data Engineer\nТребования:\n- Python\n- Уверенный SQL и PostgreSQL\n- Docker\n- Базовое знание Apache Airflow\n- Опыт командной разработки и работы с Git\nЗадачи: создание и поддержка ETL-процессов, контроль качества данных, участие в код-ревью.";
    resume.dispatchEvent(new Event("input"));
    vacancy.dispatchEvent(new Event("input"));
    O.setError(resume, "resumeError", false);
    O.setError(vacancy, "vacancyError", false);
    clearError();
    clearOutput();
});

document.getElementById("resetBtn").addEventListener("click", function () {
    requestVersion += 1;
    resume.value = "";
    vacancy.value = "";
    resume.dispatchEvent(new Event("input"));
    vacancy.dispatchEvent(new Event("input"));
    O.setError(resume, "resumeError", false);
    O.setError(vacancy, "vacancyError", false);
    clearError();
    clearOutput();
    statusBox.classList.remove("is-shown");
    analyzeBtn.disabled = false;
    resume.focus();
});

analyzeBtn.addEventListener("click", async function () {
    // Скрываем предыдущий отчёт до новой проверки, чтобы он не выдавался за свежий результат.
    clearOutput();
    clearError();
    var badResume = resume.value.trim().length < 80;
    var badVacancy = vacancy.value.trim().length < 80;
    O.setError(resume, "resumeError", badResume);
    O.setError(vacancy, "vacancyError", badVacancy);
    if (badResume) { O.replay(resume, "is-invalid"); resume.focus(); return; }
    if (badVacancy) { O.replay(vacancy, "is-invalid"); vacancy.focus(); return; }

    var thisRequest = ++requestVersion;
    statusText.textContent = "Извлекаем требования из вакансии и проверяем каждое по резюме…";
    statusBox.classList.add("is-shown");
    analyzeBtn.disabled = true;

    try {
        var response = await fetch("/api/analyze", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ resume: resume.value, vacancy: vacancy.value })
        });
        var data = await response.json();
        if (thisRequest !== requestVersion) return;
        if (!response.ok || data.error) {
            throw new Error(data.error || "Сервер не смог выполнить анализ.");
        }
        if (!Array.isArray(data.requirements) || data.requirements.length === 0) {
            throw new Error("Сервер не вернул список требований. Результат не сформирован.");
        }
        try {
            sessionStorage.setItem(interviewContextKey, JSON.stringify(data.requirements));
        } catch (storageError) {
            // Если хранилище недоступно, тренажёр попросит выполнить анализ ещё раз.
        }
        renderResult(data);
    } catch (error) {
        if (thisRequest !== requestVersion) return;
        var message = error && error.message ? error.message : "Не удалось выполнить анализ.";
        if (error instanceof TypeError) {
            message = "Не удалось связаться с сервером анализа. Обновите страницу и попробуйте ещё раз.";
        }
        showError(message);
    } finally {
        if (thisRequest === requestVersion) {
            statusBox.classList.remove("is-shown");
            analyzeBtn.disabled = false;
        }
    }
});
})();
