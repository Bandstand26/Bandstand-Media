(function (root) {
  "use strict";
  const labels = {
    food_vendor_inquiry: "Food vendor inquiry",
    homepage_vendor_signup: "Homepage vendor signup",
    vendor_page_signup: "Vendor page signup",
    vendor_questionnaire: "Vendor business questionnaire",
    homepage_signup: "Join the Movement signup",
    music_exchange_interest: "Music Exchange interest",
    district_quote: "District quote requests",
    program_interest: "Program interest",
    unknown: "Source unknown"
  };
  const answerLabels = {
    districtName: "School district", region: "State or region", product: "Product",
    schoolCount: "Estimated schools", referralCode: "Referral code (unverified)",
    profileName: "Label, artist or project name", name: "Name", contactName: "Contact name", businessName: "Business name",
    email: "Email", phone: "Phone", role: "Role", school: "School / organization",
    schoolLevel: "Program level", programName: "Band / auxiliary / creator name",
    programSize: "Program size", city: "City", state: "State",
    businessType: "Business type", industry: "Industry", industryOther: "Other industry",
    website: "Website or social link", businessDescription: "Products or services",
    interests: "Program interests", eventsInterestedIn: "Event interests",
    menuDescription: "Menu and offerings", setupNotes: "Setup requirements", notes: "Notes"
  };
  const statuses = ["New", "Contacted", "Pending Approval", "Approved", "Declined"];
  const values = a => Array.isArray(a) ? a : [];
  const interests = a => [...values(a.interests), ...values(a.eventsInterestedIn)];
  const joined = v => Array.isArray(v) ? v.join("; ") : String(v ?? "");
  const formatDate = unix => {
    const date = new Date(Number(unix) * 1000);
    return unix && Number.isFinite(date.getTime()) ? date.toLocaleString() : "Not recorded";
  };
  function filter(rows, { search = "", type = "all", role = "all", interest = "all", status = "all" } = {}) {
    const q = search.trim().toLowerCase();
    return rows.filter(row => {
      const a = row.answers || {};
      const hay = [labels[row.formSource], a.name, a.contactName, a.businessName, a.profileName, a.email,
        a.school, a.districtName, a.region, a.product, a.referralCode, a.programName, a.city, a.state, a.role, a.businessType, a.industry, a.industryOther, a.businessDescription, ...interests(a)]
        .filter(Boolean).join(" ").toLowerCase();
      return (!q || hay.includes(q)) &&
        (type === "all" || row.formSource === type) &&
        (role === "all" || a.role === role) &&
        (interest === "all" || interests(a).includes(interest)) &&
        (status === "all" || row.status === status);
    });
  }
  function vendorCsv(rows) {
    const fields = ["businessName", "contactName", "email", "phone", "city", "state",
      "businessType", "industry", "industryOther", "businessDescription", "eventsInterestedIn", "menuDescription", "setupNotes", "website"];
    const cell = value => {
      let text = joined(value);
      if (/^[\s\uFEFF]*[=+\-@]|^[\t\r\n]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    return [
      ["Form", ...fields.map(x => answerLabels[x]), "Status", "Submitted"].map(cell).join(","),
      ...rows.filter(row => row.vendorKey).map(row =>
        [labels[row.formSource], ...fields.map(x => row.answers[x]), row.status, formatDate(row.createdAt)].map(cell).join(","))
    ].join("\r\n");
  }
  function create(doc, api) {
    const el = id => doc.getElementById(id);
    let rows = [], shown = [], generation = 0;
    const fields = ["search", "type", "role", "interest", "status"];
    const node = (tag, text, cls) => {
      const e = doc.createElement(tag);
      if (text != null) e.textContent = text;
      if (cls) e.className = cls;
      return e;
    };
    function note(text) { el("notice").textContent = text; }
    function options(id, all, pairs) {
      const select = el(id), prior = select.value;
      select.replaceChildren(node("option", all));
      select.firstChild.value = "all";
      pairs.forEach(([key, text]) => {
        const option = node("option", text);
        option.value = key;
        select.append(option);
      });
      select.value = pairs.some(([key]) => key === prior) ? prior : "all";
    }
    function build(row) {
      const a = row.answers, article = node("article", null, "lead"), content = node("div");
      const title = a.districtName || a.businessName || a.profileName || a.name || a.contactName || a.email || "Name not provided";
      const who = [a.contactName !== title ? a.contactName : "", a.industry || a.businessType || a.role,
        a.school, a.email !== title ? a.email : ""].filter(Boolean);
      content.append(node("span", labels[row.formSource], "pill"), node("h3", title),
        node("p", who.join(" · "), "meta"), node("p", "Submitted: " + formatDate(row.createdAt), "meta"));
      if (interests(a).length) content.append(node("p", "Interested in: " + interests(a).join(", "), "meta"));
      const details = node("details"), answers = node("dl", null, "answers");
      details.append(node("summary", "View form answers"));
      Object.entries(answerLabels).forEach(([key, label]) => {
        if (a[key] != null && joined(a[key])) answers.append(node("dt", label), node("dd", joined(a[key])));
      });
      if (answers.children.length) details.append(answers);
      if (row.formSource === "unknown") details.append(node("p", "Older signup. The form source and role were not recorded.", "meta"));
      if (!details.lastChild || details.lastChild.tagName === "SUMMARY") details.append(node("p", "No additional answers were recorded.", "meta"));
      content.append(details);
      article.append(content);
      if (row.vendorKey) {
        const label = node("label", "Vendor status ", "meta"), select = node("select");
        statuses.forEach(status => {
          const option = node("option", status); option.value = status; select.append(option);
        });
        select.value = row.status || "New";
        select.addEventListener("change", async () => {
          const pending = generation, next = select.value, prior = row.status || "New";
          select.disabled = true;
          try {
            await api("/admin/vendor-leads", {
              method: "PATCH", body: JSON.stringify({ email: row.vendorKey, leadStatus: next })
            });
            if (pending !== generation) return;
            row.status = next;
            note("Vendor status saved.");
            render();
          } catch (error) {
            if (pending !== generation) return;
            select.value = prior;
            note(error.message);
          } finally { select.disabled = false; }
        });
        label.append(select);
        article.append(label);
      }
      return article;
    }
    function render() {
      shown = filter(rows, Object.fromEntries(fields.map(id => [id, el(id).value])));
      el("total").textContent = rows.length;
      el("food").textContent = rows.filter(x => x.formSource === "food_vendor_inquiry").length;
      el("program").textContent = rows.filter(x => x.formSource === "program_interest").length;
      el("unknown").textContent = rows.filter(x => x.formSource === "unknown").length;
      const fragment = doc.createDocumentFragment();
      if (!shown.length) fragment.append(node("div", "No submissions match these filters.", "panel empty"));
      else shown.forEach(row => fragment.append(build(row)));
      el("leads").replaceChildren(fragment);
      el("export").disabled = !shown.some(x => x.vendorKey);
      el("export").textContent = "Export shown vendor leads (" + shown.filter(x => x.vendorKey).length + ")";
    }
    async function load() {
      const pending = ++generation;
      note("Loading submissions…");
      try {
        const data = await api("/admin/vendor-leads?view=submissions");
        if (pending !== generation) return;
        if (!Array.isArray(data?.submissions)) throw Error("The Submissions Inbox is waiting for its backend update.");
        rows = data.submissions.filter(row => Object.hasOwn(labels, row.formSource) && row.answers && typeof row.answers === "object");
        options("type", "All forms", Object.entries(labels));
        const selected = list => [...new Set(list.filter(x => typeof x === "string" && x))].sort().map(x => [x, x]);
        options("role", "All roles", selected(rows.map(x => x.answers.role)));
        options("interest", "All interests", selected(rows.flatMap(x => interests(x.answers))));
        const warning = el("programWarning");
        warning.hidden = data.programInterestAvailable === true;
        warning.textContent = warning.hidden ? "" : "Program-interest submissions are not connected yet. Other forms are shown below.";
        render();
        note(rows.length + " submissions loaded.");
      } catch (error) {
        if (pending !== generation) return;
        rows = [];
        render();
        note(error.message);
      }
    }
    function clear() {
      ++generation;
      rows = [];
      shown = [];
      el("leads").replaceChildren();
      el("export").disabled = true;
      el("programWarning").hidden = true;
      el("programWarning").textContent = "";
      note("");
    }
    doc.getElementById("export").addEventListener("click", () => {
      if (!shown.some(x => x.vendorKey)) return;
      const url = URL.createObjectURL(new Blob([vendorCsv(shown)], { type: "text/csv;charset=utf-8" }));
      const link = node("a");
      link.href = url;
      link.download = "bandstand-filtered-vendor-leads.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    el("refresh").addEventListener("click", load);
    fields.forEach(id => el(id).addEventListener("input", render));
    options("type", "All forms", Object.entries(labels));
    return { load, clear };
  }
  root.BandStandInbox = { create, filter, vendorCsv };
})(globalThis);
