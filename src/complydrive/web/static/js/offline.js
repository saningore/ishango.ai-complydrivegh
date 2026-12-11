/* Queue yard events on the phone, then upload each one once. */
(() => {
  const DB = "complydrive-outbox";
  const STORE = "events";

  function deviceId() {
    const key = "complydrive-device";
    let value = localStorage.getItem(key);
    if (!value) {
      value = `web-${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem(key, value);
    }
    return value;
  }

  function openDb() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB, 1);
      request.onupgradeneeded = () => {
        request.result.createObjectStore(STORE, { keyPath: "event_id" });
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  async function enqueue(kind, payload) {
    const event = {
      event_id: crypto.randomUUID(),
      kind,
      payload,
      created_at: new Date().toISOString(),
    };
    const db = await openDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).put(event);
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
    return event;
  }

  async function pending() {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, "readonly");
      const request = tx.objectStore(STORE).getAll();
      request.onsuccess = () => resolve(request.result || []);
      request.onerror = () => reject(request.error);
    });
  }

  async function remove(eventId) {
    const db = await openDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).delete(eventId);
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
  }

  async function flush() {
    if (!navigator.onLine) return { skipped: true };
    const events = await pending();
    if (!events.length) return { accepted: 0 };
    const headers = {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(window.ComplyFleet?.schoolHeaders?.() || {}),
    };
    const res = await fetch("/sync/events", {
      method: "POST",
      credentials: "same-origin",
      headers,
      body: JSON.stringify({
        device_id: deviceId(),
        events: events.map((event) => ({
          event_id: event.event_id,
          kind: event.kind,
          payload: event.payload,
        })),
      }),
    });
    if (!res.ok) throw new Error("Sync failed");
    const body = await res.json();
    const done = new Set(
      (body.results || [])
        .filter((row) => row.status === "applied" || row.status === "duplicate")
        .map((row) => row.event_id)
    );
    for (const eventId of done) await remove(eventId);
    return body;
  }

  const CACHE_DB = "complydrive-cache";
  const PACKS = "packs";
  const OFFICIAL_MARKERS = [
    "fee", "fees", "cost", "price", "premium", "charge", "law", "act", "legal",
    "regulation", "fine", "penalty", "licence", "license", "insurance", "roadworthy",
    "nrsa", "dvla", "customs", "nic", "mttd", "gra",
  ];

  function openCache() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(CACHE_DB, 1);
      request.onupgradeneeded = () => {
        request.result.createObjectStore(PACKS, { keyPath: "id" });
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  async function savePack(pack) {
    const row = { ...pack, id: pack.school_id || "current" };
    const db = await openCache();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(PACKS, "readwrite");
      tx.objectStore(PACKS).put(row);
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
    return row;
  }

  async function loadPack(schoolId) {
    const db = await openCache();
    const rows = await new Promise((resolve, reject) => {
      const tx = db.transaction(PACKS, "readonly");
      const request = tx.objectStore(PACKS).getAll();
      request.onsuccess = () => resolve(request.result || []);
      request.onerror = () => reject(request.error);
    });
    if (!rows.length) return null;
    if (schoolId) {
      const match = rows.find((row) => row.id === schoolId || row.school_id === schoolId);
      if (match) return match;
    }
    return rows.sort((a, b) => String(b.saved_at || "").localeCompare(String(a.saved_at || "")))[0];
  }

  function localToday() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, "0");
    const day = String(now.getDate()).padStart(2, "0");
    return `${now.getFullYear()}-${month}-${day}`;
  }

  function daysUntil(expiry, today) {
    const [year, month, day] = String(expiry).slice(0, 10).split("-").map(Number);
    const [ty, tm, td] = today.split("-").map(Number);
    if (!year || !ty) return 0;
    return Math.round((Date.UTC(year, month - 1, day) - Date.UTC(ty, tm - 1, td)) / 86400000);
  }

  function statusFor(days, windowDays) {
    if (days < 0) return "OVERDUE";
    if (days <= windowDays) return "DUE_SOON";
    return "OK";
  }

  function scoreOpenDays(days, reminders, offsets) {
    const marks = offsets && offsets.length ? offsets.map(Number) : [30, 14, 7];
    const minOff = Math.min(...marks);
    const maxOff = Math.max(...marks);
    const sent = Number(reminders) || 0;
    let prob;
    if (days < 0) {
      prob = Math.min(0.95, 0.7 + 0.05 * Math.min(5, Math.abs(days)) - 0.03 * sent);
    } else if (marks.includes(days) || days <= minOff) {
      prob = Math.min(0.85, 0.45 + (minOff - Math.min(days, minOff)) * 0.02 - 0.04 * sent);
    } else if (days <= maxOff) {
      prob = 0.35;
    } else {
      prob = 0.15;
    }
    const band = prob >= 0.6 ? "high" : prob >= 0.35 ? "medium" : "low";
    return { prob, band };
  }

  function freshen(pack) {
    const copy = JSON.parse(JSON.stringify(pack));
    const today = localToday();
    const windowDays = Number(copy.due_soon_days ?? 30);
    const offsets = copy.reminder_offsets || [30, 14, 7];
    const docs = [];
    for (const driver of copy.drivers || []) {
      for (const doc of driver.documents || []) {
        doc.days_until_expiry = daysUntil(doc.expiry_date, today);
        doc.status = statusFor(doc.days_until_expiry, windowDays);
        docs.push(doc);
      }
      const licence = (driver.documents || []).find((doc) => doc.doc_type === "LICENCE");
      const days = licence ? licence.days_until_expiry : daysUntil(driver.licence_expiry || today, today);
      const scored = scoreOpenDays(days, 0, offsets);
      driver.risk_score = Math.round(scored.prob * 10000) / 10000;
      driver.risk_band = scored.band;
    }
    for (const vehicle of copy.vehicles || []) {
      for (const doc of vehicle.documents || []) {
        doc.days_until_expiry = daysUntil(doc.expiry_date, today);
        doc.status = statusFor(doc.days_until_expiry, windowDays);
        docs.push(doc);
      }
    }
    const overdue = docs.filter((doc) => doc.status === "OVERDUE");
    const dueSoon = docs.filter((doc) => doc.status === "DUE_SOON");
    const ok = docs.filter((doc) => doc.status === "OK");
    // School score uses the same high-risk count the server stored. Driver badges
    // above use the calendar formula on their own.
    const high = Number(copy.score?.high_risk_drivers || 0);
    const total = Math.max(1, docs.length);
    let score = 100 - (overdue.length / total) * 70 - (dueSoon.length / total) * 20 - Math.min(10, high * 2);
    score = Math.max(0, Math.min(100, Math.round(score * 10) / 10));
    const band = score >= 85 ? "healthy" : score >= 60 ? "watch" : "critical";
    const recommendation =
      band === "critical"
        ? `Prioritise clearing ${overdue.length} overdue document(s) before new enrolments.`
        : band === "watch"
          ? `Schedule renewals for ${dueSoon.length} due-soon item(s) this week.`
          : "Compliance posture is healthy — keep baseline reminders running.";
    copy.dashboard = {
      ...(copy.dashboard || {}),
      school_id: copy.school_id,
      total_drivers: (copy.drivers || []).length,
      total_vehicles: (copy.vehicles || []).length,
      overdue_count: overdue.length,
      due_soon_count: dueSoon.length,
      ok_count: ok.length,
      disclaimer: copy.disclaimer || "",
    };
    copy.score = {
      score,
      band,
      recommendation,
      overdue_count: overdue.length,
      due_soon_count: dueSoon.length,
      ok_count: ok.length,
      high_risk_drivers: high,
      total_documents: docs.length,
    };
    copy.overdue = overdue;
    copy.dueSoon = dueSoon;
    copy.digest = {
      ...(copy.digest || {}),
      action_items: [recommendation],
      overdue: overdue.map((doc) => ({
        entity_id: doc.entity_id,
        doc_type: doc.doc_type,
        expiry_date: doc.expiry_date,
        days_until_expiry: doc.days_until_expiry,
      })),
    };
    return copy;
  }

  function tokens(text) {
    return new Set((String(text).toLowerCase().match(/[a-z0-9]+/g) || []).filter((word) => word.length > 2));
  }

  function chunks(body, size = 650) {
    const text = String(body || "").trim();
    if (!text) return [];
    if (text.length <= size) return [text];
    const pieces = [];
    let start = 0;
    while (start < text.length) {
      const end = Math.min(text.length, start + size);
      pieces.push(text.slice(start, end));
      if (end === text.length) break;
      start = Math.max(end - 80, start + 1);
    }
    return pieces;
  }

  function retrieve(extracts, query) {
    const wanted = tokens(query);
    const ranked = [];
    for (const doc of extracts || []) {
      for (const excerpt of chunks(doc.excerpt)) {
        const overlap = [...wanted].filter((word) => tokens(excerpt).has(word));
        if (!overlap.length) continue;
        ranked.push({ ...doc, excerpt, score: overlap.length });
      }
    }
    ranked.sort((a, b) => b.score - a.score);
    return ranked.slice(0, 3);
  }

  function isOfficial(question) {
    const q = question.toLowerCase();
    return OFFICIAL_MARKERS.some((marker) => q.includes(marker));
  }

  function answerFromPack(pack, question) {
    if (!pack) {
      return {
        refused: true,
        sources: [],
        answer: "Open this school once while online so this phone can keep a copy.",
      };
    }
    const fresh = freshen(pack);
    const q = question.toLowerCase();
    const parts = [];
    const sources = [];
    if (q.includes("overdue")) {
      const names = fresh.overdue.slice(0, 15).map((doc) => `${doc.entity_id} (${doc.doc_type})`).join(", ") || "none";
      parts.push(`Overdue items in the copy saved on this phone: ${names}. Total overdue: ${fresh.overdue.length}.`);
      sources.push("school compliance records on this phone");
    }
    if (q.includes("due soon") || q.includes("due_soon")) {
      parts.push(
        `Documents due within ${pack.due_soon_days || 30} days in the copy saved on this phone: ${fresh.dueSoon.length}.`
      );
      sources.push("school compliance records on this phone");
    }
    const driverMatch = q.match(/\b(drv\d{3})\b/);
    if (driverMatch) {
      const driver = (fresh.drivers || []).find((row) => row.driver_id === driverMatch[1]);
      if (!driver) {
        parts.push("That driver is not in the copy saved on this phone.");
      } else {
        const score = Number(driver.risk_score);
        parts.push(
          `${driver.full_name} (${driver.driver_id}), licence ${driver.licence_expiry}, calendar priority ${driver.risk_band} (${score.toFixed(2)}).`
        );
      }
      sources.push("school compliance records on this phone");
    }
    if (isOfficial(q)) {
      const hits = retrieve(pack.extracts, question);
      if (!hits.length) {
        parts.push(
          "No approved official extract saved on this phone covers that. I will not state an official fee, legal duty, or required step without one."
        );
        return { refused: true, sources, answer: finish(parts, sources, pack) };
      }
      parts.push(
        "From the approved official extract saved on this phone:\n\n" +
          hits
            .map(
              (hit) =>
                `${hit.source_name} — ${hit.title}\nReviewed by ${hit.reviewed_by || "unknown"} · ${hit.source_url}\n"${hit.excerpt}"`
            )
            .join("\n\n")
      );
      for (const hit of hits) {
        if (hit.source_url && !sources.includes(hit.source_url)) sources.push(hit.source_url);
      }
      return { refused: false, sources, answer: finish(parts, sources, pack) };
    }
    if (!parts.length) {
      const dash = fresh.dashboard;
      parts.push(
        `School ${dash.school_id}: ${dash.overdue_count} overdue, ${dash.due_soon_count} due soon, ${dash.ok_count} OK. ` +
          "Ask about overdue items, a driver id such as drv004, or an official topic once an approved extract is saved on this phone."
      );
      sources.push("school compliance records on this phone");
    }
    return { refused: false, sources, answer: finish(parts, sources, pack) };
  }

  function finish(parts, sources, pack) {
    let answer = parts.filter(Boolean).join("\n\n");
    if (sources.length) answer += "\n\nSources: " + sources.slice(0, 8).join("; ") + ".";
    if (pack.disclaimer) answer += "\n\n" + pack.disclaimer;
    return answer;
  }

  async function answer(question) {
    const schoolId = window.ComplyFleet?.state?.schoolId;
    const pack = await loadPack(schoolId);
    return answerFromPack(pack, question);
  }

  window.addEventListener("online", () => {
    flush().catch(() => {});
  });

  window.ComplyOffline = {
    enqueue,
    flush,
    pending,
    deviceId,
    savePack,
    loadPack,
    freshen,
    answer,
    scoreOpenDays,
  };
})();
