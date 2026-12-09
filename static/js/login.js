/* Страница входа и регистрации. */
(function () {
"use strict";
var form = document.getElementById("authForm");
var tabLogin = document.getElementById("tabLogin");
var tabRegister = document.getElementById("tabRegister");
var nameField = document.getElementById("nameField");
var passwordHint = document.getElementById("passwordHint");
var password = document.getElementById("authPassword");
var passwordToggle = document.getElementById("passwordToggle");
var submit = document.getElementById("authSubmit");
var message = document.getElementById("authMessage");
var mode = "login";

/* Возвращаем только на локальные страницы: защита от открытого редиректа. */
function nextUrl() {
  var next = new URLSearchParams(window.location.search).get("next") || "";
  return /^\/[A-Za-z0-9_\-\/.]*$/.test(next) && next.indexOf("//") !== 0 ? next : "/dashboard.html";
}

function setMode(next) {
  mode = next;
  var register = mode === "register";
  tabLogin.setAttribute("aria-selected", register ? "false" : "true");
  tabRegister.setAttribute("aria-selected", register ? "true" : "false");
  nameField.hidden = !register;
  passwordHint.hidden = !register;
  password.setAttribute("autocomplete", register ? "new-password" : "current-password");
  submit.textContent = register ? "Создать аккаунт" : "Войти";
  showMessage("");
}

function showMessage(text, ok) {
  message.textContent = text;
  message.classList.toggle("is-shown", Boolean(text));
  message.classList.toggle("is-ok", Boolean(ok));
}

/* Предпросмотр пароля: кнопка «глаз» переключает поле между password и text. */
function setPasswordVisible(visible) {
  password.type = visible ? "text" : "password";
  passwordToggle.setAttribute("aria-pressed", visible ? "true" : "false");
  var label = visible ? "Скрыть пароль" : "Показать пароль";
  passwordToggle.setAttribute("aria-label", label);
  passwordToggle.title = label;
}

passwordToggle.addEventListener("click", function () {
  var start = password.selectionStart;
  var end = password.selectionEnd;
  setPasswordVisible(password.type === "password");
  password.focus();
  try { password.setSelectionRange(start, end); } catch (_error) { /* не все браузеры */ }
});

tabLogin.addEventListener("click", function () { setMode("login"); });
tabRegister.addEventListener("click", function () { setMode("register"); });

form.addEventListener("submit", async function (event) {
  event.preventDefault();
  var payload = {
    email: document.getElementById("authEmail").value.trim(),
    password: password.value
  };
  if (!payload.email || !payload.password) {
    showMessage("Заполните email и пароль.");
    return;
  }
  if (mode === "register") payload.name = document.getElementById("authName").value.trim();

  setPasswordVisible(false);  /* не оставляем пароль открытым после отправки */
  submit.disabled = true;
  try {
    var response = await fetch("/api/auth/" + mode, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(payload)
    });
    var data = await response.json().catch(function () { return {}; });
    if (!response.ok) {
      showMessage(data.error || "Не удалось выполнить запрос. Повторите попытку.");
      return;
    }
    /* Шапка следующей страницы рисуется сразу с именем, без сдвига (кэш читает js/auth.js). */
    try {
      if (data.user && data.user.email) {
        localStorage.setItem("fitly_header_user", JSON.stringify({ name: data.user.name || "", email: data.user.email }));
      }
    } catch (_error) { /* без localStorage шапка дорисуется после ответа сервера */ }
    window.location.replace(nextUrl());
  } catch (error) {
    showMessage("Сервер недоступен. Проверьте, что приложение запущено.");
  } finally {
    submit.disabled = false;
  }
});

/* Уже вошёл: сразу уводим со страницы входа. */
fetch("/api/auth/me", { credentials: "same-origin", cache: "no-store" }).then(function (response) {
  if (response.ok) window.location.replace(nextUrl());
}).catch(function () {});

if (window.location.hash === "#register") setMode("register");
})();
