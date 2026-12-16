"use strict";
const exchangeForm = document.querySelector("#exchange-form");
if (exchangeForm) {
  const button = exchangeForm.querySelector('button[type="submit"]');
  const status = document.querySelector("#exchange-status");
  const type = "music_exchange_interest_v1";
  button.disabled = false;
  exchangeForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (button.disabled || !exchangeForm.reportValidity()) return;
    const fields = new FormData(exchangeForm);
    const answers = Object.fromEntries(["contactName", "profileName", "email", "role", "website", "notes"]
      .map(name => [name, String(fields.get(name) || "").trim()]));
    button.disabled = true;
    status.textContent = "Sending…";
    try {
      const response = await fetch("https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({type, answers, consent: fields.has("consent")}),
        signal: AbortSignal.timeout(15000)
      });
      const data = await response.json();
      if (!response.ok || data.accepted !== type) {
        status.textContent = response.status === 400 && data.message ?
          data.message : "We couldn’t save your inquiry. Your answers are still here; please try again.";
        return;
      }
      exchangeForm.reset();
      status.textContent = "Thanks. Your Music Exchange inquiry was received.";
    } catch {
      status.textContent = "We couldn’t confirm receipt. Your answers are still here; you can try again.";
    } finally {
      button.disabled = false;
    }
  });
}
