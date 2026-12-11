(() => {
  const { api, toast } = window.ComplyAuth;

  const state = {
    me: null,
    schoolId: null,
    modules: [],
    drivers: [],
    vehicles: [],
    importPreview: null,
  };

  const $ = (sel) => document.querySelector(sel);

  function can(module) {
    if (state.me?.is_super_admin) return true;
    return state.modules.includes(module);
  }

  function openDrawer(id) {
    const el = $(id);
    el.classList.add("open");
    el.setAttribute("aria-hidden", "false");
  }

  function closeDrawers() {
    document.querySelectorAll(".drawer.open").forEach((el) => {
      el.classList.remove("open");
      el.setAttribute("aria-hidden", "true");
    });
  }

  function statusClass(status) {
    if (status === "OVERDUE") return "badge-overdue";
    if (status === "DUE_SOON") return "badge-due";
    return "badge-ok";
  }

  function docBadge(docs, type) {
    const d = (docs || []).find((x) => x.doc_type === type);
    if (!d) return { cls: "badge-ok", label: "—" };
    return { cls: statusClass(d.status), label: d.status.replace("_", " ") };
  }

  function renderDrivers() {
    const q = ($("#driverSearch")?.value || "").toLowerCase();
    const items = state.drivers.filter(
      (d) => !q || d.full_name.toLowerCase().includes(q) || d.driver_id.toLowerCase().includes(q)
    );
    const el = $("#fleetDriverList");
    if (!el) return;
    if (!items.length) {
      el.innerHTML = `<li class="empty">No drivers yet. Add one or import Excel.</li>`;
      return;
    }
    el.innerHTML = items
      .map((d) => {
        const lic = docBadge(d.documents, "LICENCE");
        return `<li class="list-item">
          <div>
            <div class="item-title">${d.full_name}</div>
            <div class="item-sub">${d.driver_id} · ${d.phone} · Class ${d.licence_class} · exp ${d.licence_expiry}</div>
          </div>
          <div class="row-actions">
            <span class="badge ${lic.cls}">${lic.label}</span>
            ${d.risk_band ? `<span class="badge badge-${d.risk_band}">${d.risk_band}</span>` : ""}
            ${can("drivers") ? `<button class="btn btn-soft btn-sm" data-edit-driver="${d.driver_id}" type="button">Edit</button>` : ""}
          </div>
        </li>`;
      })
      .join("");
    el.querySelectorAll("[data-edit-driver]").forEach((btn) =>
      btn.addEventListener("click", () => editDriver(btn.dataset.editDriver))
    );
  }

  function renderVehicles() {
    const q = ($("#vehicleSearch")?.value || "").toLowerCase();
    const items = state.vehicles.filter(
      (v) =>
        !q ||
        v.plate_number.toLowerCase().includes(q) ||
        v.vehicle_id.toLowerCase().includes(q)
    );
    const el = $("#fleetVehicleList");
    if (!el) return;
    if (!items.length) {
      el.innerHTML = `<li class="empty">No vehicles yet. Add one or import Excel.</li>`;
      return;
    }
    el.innerHTML = items
      .map((v) => {
        const rw = docBadge(v.documents, "ROADWORTHY");
        const ins = docBadge(v.documents, "INSURANCE");
        return `<li class="list-item">
          <div>
            <div class="item-title">${v.plate_number}</div>
            <div class="item-sub">${v.vehicle_id} · ${v.vehicle_type} · RW ${v.roadworthy_expiry} · Ins ${v.insurance_expiry}</div>
          </div>
          <div class="row-actions">
            <span class="badge ${rw.cls}">RW</span>
            <span class="badge ${ins.cls}">INS</span>
            ${can("vehicles") ? `<button class="btn btn-soft btn-sm" data-edit-vehicle="${v.vehicle_id}" type="button">Edit</button>` : ""}
          </div>
        </li>`;
      })
      .join("");
    el.querySelectorAll("[data-edit-vehicle]").forEach((btn) =>
      btn.addEventListener("click", () => editVehicle(btn.dataset.editVehicle))
    );
  }

  function editDriver(id) {
    const d = state.drivers.find((x) => x.driver_id === id);
    if (!d) return;
    $("#drvId").value = d.driver_id;
    $("#drvId").disabled = true;
    $("#drvName").value = d.full_name;
    $("#drvPhone").value = d.phone;
    $("#drvClass").value = d.licence_class;
    $("#drvExpiry").value = d.licence_expiry;
    $("#driverDrawerTitle").textContent = "Edit driver";
    openDrawer("#driverDrawer");
  }

  function editVehicle(id) {
    const v = state.vehicles.find((x) => x.vehicle_id === id);
    if (!v) return;
    $("#vehId").value = v.vehicle_id;
    $("#vehId").disabled = true;
    $("#vehPlate").value = v.plate_number;
    $("#vehType").value = v.vehicle_type;
    $("#vehRw").value = v.roadworthy_expiry;
    $("#vehIns").value = v.insurance_expiry;
    $("#vehicleDrawerTitle").textContent = "Edit vehicle";
    openDrawer("#vehicleDrawer");
  }

  function newDriver() {
    $("#drvId").value = "";
    $("#drvId").disabled = false;
    $("#drvName").value = "";
    $("#drvPhone").value = "";
    $("#drvClass").value = "B";
    $("#drvExpiry").value = "";
    $("#driverDrawerTitle").textContent = "Add driver";
    openDrawer("#driverDrawer");
  }

  function newVehicle() {
    $("#vehId").value = "";
    $("#vehId").disabled = false;
    $("#vehPlate").value = "";
    $("#vehType").value = "Sedan";
    $("#vehRw").value = "";
    $("#vehIns").value = "";
    $("#vehicleDrawerTitle").textContent = "Add vehicle";
    openDrawer("#vehicleDrawer");
  }

  function schoolHeaders() {
    return state.schoolId ? { "X-School-Id": state.schoolId } : {};
  }

  async function saveDriver() {
    const body = {
      driver_id: $("#drvId").value.trim(),
      full_name: $("#drvName").value.trim(),
      phone: $("#drvPhone").value.trim(),
      licence_class: $("#drvClass").value.trim(),
      licence_expiry: $("#drvExpiry").value,
    };
    await api("/compliance/drivers", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...schoolHeaders() },
      body: JSON.stringify(body),
    });
    toast("Driver saved");
    closeDrawers();
    await loadFleet();
    window.ComplyApp?.refresh?.();
  }

  async function saveVehicle() {
    const body = {
      vehicle_id: $("#vehId").value.trim(),
      plate_number: $("#vehPlate").value.trim(),
      vehicle_type: $("#vehType").value.trim(),
      roadworthy_expiry: $("#vehRw").value,
      insurance_expiry: $("#vehIns").value,
    };
    await api("/compliance/vehicles", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...schoolHeaders() },
      body: JSON.stringify(body),
    });
    toast("Vehicle saved");
    closeDrawers();
    await loadFleet();
    window.ComplyApp?.refresh?.();
  }

  function renderFleet() {
    renderDrivers();
    renderVehicles();
  }

  async function loadFleet() {
    try {
      const [drivers, vehicles] = await Promise.all([
        api("/compliance/drivers", { headers: schoolHeaders() }),
        api("/compliance/vehicles", { headers: schoolHeaders() }),
      ]);
      state.drivers = drivers || [];
      state.vehicles = vehicles || [];
    } catch (err) {
      const pack = await window.ComplyOffline?.loadPack?.(state.schoolId);
      if (!pack) throw err;
      const view = window.ComplyOffline.freshen(pack);
      state.drivers = view.drivers || [];
      state.vehicles = view.vehicles || [];
    }
    renderFleet();
  }

  function renderImportPreview(preview) {
    const el = $("#importPreview");
    if (!preview) {
      el.innerHTML = "";
      return;
    }
    const rows = [
      ...preview.drivers.map((r) => ({ kind: "Driver", ...r })),
      ...preview.vehicles.map((r) => ({ kind: "Vehicle", ...r })),
    ];
    el.innerHTML = `
      <div class="import-summary">
        Drivers ${preview.valid_drivers}/${preview.valid_drivers + preview.invalid_drivers} ·
        Vehicles ${preview.valid_vehicles}/${preview.valid_vehicles + preview.invalid_vehicles}
      </div>
      <ul class="list">${rows
        .map(
          (r) => `<li class="list-item">
            <div>
              <div class="item-title">${r.kind} · row ${r.row}</div>
              <div class="item-sub">${r.ok ? JSON.stringify(r.data) : r.error}</div>
            </div>
            <span class="badge ${r.ok ? "badge-ok" : "badge-overdue"}">${r.ok ? "OK" : "ERROR"}</span>
          </li>`
        )
        .join("")}</ul>`;
    $("#btnCommitImport").disabled = !preview.can_commit;
  }

  async function previewImport(file) {
    const fd = new FormData();
    fd.append("file", file);
    const preview = await api("/compliance/import/excel?commit=false", {
      method: "POST",
      headers: schoolHeaders(),
      body: fd,
    });
    // api() sets Content-Type incorrectly for FormData if we pass headers with Accept only - need raw fetch for multipart
    state.importPreview = preview;
    renderImportPreview(preview);
  }

  async function uploadImport(file, commit) {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`/compliance/import/excel?commit=${commit}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", ...schoolHeaders() },
      body: fd,
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.detail || "Import failed");
    return payload;
  }

  async function loadTeam() {
    if (!can("team") || !state.schoolId) return;
    const [members, invites] = await Promise.all([
      api(`/schools/${state.schoolId}/members`, { headers: schoolHeaders() }),
      api(`/schools/${state.schoolId}/invites`, { headers: schoolHeaders() }),
    ]);
    const list = $("#teamList");
    const inv = $("#inviteList");
    if (list) {
      list.innerHTML = (members.items || [])
        .map(
          (m) => `<li class="list-item">
            <div>
              <div class="item-title">${m.full_name || m.email}</div>
              <div class="item-sub">${m.email} · ${m.role} · ${(m.modules || []).join(", ")}</div>
            </div>
            <span class="badge ${m.active ? "badge-ok" : "badge-overdue"}">${m.active ? "ACTIVE" : "OFF"}</span>
          </li>`
        )
        .join("") || `<li class="empty">No team members</li>`;
    }
    if (inv) {
      inv.innerHTML = (invites.items || [])
        .map(
          (i) => `<li class="list-item">
            <div>
              <div class="item-title">${i.email}</div>
              <div class="item-sub">${i.role} · expires ${i.expires_at?.slice(0, 10) || "—"}${i.accepted_at ? " · accepted" : ""}</div>
            </div>
          </li>`
        )
        .join("") || `<li class="empty">No invites yet</li>`;
    }
    const mods = members.all_modules || [];
    const box = $("#staffModules");
    if (box && !box.dataset.ready) {
      box.innerHTML = mods
        .map(
          (m) => `<label class="check"><input type="checkbox" value="${m}" /> ${m}</label>`
        )
        .join("");
      box.dataset.ready = "1";
    }
  }

  function applyNavPermissions() {
    document.querySelectorAll("[data-module]").forEach((el) => {
      const mod = el.dataset.module;
      el.hidden = !can(mod);
    });
    const adminLink = $("#linkAdmin");
    if (adminLink) adminLink.hidden = !state.me?.is_super_admin;
  }

  async function init() {
    state.me = await api("/auth/me");
    const schools = state.me.schools || [];
    const saved = localStorage.getItem("complydrive_school_id");
    const school =
      schools.find((s) => s.school_id === saved) ||
      schools[0] ||
      null;
    state.schoolId = school?.school_id || null;
    state.modules = school?.modules || [];
    if (state.me.is_super_admin && !state.modules.length) {
      state.modules = ["drivers", "vehicles", "renewals", "reminders", "team", "billing", "assistant", "audit"];
    }

    $("#userChip") && ($("#userChip").textContent = state.me.full_name || state.me.email);
    $("#schoolChip") && ($("#schoolChip").textContent = school?.school_name || state.schoolId || "—");

    const switchWrap = $("#schoolSwitchWrap");
    const switchEl = $("#schoolSwitch");
    if (switchWrap && switchEl && schools.length > 1) {
      switchWrap.hidden = false;
      switchEl.innerHTML = schools
        .map(
          (s) =>
            `<option value="${s.school_id}" ${s.school_id === state.schoolId ? "selected" : ""}>${s.school_name}</option>`
        )
        .join("");
      switchEl.onchange = async () => {
        state.schoolId = switchEl.value;
        localStorage.setItem("complydrive_school_id", state.schoolId);
        const selected = schools.find((s) => s.school_id === state.schoolId);
        state.modules = selected?.modules || state.modules;
        $("#schoolChip").textContent = selected?.school_name || state.schoolId;
        applyNavPermissions();
        await loadFleet();
        await loadTeam();
        window.ComplyApp?.refresh?.();
      };
    }

    const banner = $("#passwordBanner");
    if (banner) banner.hidden = !state.me.must_change_password;
    $("#btnOpenPassword")?.addEventListener("click", () => openDrawer("#passwordDrawer"));
    $("#btnSavePassword")?.addEventListener("click", async () => {
      try {
        await api("/auth/change-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            current_password: $("#curPass").value,
            new_password: $("#newPass").value,
          }),
        });
        toast("Password updated");
        if (banner) banner.hidden = true;
        closeDrawers();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    applyNavPermissions();
    await loadFleet();
    await loadTeam();

    $("#btnAddDriver")?.addEventListener("click", newDriver);
    $("#btnAddVehicle")?.addEventListener("click", newVehicle);
    $("#btnOpenImportDrivers")?.addEventListener("click", () => $("#btnOpenImport")?.click());
    $("#btnDownloadCsvZip")?.addEventListener("click", () => {
      window.location.href = "/compliance/import/templates.csv.zip";
    });
    $("#btnSaveDriver")?.addEventListener("click", () => saveDriver().catch((e) => toast(e.message, "err")));
    $("#btnSaveVehicle")?.addEventListener("click", () => saveVehicle().catch((e) => toast(e.message, "err")));
    $("#driverSearch")?.addEventListener("input", renderDrivers);
    $("#vehicleSearch")?.addEventListener("input", renderVehicles);
    document.querySelectorAll("[data-close-drawer]").forEach((el) => el.addEventListener("click", closeDrawers));

    $("#btnOpenImport")?.addEventListener("click", () => {
      state.importPreview = null;
      renderImportPreview(null);
      $("#importFile").value = "";
      $("#btnCommitImport").disabled = true;
      openDrawer("#importDrawer");
    });
    $("#btnDownloadTemplate")?.addEventListener("click", () => {
      window.location.href = "/compliance/import/template.xlsx";
    });
    $("#importFile")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const preview = await uploadImport(file, false);
        state.importPreview = preview;
        renderImportPreview(preview);
        toast("Preview ready");
      } catch (err) {
        toast(err.message, "err");
      }
    });
    $("#btnCommitImport")?.addEventListener("click", async () => {
      const file = $("#importFile").files?.[0];
      if (!file) return;
      try {
        const res = await uploadImport(file, true);
        toast(`Imported ${res.drivers_upserted} drivers, ${res.vehicles_upserted} vehicles`);
        closeDrawers();
        await loadFleet();
        window.ComplyApp?.refresh?.();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    $("#btnInviteStaff")?.addEventListener("click", async () => {
      const modules = [...document.querySelectorAll("#staffModules input:checked")].map((x) => x.value);
      try {
        const res = await api(`/schools/${state.schoolId}/invites`, {
          method: "POST",
          headers: { "Content-Type": "application/json", ...schoolHeaders() },
          body: JSON.stringify({
            email: $("#staffEmail").value.trim(),
            role: $("#staffRole").value,
            modules,
          }),
        });
        $("#staffInviteResult").hidden = false;
        $("#staffInviteResult").innerHTML = `Invite: <code>${location.origin}${res.invite_url}</code>`;
        toast("Invite created");
        await loadTeam();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    window.ComplyFleet = { state, loadFleet, renderFleet, schoolHeaders, can };
  }

  window.ComplyFleetBoot = init;
})();
