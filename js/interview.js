(function () {
"use strict";

var O = window.Otclick;
var contextKey = "fitly_interview_requirements";
var sessionStorageKey = "fitly_interview_session_id";
var sessionId = null;
var pendingQuestion = "";
var requestInProgress = false;
var completed = false;
var answer = document.getElementById("answerText");
var qText = document.getElementById("qText");
var qNo = document.getElementById("qNo");
var feedback = document.getElementById("feedback");
var answerBtn = document.getElementById("answerBtn");
var skipBtn = document.getElementById("skipBtn");
var nextBtn = document.getElementById("nextBtn");
var questionPanel = document.getElementById("questionPanel");
var resultPanel = document.getElementById("interviewResult");
var errorBox = document.getElementById("interviewError");
var seenQuestions = new Set();

O.count(answer, "answerCount");

function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.classList.add("is-shown");
}

function clearError() {
    errorBox.textContent = "";
    errorBox.hidden = true;
    errorBox.classList.remove("is-shown");
}

function setControls(enabled) {
    answer.disabled = !enabled;
    answerBtn.disabled = !enabled;
    skipBtn.disabled = !enabled;
}

function updateProgress(questionNumber) {
    document.querySelectorAll("[data-q]").forEach(function (item) {
        var index = Number(item.dataset.q);
        if (index === questionNumber - 1) {
            item.setAttribute("aria-current", "true");
        } else {
            item.removeAttribute("aria-current");
        }
        item.classList.toggle("is-complete", index < questionNumber - 1);
    });
}

function showQuestion(text, questionNumber) {
    if (!text || seenQuestions.has(text)) {
        showError("Сервер вернул повторный или пустой вопрос. Тренировка остановлена, чтобы не повторять вопросы.");
        setControls(false);
        return;
    }
    seenQuestions.add(text);
    clearError();
    pendingQuestion = "";
    qText.textContent = text;
    qNo.textContent = "Вопрос " + questionNumber + " из 4";
    answer.value = "";
    answer.dispatchEvent(new Event("input"));
    answer.classList.remove("is-invalid");
    answer.removeAttribute("aria-invalid");
    feedback.classList.remove("is-shown");
    answerBtn.hidden = false;
    skipBtn.hidden = false;
    nextBtn.hidden = true;
    answerBtn.textContent = "Отправить ответ";
    setControls(true);
    updateProgress(questionNumber);
    answer.focus();
    resetTimer();
}

async function startInterview() {
    clearError();

    // Продолжаем незавершённую сессию, даже если страница была обновлена или сервер перезапущен.
    var savedSessionId = null;
    try { savedSessionId = sessionStorage.getItem(sessionStorageKey); } catch (error) {}
    if (savedSessionId) {
        try {
            var savedResponse = await fetch("/api/interview/session/" + encodeURIComponent(savedSessionId), { cache: "no-store" });
            var savedData = await savedResponse.json();
            if (savedResponse.ok && !savedData.error) {
                sessionId = savedData.session_id;
                if (savedData.finished && savedData.result) {
                    completed = true;
                    renderFinalResult(savedData.result);
                } else {
                    showQuestion(savedData.question, savedData.question_number || 1);
                }
                return;
            }
        } catch (error) {
            // Если старую сессию восстановить нельзя, ниже будет создана новая.
        }
        try { sessionStorage.removeItem(sessionStorageKey); } catch (error) {}
    }

    var requirements;
    try {
        requirements = JSON.parse(sessionStorage.getItem(contextKey) || "null");
    } catch (error) {
        requirements = null;
    }

    if (!Array.isArray(requirements) || requirements.length === 0) {
        qNo.textContent = "Тренировка не начата";
        qText.textContent = "Сначала выполните анализ резюме и вакансии.";
        showError("Нет требований из последнего анализа. Перейдите на страницу «Анализ резюме», выполните анализ и вернитесь в тренажёр.");
        setControls(false);
        skipBtn.disabled = true;
        return;
    }

    try {
        var response = await fetch("/api/interview/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ requirements: requirements })
        });
        var data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || "Не удалось начать тренировку.");
        sessionId = data.session_id;
        try { sessionStorage.setItem(sessionStorageKey, sessionId); } catch (error) {}
        showQuestion(data.question, data.question_number || 1);
    } catch (error) {
        qNo.textContent = "Тренировка не начата";
        qText.textContent = "Не удалось загрузить вопросы.";
        showError(error.message || "Не удалось связаться с сервером. Обновите страницу и попробуйте ещё раз.");
        setControls(false);
        skipBtn.disabled = true;
    }
}

function renderAnswerFeedback(item) {
    feedback.classList.add("is-shown");
    var score = Number(item.score || 0);
    var sourceLabel = item.evaluation_mode === "ai" ? " · ИИ" : (item.evaluation_mode === "rules_fallback" ? " · резервная оценка" : "");
    document.getElementById("feedbackTitle").textContent =
        (item.level || "Ответ проверен") + " · " + score + "/100" + sourceLabel;
    document.getElementById("feedbackText").textContent = item.feedback || "Ответ сохранён.";
}

async function submitAnswer(skip) {
    if (!sessionId || requestInProgress || completed) return;
    clearError();
    if (!skip && answer.value.trim().length < 30) {
        O.setError(answer, "answerError", true);
        answer.focus();
        return;
    }

    requestInProgress = true;
    answerBtn.disabled = true;
    skipBtn.disabled = true;
    try {
        var response = await fetch("/api/interview/answer", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                session_id: sessionId,
                answer: answer.value,
                skip: Boolean(skip)
            })
        });
        var data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || "Не удалось сохранить ответ.");
        renderAnswerFeedback(data.answer_feedback || {});
        setControls(false);
        answerBtn.hidden = true;
        skipBtn.hidden = true;

        if (data.finished) {
            completed = true;
            stopTimer();
            renderFinalResult(data.result);
        } else {
            pendingQuestion = data.next_question || "";
            nextBtn.hidden = false;
            nextBtn.focus();
            qNo.textContent = "Ответ принят · следующий вопрос " + data.question_number + " из 4";
        }
    } catch (error) {
        showError(error.message || "Не удалось отправить ответ. Попробуйте ещё раз.");
        setControls(true);
    } finally {
        requestInProgress = false;
    }
}

function addBreakdown(result) {
    var container = document.getElementById("answerBreakdown");
    container.textContent = "";
    (result.answers || []).forEach(function (item) {
        var row = document.createElement("div");
        row.className = "rec answer-review";
        var number = document.createElement("span");
        number.className = "rec-no";
        number.textContent = String(item.question_number).padStart(2, "0");
        var content = document.createElement("div");
        var title = document.createElement("h4");
        title.textContent = item.requirement + " · " + item.score + "/100";
        var question = document.createElement("p");
        question.textContent = item.question;
        var description = document.createElement("p");
        description.textContent = item.skipped ? "Вопрос пропущен." : item.feedback;
        content.appendChild(title);
        content.appendChild(question);
        content.appendChild(description);
        row.appendChild(number);
        row.appendChild(content);
        container.appendChild(row);
    });
}

function renderFinalResult(result) {
    if (!result) {
        showError("Четвёртый ответ принят, но сервер не вернул итоговый результат.");
        return;
    }
    questionPanel.hidden = true;
    document.getElementById("timerPanel").hidden = true;
    resultPanel.hidden = false;
    document.getElementById("finalScore").textContent = result.score + "/100";
    document.getElementById("finalRating").textContent = result.rating || "Результат тренировки";
    document.getElementById("finalRecommendation").textContent = result.recommendation || "";

    var counts = document.getElementById("finalCounts");
    counts.textContent = "";
    var summary = result.summary || {};
    [
        ["Ответов", summary.answered || 0],
        ["Пропущено", summary.skipped || 0],
        ["Всего вопросов", summary.total_questions || 4]
    ].forEach(function (entry) {
        var item = document.createElement("div");
        item.className = "meter";
        var label = document.createElement("span");
        label.textContent = entry[0];
        var value = document.createElement("b");
        value.textContent = String(entry[1]);
        item.appendChild(label);
        item.appendChild(value);
        counts.appendChild(item);
    });

    addBreakdown(result);
    var focus = document.getElementById("focusAreas");
    focus.textContent = "";
    (result.focus_areas || []).forEach(function (text) {
        var li = document.createElement("li");
        li.textContent = text;
        focus.appendChild(li);
    });
    if (!focus.children.length) {
        var good = document.createElement("li");
        good.textContent = "Продолжайте готовить реальные примеры и измеримые результаты.";
        focus.appendChild(good);
    }
    document.getElementById("scoreMethod").textContent = result.score_method || "";
    document.getElementById("scoreNotice").textContent = result.notice || "";
    resultPanel.scrollIntoView({ block: "start", behavior: "smooth" });
}

answerBtn.addEventListener("click", function () { submitAnswer(false); });
skipBtn.addEventListener("click", function () { submitAnswer(true); });
nextBtn.addEventListener("click", function () {
    var number = Number((qNo.textContent.match(/вопрос (\d+)/i) || [])[1] || 2);
    showQuestion(pendingQuestion, number);
});
document.getElementById("restartBtn").addEventListener("click", function () {
    try { sessionStorage.removeItem(sessionStorageKey); } catch (error) {}
    window.location.reload();
});

/* Таймер запускается вручную и сбрасывается при переходе к новому вопросу. */
var timerId = null;
var left = 120;
var timerEl = document.getElementById("timer");
var timerBtn = document.getElementById("timerBtn");
function pad(n) { return String(n).padStart(2, "0"); }
function paintTimer() {
    timerEl.textContent = pad(Math.floor(left / 60)) + ":" + pad(left % 60);
}
function stopTimer() {
    clearInterval(timerId);
    timerId = null;
    timerEl.classList.remove("is-running");
    timerBtn.textContent = "Запустить таймер";
}
function resetTimer() {
    stopTimer();
    left = 120;
    paintTimer();
    timerEl.classList.remove("is-over");
}
timerBtn.addEventListener("click", function () {
    clearInterval(timerId);
    left = 120;
    paintTimer();
    timerEl.classList.add("is-running");
    timerEl.classList.remove("is-over");
    timerBtn.textContent = "Перезапустить таймер";
    timerId = setInterval(function () {
        left--;
        paintTimer();
        if (left <= 0) {
            clearInterval(timerId);
            timerId = null;
            timerEl.classList.remove("is-running");
            timerEl.classList.add("is-over");
            timerBtn.textContent = "Запустить таймер";
        }
    }, 1000);
});

startInterview();
})();
