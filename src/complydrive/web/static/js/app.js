(() => {
  const { api: baseApi, toast, logout } = window.ComplyAuth;

  const state = {
    dashboard: null,
    overdue: [],
    dueSoon: [],
    drivers: [],
    vehicles: [],
    score: null,
    digest: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => [...document.querySelectorAll(sel)];

  function headers() {
    return window.ComplyFleet?.schoolHeaders?.() || {};
  }

  async function api(path, options = {}) {
    return baseApi(path, {
      ...options,
      headers: { ...(options.headers || {}), ...headers() },
    });
  }

  function badgeFor(status) {
    const map = {
      OVERDUE: "badge-overdue",
      DUE_SOON: "badge-due",
      OK: "badge-ok",
      high: "badge-high",
      medium: "badge-medium",
      low: "badge-low",
    };
    return map[status] || "badge-ok";
  }

  function setScore(score, band) {
    const value = Number(score ?? 0);
    $("#scoreValue").textContent = Number.isFinite(value) ? value.toFixed(0) : "—";
    $("#scoreBand").textContent = band || "—";
    const ring = $("#scoreRing");
    const circumference = 2 * Math.PI * 54;
    const offset = circumference * (1 - Math.min(100, Math.max(0, value)) / 100);
    ring.style.strokeDasharray = `${circumference}`;
    ring.style.strokeDashoffset = `${offset}`;
  }

  function renderList(target, items, emptyText) {
    const el = $(target);
    if (!items.length) {
      el.innerHTML = `<li class="empty">${emptyText}</li>`;
      return;
    }
    el.innerHTML = items
      .map(
        (item) => `
      <li class="list-item">
        <div>
          <div class="item-title">${item.title}</div>
          <div class="item-sub">${item.sub}</div>
        </div>
        <span class="badge ${badgeFor(item.badge)}">${item.badgeLabel}</span>
      </li>`
      )
      .join("");
  }

  function navigate(name) {
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
    $$("[data-nav]").forEach((btn) => btn.classList.toggle("active", btn.dataset.nav === name));
    if (name === "classes") loadClasses();
    if (name === "notices") loadNotices();
    if (name === "reports") loadReports();
  }

  function fillRenewIds() {
    const type = $("#renewEntityType").value;
    const select = $("#renewEntityId");
    if (type === "driver") {
      select.innerHTML = state.drivers
        .map((d) => `<option value="${d.driver_id}">${d.full_name} · ${d.driver_id}</option>`)
        .join("");
      $("#renewDocType").value = "LICENCE";
    } else {
      select.innerHTML = state.vehicles
        .map((v) => `<option value="${v.vehicle_id}">${v.plate_number} · ${v.vehicle_id}</option>`)
        .join("");
      $("#renewDocType").value = "INSURANCE";
    }
  }

  function renderPriority() {
    const combined = [
      ...state.overdue.map((d) => ({
        title: `${d.entity_id} · ${d.doc_type}`,
        sub: `Expired ${d.expiry_date}`,
        badge: "OVERDUE",
        badgeLabel: "OVERDUE",
      })),
      ...state.dueSoon.slice(0, 5).map((d) => ({
        title: `${d.entity_id} · ${d.doc_type}`,
        sub: `Due ${d.expiry_date} · ${d.days_until_expiry} days left`,
        badge: "DUE_SOON",
        badgeLabel: "DUE SOON",
      })),
    ].slice(0, 8);
    renderList("#priorityList", combined, "Everything looks clear right now.");
  }

  function renderDigest() {
    if (!state.digest) return;
    const actions = (state.digest.action_items || []).map((a) => ({
      title: a,
      sub: "Recommended this week",
      badge: "OK",
      badgeLabel: "ACTION",
    }));
    const overdue = (state.digest.overdue || []).map((d) => ({
      title: `${d.entity_id} · ${d.doc_type}`,
      sub: `Expired ${d.expiry_date}`,
      badge: "OVERDUE",
      badgeLabel: "OVERDUE",
    }));
    renderList("#digestList", [...actions, ...overdue], "No digest items yet.");
  }

  function addChat(role, text, sources = [], meta = {}) {
    const log = $("#chatLog");
    const bubble = document.createElement("div");
    bubble.className = `bubble ${role}${meta.refused ? " refused" : ""}`;
    bubble.textContent = text;
    log.appendChild(bubble);
    if (sources.length) {
      const src = document.createElement("div");
      src.className = "chat-sources";
      src.textContent = "Sources: " + sources.slice(0, 4).join(" · ");
      log.appendChild(src);
    }
    log.scrollTop = log.scrollHeight;
  }

  function fillLessonChoices() {
    const cars = $("#lessonVehicle");
    const people = $("#lessonDriver");
    if (cars) {
      cars.innerHTML = state.vehicles
        .map((v) => `<option value="${v.vehicle_id}">${v.plate_number}</option>`)
        .join("");
    }
    if (people) {
      people.innerHTML = state.drivers
        .map((d) => `<option value="${d.driver_id}">${d.full_name}</option>`)
        .join("");
    }
    const offenceDrivers = $("#offenceDriver");
    if (offenceDrivers) {
      offenceDrivers.innerHTML = state.drivers
        .map((d) => `<option value="${d.driver_id}">${d.full_name}</option>`)
        .join("");
    }
  }

  async function loadWeekly() {
    const note = await api("/compliance/weekly-note").catch(() => null);
    const host = $("#weeklyNote");
    if (host && note?.text) host.textContent = note.text;
  }

  async function sendWeek() {
    try {
      const res = await api("/compliance/weekly-note/send", { method: "POST" });
      toast(`Week note emailed to ${res.sent.email} address(es)`);
      await loadMessages();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function saveEvidence() {
    const file = $("#evidencePhoto")?.files?.[0];
    if (!file) {
      toast("Choose a photo of the new document", "err");
      return;
    }
    const kind = $("#evidenceType").value;
    const body = new FormData();
    body.append("entity_type", kind === "LICENCE" ? "driver" : "vehicle");
    body.append("entity_id", $("#evidenceEntity").value.trim());
    body.append("doc_type", kind);
    body.append("new_expiry", $("#evidenceExpiry").value);
    body.append("note", "Uploaded from the yard");
    body.append("photo", file);
    try {
      await api("/compliance/evidence", { method: "POST", body });
      toast("Expiry updated from the photo");
      await refresh();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function saveBirthday() {
    try {
      await api(`/compliance/drivers/${$("#birthDriver").value.trim()}/birthday`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date_of_birth: $("#birthDate").value }),
      });
      toast("Birthday saved. The yard will show it beside the licence date.");
      await loadYard();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function saveOffer() {
    try {
      const res = await api("/compliance/offer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          town: $("#offerTown").value.trim(),
          whatsapp: $("#offerWhatsapp").value.trim(),
          momo_number: $("#offerMomo").value.trim(),
          listed: $("#offerListed").checked,
        }),
      });
      toast(res.listed ? "School listed" : "Offer saved");
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function loadYard() {
    const yard = await api("/compliance/yard").catch(() => null);
    if (!yard) return;
    const rows = [
      ...yard.vehicles.map((v) => ({
        title: `${v.may_leave ? "May leave" : "Hold"} · ${v.plate_number}${v.branch_id ? " · " + v.branch_id : ""}`,
        sub: [...v.blocks, ...v.warnings].join(" · ") || "Documents current",
        badge: v.may_leave ? "OK" : "OVERDUE",
        badgeLabel: v.may_leave ? "LEAVE" : "HOLD",
      })),
      ...yard.instructors
        .filter((d) => !d.may_teach || d.warnings.length)
        .map((d) => ({
          title: `${d.may_teach ? "Due" : "Hold"} · ${d.full_name}`,
          sub: [...d.blocks, ...d.warnings].join(" · "),
          badge: d.may_teach ? "DUE_SOON" : "OVERDUE",
          badgeLabel: d.may_teach ? "DUE" : "HOLD",
        })),
    ];
    renderList("#yardList", rows, "No cars on the yard gate yet.");
  }

  async function loadMessages() {
    const data = await api("/compliance/messages").catch(() => null);
    const host = $("#messageList");
    if (!host || !data) return;
    host.innerHTML = "";
    if (!data.items?.length) {
      host.textContent = "No messages yet. Use Email, WhatsApp, SMS to prepare today's update.";
      return;
    }
    data.items.slice(0, 8).forEach((item) => {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = item.link;
      link.target = "_blank";
      link.rel = "noopener";
      const labels = { whatsapp: "Open WhatsApp", sms: "Open SMS", email: "Open email" };
      link.textContent = `${labels[item.channel] || "Open"} · ${item.recipient} (${item.status})`;
      li.appendChild(link);
      host.appendChild(li);
    });
  }

  async function assignLesson() {
    try {
      const res = await api("/compliance/lessons", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          vehicle_id: $("#lessonVehicle").value,
          driver_id: $("#lessonDriver").value,
          student_name: $("#lessonStudent").value.trim(),
        }),
      });
      toast(res.warning ? `Lesson booked. ${res.warning}` : "Lesson booked");
      $("#lessonStudent").value = "";
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function loadClasses() {
    const data = await api("/compliance/renewal-classes").catch(() => null);
    if (!data) return;
    const select = $("#bookClass");
    if (select) {
      select.innerHTML = (data.classes || [])
        .map((row) => `<option value="${row.id}">${row.title} · ${row.held_on}</option>`)
        .join("");
    }
    const rows = [];
    (data.bookings || []).forEach((row) => {
      rows.push({
        title: `${row.full_name} · ${row.status}`,
        sub: row.certificate_code ? `Record ${row.certificate_code}` : "Booked, not yet attended",
        badge: row.status === "certified" ? "OK" : "DUE_SOON",
        badgeLabel: row.status === "certified" ? "RECORD" : "BOOKED",
        id: row.id,
      });
    });
    const host = $("#classList");
    if (!host) return;
    host.innerHTML = "";
    if (!rows.length) {
      host.textContent = "No seats booked yet.";
      return;
    }
    rows.forEach((row) => {
      const li = document.createElement("li");
      li.textContent = `${row.title} — ${row.sub}`;
      if (row.badgeLabel === "BOOKED") {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-ghost";
        button.textContent = "Mark attended";
        button.addEventListener("click", () => attendBooking(row.id));
        li.appendChild(button);
      }
      host.appendChild(li);
    });
  }

  async function createClass() {
    try {
      await api("/compliance/renewal-classes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("#classTitle").value.trim(),
          held_on: $("#classDate").value,
          capacity: Number($("#classCapacity").value || 20),
          fee_ghs: Number($("#classFee").value || 0),
        }),
      });
      toast("Class created");
      await loadClasses();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function bookSeat() {
    try {
      await api(`/compliance/renewal-classes/${$("#bookClass").value}/book`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: $("#bookName").value.trim(),
          phone: $("#bookPhone").value.trim(),
          email: $("#bookEmail").value.trim(),
          momo_reference: $("#bookMomo")?.value.trim() || "",
        }),
      });
      toast("Seat booked");
      $("#bookName").value = "";
      await loadClasses();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function attendBooking(id) {
    try {
      const res = await api(`/compliance/renewal-bookings/${id}/attend`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paid: true }),
      });
      toast(`Training record ${res.certificate_code}`);
      await loadClasses();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function loadNotices() {
    const data = await api("/compliance/notices").catch(() => null);
    if (!data) return;
    const host = $("#noticeList");
    if (!host) return;
    host.innerHTML = "";
    if (!data.items?.length) {
      host.textContent = "No notices pasted.";
      return;
    }
    data.items.forEach((row) => {
      const li = document.createElement("li");
      li.textContent = `${row.plate || row.vehicle_id || "Unmatched"} · pay by ${row.pay_by} · ${row.status}`;
      if (row.status === "open") {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-ghost";
        button.textContent = "Clear";
        button.addEventListener("click", async () => {
          await api(`/compliance/notices/${row.id}/clear`, { method: "POST" });
          toast("Notice cleared");
          await loadNotices();
          await loadYard();
        });
        li.appendChild(button);
      }
      host.appendChild(li);
    });
  }

  async function loadReports() {
    const report = await api("/compliance/reports/company").catch(() => null);
    const host = $("#companyReport");
    if (host && report) {
      if (!report.drivers_with_offences) host.textContent = "No offences recorded yet.";
      else {
        host.textContent = report.drivers
          .map((driver) => {
            const needs = (driver.needs || []).map((need) => need.topic).join(", ");
            return `${driver.full_name}: ${driver.total} offence(s)${needs ? " → " + needs : ""}`;
          })
          .join("\n");
      }
    }
    const offences = await api("/compliance/offences").catch(() => null);
    const list = $("#offenceList");
    if (!list || !offences) return;
    list.innerHTML = "";
    (offences.items || []).forEach((row) => {
      const li = document.createElement("li");
      li.textContent = `${row.driver_id} · ${row.kind} · ${row.occurred_on}${row.ticket_number ? " · " + row.ticket_number : ""}`;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-ghost";
      button.textContent = "Report";
      button.addEventListener("click", () => openDriverReport(row.driver_id));
      li.appendChild(button);
      list.appendChild(li);
    });
    const queued = window.ComplyOffline ? await window.ComplyOffline.pending() : [];
    const status = $("#outboxStatus");
    if (status) status.textContent = queued.length ? `${queued.length} offence(s) saved on this phone, waiting for signal.` : "";
  }

  async function openDriverReport(driverId) {
    const report = await api(`/compliance/drivers/${driverId}/report`);
    const host = $("#companyReport");
    if (host) host.textContent = report.text;
    (report.needs || [])
      .filter((need) => need.status === "open")
      .forEach((need) => {
        const hostList = $("#offenceList");
        const li = document.createElement("li");
        li.textContent = `${need.topic}: ${need.reason}`;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-ghost";
        button.textContent = "Mark training done";
        button.addEventListener("click", async () => {
          await api(`/compliance/refresher/${need.id}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "done" }),
          });
          toast(`${need.topic} marked done`);
          await openDriverReport(driverId);
        });
        li.appendChild(button);
        hostList.appendChild(li);
      });
  }

  async function saveOffence() {
    const payload = {
      driver_id: $("#offenceDriver").value,
      kind: $("#offenceKind").value,
      occurred_on: $("#offenceDate").value,
      ticket_number: $("#offenceTicket").value.trim(),
      amount_text: $("#offenceAmount").value.trim(),
      raw_text: $("#offenceText").value.trim(),
      source: "traffitech",
    };
    if (!payload.occurred_on) {
      toast("Add the date on the notice", "err");
      return;
    }
    try {
      if (!navigator.onLine) throw new Error("offline");
      await api("/compliance/offences", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast("Offence added to the driver");
    } catch (err) {
      if (!window.ComplyOffline) {
        toast(err.message, "err");
        return;
      }
      await window.ComplyOffline.enqueue("offence", payload);
      toast("Saved on this phone. It will sync when the signal returns.");
    }
    $("#offenceText").value = "";
    await loadReports();
  }

  async function saveNotice() {
    try {
      await api("/compliance/notices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw_text: $("#noticeText").value }),
      });
      $("#noticeText").value = "";
      toast("Car held until the notice is cleared");
      await loadNotices();
      await loadYard();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function loadTrust() {
    const box = $("#knowledgeTrust");
    if (!box) return;
    try {
      const trust = await api("/compliance/knowledge/trust");
      const outcomes = trust.outcomes || {};
      box.textContent =
        `${trust.message} Citable official extracts: ${trust.citable}. ` +
        `Waiting for review: ${trust.pending_official}. Samples on file: ${trust.samples}. ` +
        `Outreach policy: ${outcomes.policy || "baseline"}. ` +
        `Labeled decisions: ${outcomes.labeled_decisions || 0} of ${outcomes.minimum_labeled_decisions_before_model || 200} ` +
        `before a model can replace the calendar. ` +
        (outcomes.overdue_90_days_ago == null
          ? outcomes.census_note || "No compliance snapshot from 90 days ago yet."
          : `Overdue documents 90 days ago: ${outcomes.overdue_90_days_ago}. Renewed on time after a reminder: ${outcomes.contacted_on_time || 0}.`);
      const pending = await api("/compliance/knowledge?status=pending");
      const host = $("#pendingSources");
      if (host) {
        const items = (pending.items || []).filter((d) => d.fetch_status === "live");
        host.innerHTML = "";
        if (!items.length) {
          host.textContent = "No live extracts are waiting. Fetch official sources, then approve a page before it can be quoted.";
        } else {
          items.forEach((doc) => {
            const row = document.createElement("div");
            row.className = "pending-row";
            const label = document.createElement("div");
            label.textContent = `${doc.source_name} · ${doc.authority} · ${doc.title}`;
            const approve = document.createElement("button");
            approve.type = "button";
            approve.className = "btn btn-ghost";
            approve.textContent = doc.authority === "official" ? "Approve as citable" : "Mark alert seen";
            approve.addEventListener("click", () => reviewDoc(doc.doc_key, true));
            const reject = document.createElement("button");
            reject.type = "button";
            reject.className = "btn btn-ghost";
            reject.textContent = "Reject";
            reject.addEventListener("click", () => reviewDoc(doc.doc_key, false));
            row.append(label, approve, reject);
            host.appendChild(row);
          });
        }
      }
    } catch (err) {
      box.textContent = err.message;
    }
  }

  async function reviewDoc(docKey, approve) {
    try {
      const result = await api(`/compliance/knowledge/${encodeURIComponent(docKey)}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approve, reviewer: "school-admin" }),
      });
      toast(result.citable ? "Approved and citable" : "Saved. This item is still not an official citation.");
      await loadTrust();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  function showOffline(pack) {
    const banner = $("#offlineBanner");
    if (!banner) return;
    banner.hidden = !pack;
    if (!pack) return;
    const when = pack.saved_at ? new Date(pack.saved_at).toLocaleString() : "an earlier visit";
    const text = $("#offlineBannerText");
    if (text) {
      text.textContent = `Last saved ${when}. Yard checks queue on this phone and upload when the signal returns.`;
    }
  }

  function paintBoard({ dashboard, overdue, dueSoon, drivers, vehicles, score, digest, pilot, calendar }) {
    state.dashboard = dashboard;
    state.overdue = overdue || [];
    state.dueSoon = dueSoon || [];
    state.drivers = drivers || [];
    state.vehicles = vehicles || [];
    state.score = score;
    state.digest = digest;

    $("#statOverdue").textContent = dashboard.overdue_count;
    $("#statDue").textContent = dashboard.due_soon_count;
    $("#statOk").textContent = dashboard.ok_count;
    $("#heroSub").textContent = `${dashboard.school_id} · ${dashboard.total_drivers} drivers · ${dashboard.total_vehicles} vehicles`;
    $("#recommendText").textContent = score.recommendation || "Keep baseline reminders running.";
    $("#disclaimerText").textContent = dashboard.disclaimer || "";
    setScore(score.score, score.band);

    renderPilot(pilot);
    if (calendar) renderCalendar(calendar.items || []);
    fillLessonChoices();
    renderPriority();
    renderList(
      "#overdueList",
      state.overdue.map((d) => ({
        title: `${d.entity_id} · ${d.doc_type}`,
        sub: `Expired ${d.expiry_date} · ${Math.abs(d.days_until_expiry)} days late`,
        badge: "OVERDUE",
        badgeLabel: "OVERDUE",
      })),
      "No overdue documents — nice work."
    );
    fillRenewIds();
    renderDigest();
  }

  async function rememberPack() {
    if (!window.ComplyOffline?.savePack) return;
    try {
      const pack = await api("/compliance/offline/pack");
      await window.ComplyOffline.savePack(pack);
    } catch {
      /* Keep the previous copy on this phone. */
    }
  }

  async function showSavedCopy(err) {
    const schoolId = window.ComplyFleet?.state?.schoolId;
    const pack = await window.ComplyOffline?.loadPack?.(schoolId);
    if (!pack) {
      toast(err.message, "err");
      return;
    }
    const view = window.ComplyOffline.freshen(pack);
    paintBoard({
      dashboard: view.dashboard,
      overdue: view.overdue,
      dueSoon: view.dueSoon,
      drivers: view.drivers,
      vehicles: view.vehicles,
      score: view.score,
      digest: view.digest,
      pilot: null,
      calendar: null,
    });
    if (window.ComplyFleet?.state) {
      window.ComplyFleet.state.drivers = view.drivers;
      window.ComplyFleet.state.vehicles = view.vehicles;
      window.ComplyFleet.renderFleet?.();
    }
    showOffline(pack);
    const trust = $("#knowledgeTrust");
    if (trust) {
      const saved = (pack.extracts || []).length;
      trust.textContent = saved
        ? `${saved} approved extract(s) are saved on this phone. Official answers use that copy until the signal returns.`
        : "No approved official extract is saved on this phone yet. Fees and legal steps stay refused until you approve one while online.";
    }
    toast("Showing the copy saved on this phone");
  }

  async function ask(question) {
    const q = (question || "").trim();
    if (q.length < 3) return;
    addChat("user", q);
    $("#askInput").value = "";
    if (!navigator.onLine && window.ComplyOffline?.answer) {
      const local = await window.ComplyOffline.answer(q);
      addChat("bot", local.answer, local.sources || [], { refused: local.refused });
      return;
    }
    try {
      const ans = await api(`/compliance/assistant/ask?question=${encodeURIComponent(q)}`, {
        method: "POST",
      });
      addChat("bot", ans.answer, ans.sources || [], { refused: ans.refused });
    } catch (err) {
      if (window.ComplyOffline?.answer) {
        const local = await window.ComplyOffline.answer(q);
        addChat("bot", local.answer, local.sources || [], { refused: local.refused });
        return;
      }
      addChat("bot", `Sorry — ${err.message}`);
      toast("Assistant request failed", "err");
    }
  }

  function renderPilot(board) {
    if (!board) return;
    const tip = $("#migrationTip");
    if (tip) tip.textContent = board.migration_tip || "";
    renderList(
      "#pilotActions",
      (board.next_actions || []).map((a) => ({
        title: a,
        sub: "Pilot action",
        badge: "OK",
        badgeLabel: "NEXT",
      })),
      "No pilot actions right now."
    );
    const summary = board.summary || {};
    if (summary.overdue != null) {
      $("#recommendText").textContent =
        scoreRecommendation(board) ||
        `${summary.overdue} overdue · ${summary.due_this_week} due this week · ${summary.reminder_candidates} reminder candidate(s)`;
    }
  }

  function paintOps(ops) {
    const banner = $("#opsBanner");
    if (!banner || !ops) return;
    const title = $("#opsTitle");
    const detail = $("#opsDetail");
    banner.hidden = false;
    banner.classList.remove("ok", "warn");
    if (ops.latest_status === "success") {
      banner.classList.add("ok");
      title.textContent = "Morning run succeeded";
      detail.textContent = `Last success ${ops.last_success_at}. ${ops.latest_detail}`;
    } else if (ops.latest_status === "failed") {
      banner.classList.add("warn");
      title.textContent = "Morning run failed";
      const last = ops.last_success_at
        ? `Last success ${ops.last_success_at}. `
        : "No successful morning run yet. ";
      detail.textContent = last + (ops.latest_detail || "");
    } else {
      banner.classList.add("warn");
      title.textContent = "Morning run has not started";
      detail.textContent =
        "Prefect sends the 30, 14, and 7 day reminders at 06:00 Accra time. This line updates after that run.";
    }
  }

  function scoreRecommendation(board) {
    const actions = board.next_actions || [];
    return actions[0] || "";
  }

  function renderCalendar(items) {
    renderList(
      "#calendarList",
      (items || []).map((d) => ({
        title: `${d.entity_id} · ${d.doc_type}`,
        sub: `Expires ${d.expiry_date} · ${d.days_until_expiry} day(s)`,
        badge: d.status,
        badgeLabel: d.status.replace("_", " "),
      })),
      "No expiries in the next 90 days."
    );
  }

  async function refresh() {
    try {
      const [dashboard, overdue, dueSoon, drivers, vehicles, score, digest, pilot, calendar] =
        await Promise.all([
          api("/compliance/dashboard"),
          api("/compliance/overdue"),
          api("/compliance/due-soon"),
          api("/compliance/drivers"),
          api("/compliance/vehicles"),
          api("/compliance/score"),
          api("/compliance/digest/weekly"),
          api("/compliance/pilot/board").catch(() => null),
          api("/compliance/calendar?horizon_days=90").catch(() => null),
        ]);
      paintBoard({
        dashboard,
        overdue: overdue.items || [],
        dueSoon: dueSoon.items || [],
        drivers,
        vehicles,
        score,
        digest,
        pilot,
        calendar,
      });
      api("/compliance/ops/status").then(paintOps).catch(() => {});
      showOffline(null);
      await rememberPack();
    } catch (err) {
      await showSavedCopy(err);
      return;
    }

    try {
      await loadYard();
      await loadMessages();
      await loadWeekly();
      await loadClasses();
      await loadNotices();
      await loadTrust();
      const nextYear = new Date();
      nextYear.setFullYear(nextYear.getFullYear() + 1);
      if ($("#renewExpiry")) $("#renewExpiry").value = nextYear.toISOString().slice(0, 10);
      if (window.ComplyFleet?.loadFleet) await window.ComplyFleet.loadFleet();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  function bind() {
    $$("[data-nav]").forEach((btn) =>
      btn.addEventListener("click", () => navigate(btn.dataset.nav))
    );

    $("#btnRefresh")?.addEventListener("click", () => refresh().then(() => toast("Updated")));
    $("#btnLogout")?.addEventListener("click", logout);
    $("#renewEntityType")?.addEventListener("change", fillRenewIds);
    $("#btnImportFromVehicles")?.addEventListener("click", () => $("#btnOpenImport")?.click());

    async function queueReminders() {
      try {
        const planned = await api("/compliance/reminders/plan", { method: "POST" });
        const sent = await api("/compliance/reminders/dispatch", { method: "POST" });
        toast(`Email, WhatsApp, and SMS ready for ${sent.sent} update(s) from ${planned.queued} document(s)`);
        await refresh();
      } catch (err) {
        toast(err.message, "err");
      }
    }
    $("#btnPlanReminders")?.addEventListener("click", queueReminders);
    $("#btnPilotReminders")?.addEventListener("click", queueReminders);
    $("#btnAssignLesson")?.addEventListener("click", assignLesson);
    $("#btnCreateClass")?.addEventListener("click", createClass);
    $("#btnBookSeat")?.addEventListener("click", bookSeat);
    $("#btnSaveNotice")?.addEventListener("click", saveNotice);
    $("#btnSaveOffence")?.addEventListener("click", saveOffence);
    if ($("#offenceDate") && !$("#offenceDate").value) {
      $("#offenceDate").value = new Date().toISOString().slice(0, 10);
    }
    window.addEventListener("online", () => {
      window.ComplyOffline?.flush()
        .then(() => loadReports())
        .catch(() => {});
    });
    $("#btnEvidence")?.addEventListener("click", saveEvidence);
    $("#btnSendWeek")?.addEventListener("click", sendWeek);
    $("#btnOffer")?.addEventListener("click", saveOffer);
    $("#btnBirthday")?.addEventListener("click", saveBirthday);
    if ($("#classDate") && !$("#classDate").value) {
      $("#classDate").value = new Date().toISOString().slice(0, 10);
    }

    $("#btnRenew")?.addEventListener("click", async () => {
      const body = {
        entity_type: $("#renewEntityType").value,
        entity_id: $("#renewEntityId").value,
        doc_type: $("#renewDocType").value,
        new_expiry: $("#renewExpiry").value,
        actor: "web-ui",
      };
      try {
        const res = await api("/compliance/renewals/record", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        toast(`Renewed ${res.doc_type} → ${res.new_expiry}`);
        await refresh();
        navigate("overview");
      } catch (err) {
        toast(err.message, "err");
      }
    });

    $("#btnAsk")?.addEventListener("click", () => ask($("#askInput").value));
    $("#askInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") ask($("#askInput").value);
    });
    $$("#askChips .chip").forEach((chip) =>
      chip.addEventListener("click", () => ask(chip.dataset.q))
    );

    $("#btnIngestSources")?.addEventListener("click", async () => {
      const box = $("#knowledgeTrust");
      if (box) box.textContent = "Fetching allowlisted sites. Nothing is cited until you approve the extract.";
      try {
        const result = await api("/compliance/knowledge/ingest", { method: "POST" });
        toast(
          `Fetched ${result.live_accepted || 0} page(s), rejected ${result.live_rejected || 0}. Review is still required.`
        );
        await loadTrust();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    addChat(
      "bot",
      "I can read this school's overdue list. I quote a fee, law, or official step only after a person approves a live extract from DVLA, NRSA, NIC, GRA, the police, the ministry, or the legislation catalogue."
    );
  }

  let deferredInstall = null;
  const installBtn = $("#btnInstall");
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const isStandalone =
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;
  if (installBtn && !isStandalone) {
    installBtn.hidden = false;
    installBtn.textContent = isIos ? "Add to Home" : "Install app";
  }
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstall = e;
    if (installBtn) {
      installBtn.hidden = false;
      installBtn.textContent = "Install app";
    }
  });
  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (!deferredInstall) {
        toast(
          isIos
            ? "iPhone/iPad: tap Share, then Add to Home Screen"
            : "Use your browser menu → Install app / Add to Home screen",
          "ok"
        );
        return;
      }
      deferredInstall.prompt();
      const choice = await deferredInstall.userChoice;
      deferredInstall = null;
      installBtn.hidden = true;
      toast(choice.outcome === "accepted" ? "App installed" : "Install dismissed");
    });
  }
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }

  bind();
  window.ComplyApp = { refresh, navigate, state };

  (async () => {
    try {
      await window.ComplyFleetBoot?.();
      await refresh();
    } catch (err) {
      toast(err.message, "err");
    }
  })();
})();
