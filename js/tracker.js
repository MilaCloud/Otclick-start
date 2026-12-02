(function () {
"use strict";
var dialog = document.getElementById("jobDialog");
var titleEl = document.getElementById("jobTitle");
var companyEl = document.getElementById("jobCompany");
var statusEl = document.getElementById("jobStatus");
var err = document.getElementById("jobError");
var lastFocus = null;
function openDialog(status) {
lastFocus = document.activeElement;
statusEl.value = status || "planned";
err.classList.remove("is-shown");
if (typeof dialog.showModal === "function") dialog.showModal();
else dialog.setAttribute("open", "");
titleEl.focus();
}
function closeDialog() {
if (typeof dialog.close === "function") dialog.close();
else dialog.removeAttribute("open");
if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
}
function updateCounts() {
document.querySelectorAll("[data-count]").forEach(function (el) {
var list = document.querySelector('[data-list="' + el.dataset.count + '"]');
el.textContent = list ? list.children.length : 0;
});
}
function saveJob() {
var title = titleEl.value.trim();
var company = companyEl.value.trim();
if (!title || !company) {
err.classList.add("is-shown");
(title ? companyEl : titleEl).focus();
return;
}
err.classList.remove("is-shown");
var list = document.querySelector('[data-list="' + statusEl.value + '"]');
var now = new Date();
var date = String(now.getDate()).padStart(2, "0") + "." + String(now.getMonth() + 1).padStart(2, "0");
var card = document.createElement("article");
card.className = "job is-new";
var b = document.createElement("b"); b.textContent = title;
var c = document.createElement("span"); c.textContent = company;
var meta = document.createElement("div"); meta.className = "job-meta";
var m1 = document.createElement("span"); m1.textContent = "Новая вакансия";
var m2 = document.createElement("span"); m2.textContent = date;
meta.appendChild(m1); meta.appendChild(m2);
card.appendChild(b); card.appendChild(c); card.appendChild(meta);
list.appendChild(card);
titleEl.value = ""; companyEl.value = "";
updateCounts();
closeDialog();
}
document.getElementById("addJobBtn").addEventListener("click", function () { openDialog("planned"); });
document.querySelectorAll(".col-add").forEach(function (b) {
b.addEventListener("click", function () { openDialog(b.dataset.status); });
});
document.getElementById("cancelJob").addEventListener("click", closeDialog);
document.getElementById("saveJob").addEventListener("click", saveJob);
document.getElementById("jobForm").addEventListener("submit", function (e) { e.preventDefault(); saveJob(); });
dialog.addEventListener("click", function (e) { if (e.target === dialog) closeDialog(); });
dialog.addEventListener("cancel", function () {
if (lastFocus && typeof lastFocus.focus === "function") setTimeout(function () { lastFocus.focus(); }, 0);
});
updateCounts();
})();
