(function () {
"use strict";
var out = document.getElementById("letterOut");
var meta = document.getElementById("letterMeta");
var copyBtn = document.getElementById("copyBtn");
var focusMap = {
project: "Разработал учебный ETL-пайплайн на Python: собирал данные из CSV-файлов, проверял их качество и загружал в PostgreSQL.",
sql: "Регулярно писал аналитические запросы в PostgreSQL: агрегации, оконные функции и проверки качества данных.",
team: "Работал в команде из четырёх человек: отвечал за загрузку данных, участвовал в код-ревью и вёл задачи в общем репозитории."
};
document.getElementById("letterBtn").addEventListener("click", function () {
var role = document.getElementById("letterRole").value.trim() || "указанную должность";
var company = document.getElementById("letterCompany").value.trim() || "вашу компанию";
var tone = document.getElementById("letterTone").value;
var focus = document.getElementById("letterFocus").value;
var opening = tone === "motivated"
? "Здравствуйте! Пишу по поводу вакансии «" + role + "» в компании «" + company + "»: эта роль совпадает с направлением, в котором я развиваюсь."
: "Здравствуйте! Направляю отклик на вакансию «" + role + "» в компании «" + company + "».";
out.textContent = opening + "\n\n" + focusMap[focus] + "\n\n" +
"С Apache Airflow пока не работал на практике, сейчас изучаю инструмент самостоятельно и готов подтвердить базовые знания на тестовом задании.\n\n" +
"Буду рад обсудить задачи команды и ответить на вопросы в удобное для вас время.\n\nС уважением,\nАлексей";
window.Otclick.replay(out, "is-ready");
meta.textContent = "Черновик сформирован · " + out.textContent.length + " символов";
});
copyBtn.addEventListener("click", function () {
var done = function () {
copyBtn.textContent = "Скопировано";
setTimeout(function () { copyBtn.textContent = "Скопировать текст"; }, 1800);
};
if (navigator.clipboard && navigator.clipboard.writeText) {
navigator.clipboard.writeText(out.textContent).then(done, function () {});
} else {
var r = document.createRange(); r.selectNodeContents(out);
var s = window.getSelection(); s.removeAllRanges(); s.addRange(r); done();
}
});
})();
