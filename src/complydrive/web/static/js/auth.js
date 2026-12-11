(() => {
  function toast(message, type = "ok") {
    const el = document.querySelector("#toast");
    if (!el) return;
    el.textContent = message;
    el.className = `toast show ${type}`;
    setTimeout(() => el.classList.remove("show"), 3200);
  }

  function setLoading(on) {
    const bar = document.querySelector("#loadingBar");
    if (!bar) return;
    bar.style.width = on ? "70%" : "100%";
    if (!on) setTimeout(() => (bar.style.width = "0"), 280);
  }

  async function api(path, options = {}) {
    setLoading(true);
    try {
      const headers = { Accept: "application/json", ...(options.headers || {}) };
      const res = await fetch(path, { credentials: "same-origin", ...options, headers });
      const type = res.headers.get("content-type") || "";
      const payload = type.includes("application/json") ? await res.json() : await res.text();
      if (!res.ok) {
        const detail = typeof payload === "object" ? payload.detail || JSON.stringify(payload) : payload;
        throw new Error(detail || `Request failed (${res.status})`);
      }
      return payload;
    } finally {
      setLoading(false);
    }
  }

  function bindLogin() {
    const form = document.querySelector("#loginForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const me = await api("/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: document.querySelector("#email").value.trim(),
            password: document.querySelector("#password").value,
          }),
        });
        toast("Welcome back");
        window.location.href = me.is_super_admin ? "/admin" : "/";
      } catch (err) {
        toast(err.message, "err");
      }
    });
  }

  function bindAcceptInvite() {
    const form = document.querySelector("#inviteForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/auth/accept-invite", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            token: document.querySelector("#token").value,
            full_name: document.querySelector("#fullName").value.trim(),
            password: document.querySelector("#password").value,
          }),
        });
        toast("Account activated");
        window.location.href = "/";
      } catch (err) {
        toast(err.message, "err");
      }
    });
  }

  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch (_) {
      /* ignore */
    }
    window.location.href = "/login";
  }

  window.ComplyAuth = { api, toast, setLoading, bindLogin, bindAcceptInvite, logout };
})();
