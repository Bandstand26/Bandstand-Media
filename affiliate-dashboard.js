(() => {
  "use strict";
  const API = "https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com";
  const SIGNIN_DOMAIN = "https://bandstand-affiliates-950725739970.auth.us-east-2.amazoncognito.com";
  const CALLBACK = "https://bandstandmedia.org/affiliate-dashboard.html";
  const PKCE_KEY = "bs_affiliate_pkce";
  const PRODUCTS = { ecriture:"Écriture", podiumora:"Podiumora" };
  const el = id => document.getElementById("portal-" + id);
  let config = null, token = "", generation = 0;
  const say = message => { el("status").textContent = message; };
  const node = (tag, text) => {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    return item;
  };
  const asBase64url = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const random = () => asBase64url(crypto.getRandomValues(new Uint8Array(32)));
  const http = async (url, opts = {}) => {
    const response = await fetch(url, {cache:"no-store", credentials:"omit", ...opts});
    if (!response.ok) throw Object.assign(Error("Request failed"), {http:response.status});
    return response.json();
  };

  function reset(message = "") {
    generation++;
    token = "";
    el("report").hidden = true;
    el("name").textContent = "";
    el("link").value = "";
    el("totals").replaceChildren();
    el("sales").replaceChildren();
    el("empty").hidden = true;
    el("signout").hidden = true;
    el("login").hidden = false;
    el("signin").hidden = !config;
    el("signin").disabled = false;
    say(message);
  }

  function formatDate(value) {
    const date = new Date(value);
    if (typeof value !== "string" || !Number.isFinite(date.getTime())) throw Error("Invalid date");
    return date.toLocaleDateString(undefined, {year:"numeric",month:"short",day:"numeric",timeZone:"America/Chicago"});
  }
  function render(report) {
    const person = report?.partner;
    if (typeof person?.name !== "string" || typeof person.code !== "string" ||
        !person.code || person.code.length > 64 || /[^A-Za-z0-9_-]/.test(person.code) ||
        !Array.isArray(report.sales) || report.sales.length > 100 || report.nextCursor !== null) {
      throw Error("Invalid referral report");
    }
    const cards = Object.entries(PRODUCTS).map(([id, name]) => {
      const totals = report.totals?.[id];
      if (!totals || ["sales","paid","unpaid"].some(key => !Number.isSafeInteger(totals[key]) || totals[key] < 0) ||
          totals.paid + totals.unpaid !== totals.sales) throw Error("Invalid referral totals");
      const card = node("article");
      card.className = "feature";
      const metrics = node("dl");
      for (const [key, label] of [["sales","Confirmed sales"],["paid","Payout recorded"],["unpaid","Payout not recorded"]]) {
        const row = node("div");
        row.append(node("dt", label), node("dd", String(totals[key])));
        metrics.append(row);
      }
      card.append(node("h2", name), metrics);
      return card;
    });
    const sales = report.sales.map(sale => {
      if (!sale || !Object.hasOwn(PRODUCTS, sale.product)) throw Error("Unknown product");
      const row = node("li");
      row.append(
        node("strong", PRODUCTS[sale.product]),
        node("span", "Recorded: " + formatDate(sale.recordedAt)),
        node("span", sale.payoutAt == null ? "Payout not recorded" : "Payout recorded: " + formatDate(sale.payoutAt))
      );
      return row;
    });
    const referral = new URL("/partners.html", CALLBACK);
    referral.searchParams.set("ref", person.code);
    el("name").textContent = person.name;
    el("link").value = referral.href;
    el("totals").replaceChildren(...cards);
    el("sales").replaceChildren(...sales);
    el("empty").hidden = sales.length !== 0;
    el("login").hidden = true;
    el("signin").hidden = true;
    el("report").hidden = false;
    el("name").focus();
  }

  async function getReport(current) {
    say("Loading your referral sales…");
    el("signin").hidden = true;
    el("signout").hidden = false;
    try {
      const report = await http(API + "/affiliate/me", {headers:{Authorization:"Bearer " + token}});
      if (current !== generation) return;
      render(report);
      say("");
    } catch (error) {
      if (current !== generation) return;
      if (error.http === 403) reset("This sign-in isn’t linked to an active affiliate account. Contact the person who invited you.");
      else if (error.http === 401) reset("Your session expired. Please sign in again.");
      else reset("Your affiliate report is unavailable right now. Please try again.");
    }
  }

  async function startSignIn() {
    if (!config) return;
    const current = generation;
    el("signin").disabled = true;
    try {
      const verifier = random();
      const state = random();
      const challenge = asBase64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
      if (current !== generation) return;
      sessionStorage.setItem(PKCE_KEY, JSON.stringify({state,verifier}));
      const url = new URL("/oauth2/authorize", SIGNIN_DOMAIN);
      url.search = new URLSearchParams({
        response_type:"code", client_id:config.clientId, scope:"openid email",
        redirect_uri:CALLBACK, code_challenge_method:"S256", code_challenge:challenge, state
      }).toString();
      location.assign(url.href);
    } catch {
      if (current === generation) reset("Secure sign-in couldn’t start. Try again in your browser.");
    }
  }

  async function boot() {
    const current = generation;
    const params = new URLSearchParams(location.search);
    const callback = params.has("code") || params.has("error") || params.has("state");
    let pending = null;
    if (callback) {
      history.replaceState(null,"",CALLBACK);
      try {
        const saved = sessionStorage.getItem(PKCE_KEY);
        sessionStorage.removeItem(PKCE_KEY);
        pending = JSON.parse(saved || "null");
      } catch {}
    }
    say("Checking affiliate sign-in…");
    try {
      const data = await http(API + "/affiliate-portal-config");
      if (current !== generation) return;
      if (data?.domain !== SIGNIN_DOMAIN || !/^[a-z0-9]{1,128}$/.test(data?.clientId || "")) throw Error("Invalid affiliate setup");
      config = {clientId:data.clientId};
    } catch {
      if (current === generation) reset("Affiliate sign-in is unavailable right now. If you just received an invitation, check back later.");
      return;
    }
    if (!callback) {
      el("signin").hidden = false;
      say("");
      return;
    }
    try {
      const codes = params.getAll("code"), states = params.getAll("state");
      if (params.has("error") || codes.length !== 1 || !codes[0] ||
          states.length !== 1 || states[0] !== pending?.state || !pending?.verifier) throw Error("Invalid sign-in state");
      say("Signing you in…");
      const result = await http(SIGNIN_DOMAIN + "/oauth2/token", {
        method:"POST", headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:new URLSearchParams({
          grant_type:"authorization_code", code:codes[0], client_id:config.clientId,
          redirect_uri:CALLBACK, code_verifier:pending.verifier
        })
      });
      if (current !== generation) return;
      if (typeof result?.id_token !== "string" || !/^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}$/.test(result.id_token)) {
        throw Error("Missing ID token");
      }
      token = result.id_token;
      await getReport(current);
    } catch {
      if (current === generation) reset("Affiliate sign-in didn’t finish. Try signing in again with your invited email.");
    }
  }

  el("signin").addEventListener("click", () => void startSignIn());
  el("signout").addEventListener("click", () => {
    reset("You’re signed out.");
    try { sessionStorage.removeItem(PKCE_KEY); } catch {}
    if (config) {
      const logout = new URL("/logout", SIGNIN_DOMAIN);
      logout.search = new URLSearchParams({client_id:config.clientId,logout_uri:CALLBACK}).toString();
      location.assign(logout.href);
    }
  });
  el("copy").addEventListener("click", async () => {
    const current = generation;
    if (!token) return;
    try {
      await navigator.clipboard.writeText(el("link").value);
      if (current === generation) say("Referral link copied.");
    } catch {
      if (current !== generation) return;
      el("link").focus();
      el("link").select();
      say("Copy the selected referral link.");
    }
  });
  addEventListener("pagehide", () => reset());
  addEventListener("pageshow", event => { if (event.persisted && !config) void boot(); });
  void boot();
})();
