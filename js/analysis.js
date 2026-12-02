(function () {
"use strict";
var O = window.Otclick;
var resume = document.getElementById("resumeText");
var vacancy = document.getElementById("vacancyText");
var result = document.getElementById("analysisResult");
var recs = document.getElementById("analysisRecs");
var status = document.getElementById("analysisStatus");
var analyzeBtn = document.getElementById("analyzeBtn");
O.count(resume, "resumeCount");
O.count(vacancy, "vacancyCount");
document.getElementById("exampleBtn").addEventListener("click", function () {
resume.value = "Junior Data Engineer. Разработал на Python учебный ETL-пайплайн для обработки CSV-файлов объёмом до 2 ГБ. Писал аналитические запросы в PostgreSQL. Использовал Docker для локального запуска базы данных. Участвовал в командном учебном проекте из четырёх человек, работал с Git.";
vacancy.value = "Junior Data Engineer. Требования: Python, уверенный SQL и PostgreSQL, Docker, базовое знание Apache Airflow, опыт командной разработки и работы с Git. Задачи: создание и поддержка ETL-процессов, контроль качества данных, участие в код-ревью.";
resume.dispatchEvent(new Event("input"));
vacancy.dispatchEvent(new Event("input"));
O.setError(resume, "resumeError", false);
O.setError(vacancy, "vacancyError", false);
});
document.getElementById("resetBtn").addEventListener("click", function () {
resume.value = "";
vacancy.value = "";
resume.dispatchEvent(new Event("input"));
vacancy.dispatchEvent(new Event("input"));
O.setError(resume, "resumeError", false);
O.setError(vacancy, "vacancyError", false);
result.hidden = true;
recs.hidden = true;
result.classList.remove("reveal");
recs.classList.remove("reveal");
resume.focus();
});
analyzeBtn.addEventListener("click", function () {
var badResume = resume.value.trim().length < 80;
var badVacancy = vacancy.value.trim().length < 80;
O.setError(resume, "resumeError", badResume);
O.setError(vacancy, "vacancyError", badVacancy);
if (badResume) { O.replay(resume, "is-invalid"); resume.focus(); return; }
if (badVacancy) { O.replay(vacancy, "is-invalid"); vacancy.focus(); return; }
status.classList.add("is-shown");
analyzeBtn.disabled = true;
/* имитация запроса к серверу; в реальном MVP здесь вызов API */
setTimeout(function () {
status.classList.remove("is-shown");
analyzeBtn.disabled = false;
result.hidden = false;
recs.hidden = false;
O.replay(result, "reveal");
O.replay(recs, "reveal");
result.scrollIntoView({ block: "start" });
}, 1200);
});
})();
