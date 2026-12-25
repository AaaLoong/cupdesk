"use strict";

const form = document.querySelector(".signin form");
const warning = form.querySelector('[role="alert"]');
form.addEventListener("submit", async event => {
  event.preventDefault();
  const button = form.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = "正在登录…";
  warning.hidden = true;
  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.ok) throw Error(data.error || "暂时无法登录，请稍后重试。");
    location.replace("/");
  } catch (error) {
    warning.textContent = error.message;
    warning.hidden = false;
    form.elements.password.value = "";
    form.elements.password.focus();
  } finally {
    button.disabled = false;
    button.textContent = "登录";
  }
});
