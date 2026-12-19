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
  const invite = $("affiliate-invite-dialog");
  const inviteForm = $("affiliate-invite-form");
  const inviteEmail = $("affiliate-invite-email");
  const inviteReview = $("affiliate-invite-review");
  const inviteSend = $("affiliate-invite-send");
  const inviteEdit = $("affiliate-invite-edit");
  const inviteCancel = $("affiliate-invite-cancel");
  const inviteStatus = $("affiliate-invite-status");
  let request, authFailure, generation = 0, busy = false, ready = false;
  let inviteCode = "", recipient = "", inviteSending = false, inviteSource = null;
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
      if (p.active) {
        if (p.inviteStatus === "submitted") item.append(node("small", "Invitation submitted"));
        else if (p.inviteStatus === "sending") item.append(node("small", "Invitation pending confirmation. Check before retrying."));
        else {
          const button = action("Invite affiliate", () => openInvite(p, button));
          item.append(button);
        }
      }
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
  function clearInvite() {
    inviteCode = recipient = "";
    inviteSending = false;
    inviteSource = null;
    inviteForm.reset();
    inviteEmail.value = "";
    $("affiliate-invite-partner").textContent = "";
    $("affiliate-invite-recipient").textContent = "";
    inviteStatus.textContent = "";
    inviteForm.hidden = false;
    inviteReview.hidden = true;
    inviteSend.disabled = true;
    inviteEdit.disabled = inviteCancel.disabled = false;
    if (invite.open) invite.close();
  }

  function openInvite(partner, source) {
    if (!request || !ready || busy || invite.open || !partner.active) return;
    clearInvite();
    inviteCode = partner.code;
    inviteSource = source;
    $("affiliate-invite-partner").textContent = partner.name;
    invite.showModal();
    inviteEmail.focus();
  }

  inviteForm.addEventListener("submit", event => {
    event.preventDefault();
    if (!request || !invite.open || !inviteCode || inviteSending || !inviteForm.reportValidity()) return;
    const email = inviteEmail.value.trim().toLowerCase();
    if (!email || email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      inviteStatus.textContent = "Enter a valid email address.";
      return;
    }
    recipient = email;
    $("affiliate-invite-recipient").textContent = recipient;
    inviteStatus.textContent = "";
    inviteForm.hidden = true;
    inviteReview.hidden = false;
    inviteSend.disabled = false;
    $("affiliate-invite-recipient").focus();
  });

  inviteEdit.addEventListener("click", () => {
    if (inviteSending) return;
    recipient = "";
    $("affiliate-invite-recipient").textContent = "";
    inviteStatus.textContent = "";
    inviteSend.disabled = true;
    inviteReview.hidden = true;
    inviteForm.hidden = false;
    inviteEmail.focus();
  });

  function cancelInvite() {
    if (!inviteSending) clearInvite();
  }
  inviteCancel.addEventListener("click", cancelInvite);
  invite.addEventListener("cancel", event => {
    event.preventDefault();
    cancelInvite();
  });

  inviteSend.addEventListener("click", async () => {
    if (!request || !ready || !invite.open || inviteReview.hidden || !inviteCode || !recipient || busy || inviteSend.disabled) return;
    const current = generation;
    const email = recipient;
    lock(true);
    inviteSending = true;
    inviteSend.disabled = inviteEdit.disabled = inviteCancel.disabled = true;
    inviteStatus.textContent = "Sending invitation…";
    try {
      const result = await request("/admin/affiliates", {
        method:"POST", body:JSON.stringify({action:"invite", code:inviteCode, email, ownerConfirmed:true})
      });
      if (current !== generation) return;
      if (result?.invited !== true) throw Error("Invitation outcome not confirmed");
      if (inviteSource) {
        inviteSource.disabled = true;
        inviteSource.textContent = "Invitation submitted";
      }
      clearInvite();
      say("Invitation submitted for " + email + ". Delivery isn’t confirmed.");
    } catch (error) {
      if (current !== generation) return;
      if ((error.http === 401 || error.http === 403) && authFailure?.(error)) return;
      recipient = "";
      if (error.http === 409) {
        const conflicts = {
          partner_inactive:"This partner is paused. Refresh Affiliates before proceeding.",
          already_invited:"That email address is already linked to an invitation. No new invitation was sent.",
          invite_already_started:"An invitation for this partner has already been submitted or is pending. Check before trying again."
        };
        inviteStatus.textContent = Object.hasOwn(conflicts, error.code) ? conflicts[error.code] :
          "An invitation may already exist, or this partner may be paused. Check before trying again.";
      } else if (error.http === 400) inviteStatus.textContent = "Check the email address and partner details before trying again.";
      else inviteStatus.textContent = "We couldn’t confirm whether the invitation was sent. Check before trying again.";
      inviteCancel.focus();
    } finally {
      if (current === generation) {
        inviteSending = false;
        inviteEdit.disabled = inviteCancel.disabled = false;
        lock(false);
      }
    }
  });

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
    clearInvite();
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
