(function () {
"use strict";

var target = document.getElementById("apiStatus");
if (!target) return;

fetch("/api/status", { cache: "no-store" })
    .then(function (response) {
        if (!response.ok) throw new Error("Статус сервера недоступен.");
        return response.json();
    })
    .then(function (data) {
        if (data.api_configured) {
            target.textContent = "Ключ ИИ API настроен · " + (data.model || "модель настроена");
        } else {
            target.textContent = "Ключ ИИ API не настроен: используется локальный резервный режим. Добавьте ключ в .env, чтобы включить ИИ.";
        }
    })
    .catch(function () {
        target.textContent = "Не удалось проверить подключение к серверу ИИ API.";
    });
})();
