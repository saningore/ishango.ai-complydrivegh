(() => {
  const { api, toast, logout } = window.ComplyAuth;
  let editingId = null;

  function openDrawer(mode, school = null) {
    const drawer = document.querySelector("#schoolDrawer");
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    editingId = school ? school.id : null;
    document.querySelector("#drawerTitle").textContent = school ? "Edit school" : "New school";
    document.querySelector("#fieldSchoolId").hidden = !!school;
    document.querySelector("#schoolId").value = school ? school.id : "";
    document.querySelector("#schoolId").disabled = !!school;
    document.querySelector("#schoolName").value = school ? school.name : "";
    document.querySelector("#schoolPlan").value = school ? school.plan : "starter";
    document.querySelector("#schoolStatus").value = school?.subscription?.status || "trialing";
    document.querySelector("#schoolActive").value = school ? String(!!school.active) : "true";
    document.querySelector("#inviteAdminBlock").hidden = !school;
    document.querySelector("#inviteResult").hidden = true;
    document.querySelector("#inviteEmail").value = "";
  }

  function closeDrawer() {
    const drawer = document.querySelector("#schoolDrawer");
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    editingId = null;
  }

  function renderSchools(items) {
    const el = document.querySelector("#schoolList");
    if (!items.length) {
      el.innerHTML = `<li class="empty">No schools yet — create the first tenant.</li>`;
      return;
    }
    el.innerHTML = items
      .map((s) => {
        const sub = s.subscription || {};
        return `
        <li class="list-item school-row">
          <div>
            <div class="item-title">${s.name}</div>
            <div class="item-sub">${s.id} · ${s.plan} · ${sub.status || "n/a"} · ${s.member_count} members</div>
          </div>
          <div class="row-actions">
            <span class="badge ${s.active ? "badge-ok" : "badge-overdue"}">${s.active ? "ACTIVE" : "OFF"}</span>
            <button class="btn btn-soft btn-sm" data-edit="${s.id}" type="button">Manage</button>
          </div>
        </li>`;
      })
      .join("");
    el.querySelectorAll("[data-edit]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const school = items.find((x) => x.id === btn.dataset.edit);
        openDrawer("edit", school);
      })
    );
  }

  function renderDemoAccounts(payload) {
    const el = document.querySelector("#demoAccountList");
    if (!el) return;
    const items = payload.accounts || [];
    if (!items.length) {
      el.innerHTML = `<li class="empty">No demo accounts (seed disabled).</li>`;
      return;
    }
    el.innerHTML = items
      .map(
        (a) => `<li class="list-item">
          <div>
            <div class="item-title">${a.email}</div>
            <div class="item-sub">${a.school} · ${a.role}${a.modules ? ` · ${a.modules.join(", ")}` : ""}</div>
          </div>
          <span class="badge badge-ok">${payload.password}</span>
        </li>`
      )
      .join("");
  }

  async function refresh() {
    const data = await api("/admin/schools");
    document.querySelector("#adminSub").textContent = `${data.count} school${data.count === 1 ? "" : "s"} provisioned`;
    renderSchools(data.items || []);
    window.__schools = data.items || [];
    try {
      const demos = await api("/admin/demo-accounts");
      renderDemoAccounts(demos);
    } catch (_) {
      renderDemoAccounts({ accounts: [] });
    }
  }

  function bind() {
    document.querySelector("#btnLogout")?.addEventListener("click", logout);
    document.querySelector("#btnNewSchool")?.addEventListener("click", () => openDrawer("new"));
    document.querySelectorAll("[data-close-drawer]").forEach((el) => el.addEventListener("click", closeDrawer));

    document.querySelector("#btnSaveSchool")?.addEventListener("click", async () => {
      try {
        if (!editingId) {
          await api("/admin/schools", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              school_id: document.querySelector("#schoolId").value.trim(),
              name: document.querySelector("#schoolName").value.trim(),
              plan: document.querySelector("#schoolPlan").value,
            }),
          });
          toast("School created");
        } else {
          await api(`/admin/schools/${editingId}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              name: document.querySelector("#schoolName").value.trim(),
              plan: document.querySelector("#schoolPlan").value,
              subscription_status: document.querySelector("#schoolStatus").value,
              active: document.querySelector("#schoolActive").value === "true",
            }),
          });
          toast("School updated");
        }
        await refresh();
        if (!editingId) closeDrawer();
        else {
          const school = (window.__schools || []).find((x) => x.id === editingId);
          openDrawer("edit", school || { id: editingId, name: document.querySelector("#schoolName").value });
        }
      } catch (err) {
        toast(err.message, "err");
      }
    });

    document.querySelector("#btnInviteAdmin")?.addEventListener("click", async () => {
      if (!editingId) return;
      try {
        const res = await api(`/admin/schools/${editingId}/invite-admin`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: document.querySelector("#inviteEmail").value.trim() }),
        });
        const box = document.querySelector("#inviteResult");
        box.hidden = false;
        box.innerHTML = `Invite link (copy): <code>${location.origin}${res.invite_url}</code>`;
        toast("Invite ready");
      } catch (err) {
        toast(err.message, "err");
      }
    });
  }

  bind();
  refresh().catch((err) => toast(err.message, "err"));
})();
