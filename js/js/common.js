(function () {
"use strict";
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
/* перезапускает css-анимацию через снятие и повторное добавление класса */
replay: function (el, cls) {
el.classList.remove(cls);
void el.offsetWidth;
el.classList.add(cls);
}
};
})();
