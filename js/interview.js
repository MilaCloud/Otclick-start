(function () {
"use strict";
var O = window.Otclick;
var questions = [
"Расскажите о проекте, где вы использовали Python для обработки данных. Какую задачу вы решали?",
"ETL-процесс начал загружать дубли записей. Как вы будете искать причину и исправлять ошибку?",
"Опишите командный проект: за какую часть отвечали лично вы и как команда согласовывала изменения?",
"Почему вас заинтересовала эта вакансия и какие задачи вы хотите освоить в первые три месяца?"
];
var qi = 0;
var qText = document.getElementById("qText");
var qNo = document.getElementById("qNo");
var answer = document.getElementById("answerText");
var feedback = document.getElementById("feedback");
O.count(answer, "answerCount");
function showQuestion(i) {
qi = i;
qText.textContent = questions[qi];
qNo.textContent = "Вопрос " + (qi + 1) + " из " + questions.length;
answer.value = "";
answer.dispatchEvent(new Event("input"));
feedback.classList.remove("is-shown");
O.setError(answer, "answerError", false);
document.querySelectorAll("[data-q]").forEach(function (b) {
if (Number(b.dataset.q) === qi) b.setAttribute("aria-current", "true");
else b.removeAttribute("aria-current");
});
}
document.querySelectorAll("[data-q]").forEach(function (b) {
b.addEventListener("click", function () { showQuestion(Number(b.dataset.q)); answer.focus(); });
});
document.getElementById("skipBtn").addEventListener("click", function () {
showQuestion((qi + 1) % questions.length);
});
document.getElementById("answerBtn").addEventListener("click", function () {
var bad = answer.value.trim().length < 60;
O.setError(answer, "answerError", bad);
if (bad) { O.replay(answer, "is-invalid"); answer.focus(); return; }
O.replay(feedback, "is-shown");
});
/* таймер: логика в JS, цвет состояния задаёт CSS через классы is-running / is-over */
var timerId = null, left = 120;
var timerEl = document.getElementById("timer");
var timerBtn = document.getElementById("timerBtn");
function pad(n) { return String(n).padStart(2, "0"); }
timerBtn.addEventListener("click", function () {
clearInterval(timerId);
left = 120;
timerEl.textContent = "02:00";
timerEl.classList.add("is-running");
timerEl.classList.remove("is-over");
timerBtn.textContent = "Перезапустить таймер";
timerId = setInterval(function () {
left--;
timerEl.textContent = pad(Math.floor(left / 60)) + ":" + pad(left % 60);
if (left <= 0) {
clearInterval(timerId);
timerEl.classList.remove("is-running");
timerEl.classList.add("is-over");
timerBtn.textContent = "Запустить таймер";
}
}, 1000);
});
})();
