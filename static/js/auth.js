/* Авторизация на страницах продукта:
   1) показывает в шапке имя пользователя и одну кнопку «Выйти» или «Войти»;
   2) любой ответ API 401 (сессия истекла) ведёт на страницу входа. */
(function () {
"use strict";
var LOGIN_URL = "/login.html";

function goToLogin() {
  var next = window.location.pathname;
  window.location.assign(LOGIN_URL + "?next=" + encodeURIComponent(next));
}

var originalFetch = window.fetch.bind(window);
window.fetch = function (input, init) {
  return originalFetch(input, init).then(function (response) {
    var url = typeof input === "string" ? input : (input && input.url) || "";
    var isAuthCall = url.indexOf("/api/auth/") !== -1;
    if (response.status === 401 && url.indexOf("/api/") !== -1 && !isAuthCall) goToLogin();
    return response;
  });
};

function logout() {
  originalFetch("/api/auth/logout", { method: "POST", credentials: "same-origin" })
    .finally(function () { window.location.assign("/index.html"); });
}

function makeLink(text, href, className) {
  var link = document.createElement("a");
  link.className = className;
  link.href = href;
  link.textContent = text;
  return link;
}

/* Кнопка «Начать анализ» остаётся; слева от неё появляется имя и «Выйти» или «Войти».
   Кнопка одна на все ширины экрана: на мобильных css/auth.css оставляет
   в .nav-cta только её, пряча «Начать анализ» и имя. */
function renderUser(user) {
  var slot = document.querySelector(".nav-cta");
  if (!slot) return;
  var box = document.createElement("div");
  box.className = "nav-user";

  if (user) {
    var name = document.createElement("span");
    name.className = "nav-user-name";
    name.textContent = user.name || user.email;   /* textContent: имя не интерпретируется как HTML */
    name.title = user.email;
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-ghost btn-sm";
    button.textContent = "Выйти";
    button.title = "Выйти из аккаунта " + user.email;
    button.addEventListener("click", logout);
    box.appendChild(name);
    box.appendChild(button);
  } else {
    box.appendChild(makeLink("Войти", LOGIN_URL, "btn btn-ghost btn-sm"));
  }
  slot.insertBefore(box, slot.firstChild);
}

originalFetch("/api/auth/me", { credentials: "same-origin", cache: "no-store" })
  .then(function (response) { return response.ok ? response.json() : null; })
  .then(function (data) {
    window.Otclick = window.Otclick || {};
    window.Otclick.user = data ? data.user : null;
    renderUser(window.Otclick.user);
  })
  .catch(function () {});
})();
