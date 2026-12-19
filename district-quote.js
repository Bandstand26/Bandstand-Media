(() => {
  "use strict";
  const form = document.getElementById("district-quote-form");
  const status = document.getElementById("district-quote-status");
  const button = form.querySelector("button");
  const type = "district_quote_v1";
  const keys = ["districtName","contactName","email","region","product","schoolCount","notes"];
  let fingerprint = "", requestId = "";
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (button.disabled || !form.reportValidity()) return;
    button.disabled = true;
    status.textContent = "Sending your request…";
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const data = new FormData(form);
      const answers = Object.fromEntries(keys.map(key => [key, String(data.get(key) || "").trim()]));
      const refs = new URLSearchParams(location.search).getAll("ref");
      if (refs.length === 1 && /^[A-Za-z0-9_-]{1,64}$/.test(refs[0])) answers.referralCode = refs[0];
      const next = JSON.stringify(answers);
      if (next !== fingerprint) {
        requestId = crypto.randomUUID();
        fingerprint = next;
      }
      const response = await fetch("https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com", {
        method:"POST", credentials:"omit", cache:"no-store", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({type, answers, requestId, consent:data.get("consent") === "yes"}),
        signal:controller.signal
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || result.accepted !== type) {
        status.textContent = response.status === 400 && result.form === type && typeof result.message === "string"
          ? result.message : "We couldn't confirm your request. Your answers are still here. Please try again.";
        return;
      }
      form.reset();
      fingerprint = requestId = "";
      status.textContent = "Thanks. BandStand Media received your district quote request and will follow up by email.";
    } catch {
      status.textContent = "We couldn't confirm your request. Your answers are still here. Please try again.";
    } finally {
      clearTimeout(timeout);
      button.disabled = false;
    }
  });
  form.hidden = false;
})();
