/* MediCore HMS – client helpers: live notifications, live stats, formsets, slot picker. */
(function () {
  "use strict";

  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toneColor = { info: "#0ea5e9", success: "#22c55e", warning: "#f59e0b", danger: "#ef4444" };

  // ---------------------------------------------------------- sidebar toggle (mobile)
  document.querySelectorAll("[data-toggle-sidebar]").forEach((btn) =>
    btn.addEventListener("click", () => document.getElementById("sidebar")?.classList.toggle("open"))
  );
  document.addEventListener("click", (e) => {
    const sb = document.getElementById("sidebar");
    if (sb?.classList.contains("open") && !sb.contains(e.target) && !e.target.closest("[data-toggle-sidebar]")) sb.classList.remove("open");
  });

  // ---------------------------------------------------------- confirm buttons
  document.addEventListener("submit", (e) => {
    const msg = e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // ---------------------------------------------------------- auto-hide flash messages
  setTimeout(() => document.querySelectorAll(".flash-stack .alert-success, .flash-stack .alert-info").forEach((el) => {
    window.bootstrap && bootstrap.Alert.getOrCreateInstance(el).close();
  }), 6000);

  // ---------------------------------------------------------- live clock (dashboard hero)
  document.querySelectorAll("[data-clock]").forEach((el) => {
    const pad = (n) => String(n).padStart(2, "0");
    const tick = () => {
      const d = new Date();
      const h = d.getHours() % 12 || 12;
      el.innerHTML = `${pad(h)}:${pad(d.getMinutes())}<span class="clock-ampm">${d.getHours() < 12 ? "AM" : "PM"}</span>`;
    };
    tick();
    setInterval(tick, 1000);
  });

  if (!window.HMS) return; // not signed in

  // ---------------------------------------------------------- live notifications
  const list = document.getElementById("notifList");
  const badge = document.getElementById("notifCount");
  let lastId = 0;
  let firstLoad = true;

  function timeAgo(iso) {
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    return new Date(iso).toLocaleDateString();
  }

  function renderItem(n) {
    const href = HMS.notificationOpenUrl.replace(/0\/$/, n.id + "/");
    return `<a class="notif-item ${n.is_read ? "" : "unread"}" href="${href}">
      <span class="dot" style="background:${toneColor[n.level] || toneColor.info}"></span>
      <span class="flex-grow-1"><span class="d-block fw-semibold">${esc(n.title)}</span>
      <span class="d-block small text-muted">${esc(n.message)}</span>
      <span class="d-block small text-muted opacity-75">${timeAgo(n.created_at)}</span></span></a>`;
  }

  function setBadge(count) {
    if (!badge) return;
    const prev = parseInt(badge.textContent || "0", 10);
    badge.textContent = count > 99 ? "99+" : count;
    badge.classList.toggle("d-none", count === 0);
    if (count > prev) { badge.classList.remove("bump"); void badge.offsetWidth; badge.classList.add("bump"); }
  }

  function toast(n) {
    const stack = document.getElementById("toastStack");
    if (!stack || !window.bootstrap) return;
    const el = document.createElement("div");
    el.className = "toast border-0 shadow";
    el.innerHTML = `<div class="toast-header"><span class="dot me-2" style="width:9px;height:9px;border-radius:50%;background:${toneColor[n.level] || toneColor.info}"></span>
      <strong class="me-auto">${esc(n.title)}</strong><small>now</small><button type="button" class="btn-close" data-bs-dismiss="toast"></button></div>
      <div class="toast-body">${esc(n.message)}${n.link ? ` <a href="${HMS.notificationOpenUrl.replace(/0\/$/, n.id + "/")}">Open</a>` : ""}</div>`;
    stack.appendChild(el);
    new bootstrap.Toast(el, { delay: 8000 }).show();
    el.addEventListener("hidden.bs.toast", () => el.remove());
  }

  async function pollNotifications() {
    try {
      const res = await fetch(`${HMS.notificationsUrl}?after=${lastId}`, { headers: { Accept: "application/json" } });
      if (!res.ok) return;
      const data = await res.json();
      setBadge(data.unread);
      if (firstLoad) {
        list.innerHTML = data.items.length ? data.items.map(renderItem).join("") : '<div class="text-center text-muted small py-4">You\'re all caught up</div>';
      } else if (data.items.length) {
        if (!list.querySelector(".notif-item")) list.innerHTML = "";
        list.insertAdjacentHTML("afterbegin", data.items.map(renderItem).join(""));
        data.items.slice().reverse().forEach(toast);
        refreshStats();
      }
      if (data.items.length) lastId = Math.max(lastId, ...data.items.map((n) => n.id));
      firstLoad = false;
    } catch (_) { /* offline – try again next tick */ }
  }

  document.getElementById("notifReadAll")?.addEventListener("click", async () => {
    const body = new FormData();
    const res = await fetch(HMS.notificationsReadUrl, { method: "POST", body, headers: { "X-CSRFToken": csrf() } });
    if (res.ok) {
      setBadge(0);
      list.querySelectorAll(".unread").forEach((el) => el.classList.remove("unread"));
    }
  });

  // ---------------------------------------------------------- live dashboard stats
  // A container may list several endpoints (space-separated); each returns {stats: {key: value}}.
  // Cards rendered from a secondary endpoint carry data-stat-src so they can be flagged when
  // that endpoint fails (value dims + tooltip) until the next successful refresh.
  const statsUrls = (document.querySelector("[data-stats-url]")?.dataset.statsUrl || "").split(/\s+/).filter(Boolean);
  const srcOf = (url) => (url.includes("/reception/") ? "reception" : "");
  function markStale(src, stale) {
    if (!src) return;
    document.querySelectorAll(`[data-stat-src="${src}"]`).forEach((el) => {
      el.classList.toggle("is-stale", stale);
      if (stale) el.title = "Couldn't refresh – retrying automatically";
      else el.removeAttribute("title");
    });
  }
  async function refreshOne(url) {
    try {
      const res = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (!res.ok) { markStale(srcOf(url), true); return; }
      const { stats } = await res.json();
      Object.entries(stats || {}).forEach(([key, value]) => {
        const el = document.querySelector(`[data-stat="${key}"]`);
        if (el && el.textContent.trim() !== String(value)) {
          el.textContent = value;
          el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
        }
      });
      markStale(srcOf(url), false);
    } catch (_) { markStale(srcOf(url), true); }
  }
  function refreshStats() { return Promise.all(statsUrls.map(refreshOne)); }
  // Catch up immediately when the receptionist returns to the tab/window.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshStats(); });
  window.addEventListener("focus", refreshStats);

  // ---------------------------------------------------------- live panels (e.g. waiting queue)
  // Re-fetches the current page and swaps in fresh HTML for every [data-live-panel id=...].
  async function refreshPanels() {
    const panels = document.querySelectorAll("[data-live-panel][id]");
    if (!panels.length) return;
    try {
      const res = await fetch(window.location.href, { headers: { Accept: "text/html" } });
      if (!res.ok || res.redirected) return;
      const doc = new DOMParser().parseFromString(await res.text(), "text/html");
      panels.forEach((panel) => {
        if (panel.querySelector(".dropdown-menu.show")) return; // don't close a menu the user has open
        const fresh = doc.getElementById(panel.id);
        if (fresh && fresh.innerHTML !== panel.innerHTML) panel.innerHTML = fresh.innerHTML;
      });
    } catch (_) { /* ignore */ }
  }

  pollNotifications();
  setInterval(() => { if (!document.hidden) { pollNotifications(); refreshStats(); refreshPanels(); } }, HMS.pollMs);

  // ---------------------------------------------------------- dynamic formsets
  document.querySelectorAll("[data-formset-add]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const prefix = btn.dataset.formsetAdd;
      const total = document.getElementById(`id_${prefix}-TOTAL_FORMS`);
      const tpl = document.getElementById(`${prefix}-empty`);
      const body = document.getElementById(`${prefix}-rows`);
      const index = parseInt(total.value, 10);
      body.insertAdjacentHTML("beforeend", tpl.innerHTML.replace(/__prefix__/g, index));
      total.value = index + 1;
    });
  });
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-row-clear]");
    if (!btn) return;
    btn.closest("tr").querySelectorAll("input, select").forEach((el) => { el.value = ""; });
  });

  // ---------------------------------------------------------- appointment slot picker
  const slotBox = document.getElementById("slotPicker");
  if (slotBox) {
    const doctor = document.getElementById("id_doctor");
    const date = document.getElementById("id_date");
    const time = document.getElementById("id_time");
    const info = document.getElementById("doctorInfo");
    async function loadSlots() {
      if (!doctor.value || !date.value) { slotBox.innerHTML = '<span class="text-muted small">Choose a doctor and date to see free slots.</span>'; return; }
      slotBox.innerHTML = '<span class="text-muted small">Loading slots…</span>';
      const res = await fetch(`${slotBox.dataset.url}?doctor=${doctor.value}&date=${date.value}`);
      const data = await res.json();
      if (info) info.textContent = data.fee ? `${data.specialization} · Consultation fee ${slotBox.dataset.currency}${data.fee}` : "";
      slotBox.innerHTML = data.slots.length
        ? data.slots.map((s) => `<button type="button" class="slot-chip ${time.value === s ? "selected" : ""}" data-slot="${s}">${s}</button>`).join("")
        : '<span class="text-danger small">No free slots on this date.</span>';
    }
    slotBox.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-slot]");
      if (!chip) return;
      time.value = chip.dataset.slot;
      slotBox.querySelectorAll(".slot-chip").forEach((c) => c.classList.toggle("selected", c === chip));
    });
    doctor.addEventListener("change", loadSlots);
    date.addEventListener("change", loadSlots);
    loadSlots();
  }
})();
