(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const root = $("crm-affiliates");
  if (!root) return;
  const forms = [$("affiliate-partner-form"), $("affiliate-sale-form")];
  const selector = $("affiliate-code");
  const status = $("affiliate-status"), display = $("affiliate-output");
  const refresh = $("affiliate-refresh");
  const titles = {ecriture:"Écriture", podiumora:"Podiumora"};
  let request, authFailure, generation = 0, busy = false, ready = false;
  const node = (tag,text) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  };
  function action(label, fn) {
    const b = node("button", label);
    b.type = "button";
    b.className = "btn alt";
    b.addEventListener("click", fn);
    return b;
  }
  function say(text) { status.textContent = text; }
  function render(data) {
    if (!Array.isArray(data.partners) || !Array.isArray(data.sales)) throw Error();
    const selected = selector.value;
    selector.replaceChildren(new Option("Select a partner", ""));
    const cards = node("ul");
    cards.className = "crm-records";
    const breakdown = new Map();
    for (const sale of data.sales) {
      if (!Object.hasOwn(titles,sale.product)) continue;
      const counts = breakdown.get(sale.code) || {ecriture:0,podiumora:0};
      counts[sale.product]++;
      breakdown.set(sale.code,counts);
    }
    for (const p of data.partners) {
      selector.append(new Option(p.name, p.code));
      const item = node("li");
      const share = new URL("https://bandstandmedia.org/partners.html");
      share.searchParams.set("ref", p.code);
      const label = node("input");
      label.readOnly = true;
      label.value = share.href;
      label.setAttribute("aria-label", "Partner link for " + p.name);
      const attributed = breakdown.get(p.code) || {ecriture:0,podiumora:0};
      item.append(node("strong", p.name + (p.active ? "" : " (paused)")), label,
        node("small", "Outbound clicks: Écriture " + p.clicks.ecriture + " · Podiumora " + p.clicks.podiumora),
        node("small", "Recorded sales: Écriture " + attributed.ecriture + " · Podiumora " + attributed.podiumora),
        action("Copy partner link", async () => {
          try { await navigator.clipboard.writeText(share.href); say("Partner link copied."); }
          catch { label.focus(); label.select(); say("Copy the selected partner link."); }
        }),
        action(p.active ? "Pause tracking" : "Resume tracking", () => void save({
          action:"status", code:p.code, active:!p.active
        }, p.active ? "Tracking paused. The link still opens both sites." : "Tracking resumed.")));
      cards.append(item);
    }
    selector.value = data.partners.some(p => p.code === selected) ? selected : "";
    const sales = node("ul");
    sales.className = "crm-records";
    const names = new Map(data.partners.map(p => [p.code,p.name]));
    const counts = {ecriture: 0, podiumora: 0};
    for (const s of data.sales) {
      if (!Object.hasOwn(titles,s.product)) continue;
      counts[s.product]++;
      const item = node("li");
      item.append(node("strong", (names.get(s.code) || "Partner") + " · " + titles[s.product]),
        node("small", s.payment + " · " + (s.payoutAt ? "Payout recorded" : "Payout not recorded")));
      if (!s.payoutAt) item.append(action("Record payout already sent", () => {
        if (window.confirm("Record this payout as already sent? This action does not move money.")) {
          void save({action:"payout", payment:s.payment}, "Payout recorded. No money was sent.");
        }
      }));
      sales.append(item);
    }
    const report = node("p", "Sales you’ve recorded: Écriture " + counts.ecriture + " · Podiumora " + counts.podiumora);
    display.replaceChildren(node("h3","Partner links"), data.partners.length ? cards : node("p","No partners added yet."),
      node("h3","Recorded sales"), report, data.sales.length ? sales : node("p","No sales recorded yet."));
  }
  function lock(state) {
    busy = state;
    refresh.disabled = state;
    for (const form of forms) for (const e of form.elements) e.disabled = state || !ready;
  }
  function failure(error) {
    if (authFailure?.(error)) return;
    if (error.http === 409) say("Already recorded or changed. Refresh before trying again.");
    else if (error.http === 400) say("Check the fields and try again.");
    else if (error.http === 404) say("The affiliate backend hasn’t been deployed yet.");
    else say("The affiliate workspace couldn’t load or save. Refresh to check before retrying.");
  }
  async function run(payload, success, form) {
    if (!request || busy || (payload && !ready)) return;
    const current = generation;
    lock(true); say(payload ? "Saving…" : "Loading affiliates…");
    let saved = false;
    try {
      if (payload) {
        await request("/admin/affiliates", {method:"POST",body:JSON.stringify(payload)});
        if (current !== generation) return;
        saved = true;
        if (form) form.reset();
      }
      const data = await request("/admin/affiliates");
      if (current !== generation) return;
      render(data);
      ready = true;
      say(success || "");
    } catch (err) {
      if (current !== generation) return;
      if (err.http === 401 || err.http === 403) authFailure?.(err);
      else if (saved) say("Saved. Refresh to reload the workspace.");
      else failure(err);
    } finally {
      if (current === generation) lock(false);
    }
  }
  const save = (data, success, form) => run(data, success, form);
  refresh.addEventListener("click", () => void run());
  forms[0].addEventListener("submit", event => {
    event.preventDefault();
    if (!forms[0].reportValidity()) return;
    void save({action:"partner",name:$("affiliate-name").value}, "Partner link created.", forms[0]);
  });
  forms[1].addEventListener("submit", event => {
    event.preventDefault();
    if (!forms[1].reportValidity()) return;
    void save({action:"sale",code:selector.value,product:$("affiliate-product").value,
      payment:$("affiliate-payment").value.trim(),ownerConfirmed:$("affiliate-confirmed").checked},
    "Sale recorded as owner-confirmed.", forms[1]);
  });
  function clear() {
    generation++; ready = false; request = authFailure = null;
    status.textContent = ""; display.replaceChildren();
    selector.replaceChildren(new Option("Select a partner", ""));
    for (const form of forms) form.reset();
    root.querySelector("details").open = false;
    lock(false);
  }
  clear();
  window.BandStandAffiliates = {clear, mount(api,onAuthFailure) {
    clear(); request = api; authFailure = onAuthFailure;
  }, load: () => void run()};
})();
