(function () {
"use strict";
/* Без кросс-документных View Transitions (см. css/animations.css) содержимое новой страницы
   просто мягко проявляется. Скрипт стоит в конце body и выполняется до первой отрисовки. */
if (!("onpagereveal" in window)) document.documentElement.classList.add("page-fade");
var nav = document.getElementById("nav");
var menuBtn = document.getElementById("menuBtn");
if (nav && menuBtn) {
menuBtn.addEventListener("click", function () {
var open = nav.classList.toggle("is-open");
menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
});
nav.addEventListener("click", function (e) {
if (e.target.tagName === "A") {
nav.classList.remove("is-open");
menuBtn.setAttribute("aria-expanded", "false");
}
});
}
window.Otclick = {
/* обновляет счётчик символов под полем */
count: function (input, outId) {
var out = document.getElementById(outId);
if (!input || !out) return;
var update = function () { out.textContent = input.value.length + " символов"; };
input.addEventListener("input", update);
update();
},
/* показывает или прячет ошибку поля; движение задаёт css/animations.css */
setError: function (field, errId, show) {
var err = document.getElementById(errId);
if (err) err.classList.toggle("is-shown", show);
field.classList.toggle("is-invalid", show);
field.setAttribute("aria-invalid", show ? "true" : "false");
},
/* сохраняет текст файлом: письмо, отчёт тренажёра */
download: function (fileName, text) {
var blob = new Blob(["\ufeff" + text], { type: "text/plain;charset=utf-8" });
var url = URL.createObjectURL(blob);
var link = document.createElement("a");
link.href = url;
link.download = fileName;
document.body.appendChild(link);
link.click();
link.remove();
setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
},
/* имя файла без запрещённых символов */
safeFileName: function (text) {
return String(text || "").replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 60) || "fitly";
},
/* перезапускает css-анимацию через снятие и повторное добавление класса */
replay: function (el, cls) {
el.classList.remove(cls);
void el.offsetWidth;
el.classList.add(cls);
}
};
})();
