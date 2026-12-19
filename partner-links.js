// The CRM validates whether the opaque partner code is active.
// A count here represents a click to a product, not a purchase or unique visitor.
(() => {
  "use strict";
  const refs = new URLSearchParams(window.location.search).getAll("ref");
  if (refs.length !== 1 || !refs[0] || refs[0].length > 64 || /[^A-Za-z0-9_-]/.test(refs[0])) return;
  const code = refs[0];
  for (const link of document.querySelectorAll("a[data-partner-destination]")) {
    const product = link.dataset.partnerDestination;
    if (product !== "ecriture" && product !== "podiumora") continue;
    const destination = new URL(link.href);
    destination.searchParams.set("ref", code);
    link.href = destination.href;
    const track = () => {
      // Text/plain is CORS-safelisted. Do not delay navigation for analytics.
      fetch("https://wcagkqfohj.execute-api.us-east-2.amazonaws.com/affiliate-click", {
        method:"POST", mode:"no-cors", credentials:"omit", keepalive:true,
        referrerPolicy:"strict-origin-when-cross-origin",
        headers:{"Content-Type":"text/plain"},
        body:JSON.stringify({code,product})
      }).catch(() => {});
    };
    link.addEventListener("click", track);
    link.addEventListener("auxclick", event => { if (event.button === 1) track(); });
  }
})();
