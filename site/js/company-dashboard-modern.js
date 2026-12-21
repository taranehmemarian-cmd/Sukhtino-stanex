(() => {
  "use strict";

  const TOKEN_KEY = "sookhtyar_access_token";
  const $ = (selector) => document.querySelector(selector);
  const fa = (value) => String(value ?? 0).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
  const esc = (value) => String(value ?? "—").replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
  const token = () => sessionStorage.getItem(TOKEN_KEY);

  async function api(path) {
    const response = await fetch(path, {
      headers: token() ? { Authorization: `Bearer ${token()}` } : {}
    });
    if (response.status === 401) {
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem("sookhtyar_user");
      location.replace("../login.html");
      throw new Error("نشست کاربری پایان یافته است.");
    }
    if (!response.ok) {
      let message = "دریافت اطلاعات از سرور ناموفق بود.";
      try {
        const body = await response.json();
        if (typeof body.detail === "string") message = body.detail;
      } catch {}
      throw new Error(message);
    }
    return response.json();
  }

  const statusLabel = (status, workflow) => {
    if (status === "COMPLETED") return "تکمیل‌شده";
    if (status === "IN_PROGRESS") return "در حال تعمیر";
    if (workflow === "PUBLISHED") return "منتشرشده برای پذیرش";
    return "در انتظار تخصیص";
  };
  const statusClass = (status, active) => {
    if (status === "COMPLETED") return "done";
    if (status === "IN_PROGRESS" || active === 1 || active === true) return "progress";
    return "wait";
  };
  const priorityClass = (priority) => priority === "فوری" ? "urgent" : priority === "متوسط" ? "medium" : "normal";
  const dateLabel = (date) => {
    if (!date) return "—";
    const d = new Date(`${String(date).slice(0, 10)}T00:00:00`);
    return Number.isNaN(d.getTime()) ? esc(date) : new Intl.DateTimeFormat("fa-IR", { year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  };
  const emptyRow = (cols, message) => `<tr><td colspan="${cols}" class="empty-state">${esc(message)}</td></tr>`;

  function renderFaults(payload) {
    const faults = Array.isArray(payload) ? payload : (payload.faults || []);
    const rows = faults.slice(0, 6).map(f => `
      <tr>
        <td><b>#${fa(f.id)}</b></td>
        <td>${esc(f.station_name || f.station_id)}</td>
        <td>${esc(f.equipment_type || f.description || "—")}</td>
        <td><span class="priority ${priorityClass(f.priority)}">${esc(f.priority || "عادی")}</span></td>
        <td><span class="status ${statusClass(f.status, f.is_active)}">${statusLabel(f.status, f.workflow_status)}</span></td>
        <td>${esc(f.technician_name || "تخصیص نیافته")}</td>
      </tr>`).join("");
    $("#recentFaultRows").innerHTML = rows || emptyRow(6, "درخواستی برای نمایش وجود ندارد.");
  }

  function renderTechnicians(technicians) {
    const rows = (technicians || []).slice(0, 6).map(t => `
      <tr>
        <td><b>${esc(t.full_name)}</b></td>
        <td>${esc(t.specialty || "—")}</td>
        <td><span class="status ${statusClass(null, t.is_active)}">${t.is_active ? "فعال" : "غیرفعال"}</span></td>
      </tr>`).join("");
    $("#teamRows").innerHTML = rows || emptyRow(3, "تعمیرکاری ثبت نشده است.");
  }

  function renderPlans(payload) {
    const plans = (payload && payload.plans ? payload.plans : []).filter(p => p.is_active).slice(0, 5);
    const rows = plans.map(p => `
      <tr>
        <td>${dateLabel(p.next_service_date)}</td>
        <td>${esc(p.station_name || p.station_id)}</td>
        <td>${esc(p.equipment_type || p.description || "سرویس دوره‌ای")}</td>
        <td><span class="status ${p.service_status === "عقب‌افتاده" ? "off" : p.service_status === "سررسید امروز" ? "progress" : "wait"}">${esc(p.service_status || "برنامه‌ریزی‌شده")}</span></td>
      </tr>`).join("");
    $("#upcomingRows").innerHTML = rows || emptyRow(4, "برنامه سرویس فعالی ثبت نشده است.");
  }

  function renderTrend(payload) {
    const data = (payload && payload.data ? payload.data : []).slice(-7);
    if (!data.length) {
      $("#chartBars").innerHTML = '<div class="empty-state">هنوز داده‌ای برای نمودار ثبت نشده است.</div>';
      $("#chartLabels").innerHTML = "";
      return;
    }
    const max = Math.max(1, ...data.map(item => Number(item.count) || 0));
    $("#chartBars").innerHTML = data.map(item => {
      const value = Number(item.count) || 0;
      const height = Math.max(5, value / max * 100);
      return `<div class="bar" style="height:${height}%"><small>${fa(value)}</small></div>`;
    }).join("");
    $("#chartLabels").innerHTML = data.map(item => `<span>${esc(String(item.label || "").slice(-5))}</span>`).join("");
  }

  function renderSummary(summary, faults = []) {
    const f = summary.faults || {};
    const t = summary.technicians || {};
    const activeFaults = faults.filter(item => !["COMPLETED", "REJECTED", "CANCELLED"].includes(item.workflow_status));
    const active = activeFaults.length || 0;
    const inProgress = activeFaults.filter(item => item.status === "IN_PROGRESS").length;
    const urgent = activeFaults.filter(item => item.priority === "فوری").length;
    $("#statActiveFaults").textContent = fa(active);
    $("#statInProgress").textContent = fa(inProgress || Number(f.in_progress_faults) || 0);
    $("#statTechnicians").textContent = fa(Number(t.active_technicians) || 0);
    $("#statUrgent").textContent = fa(urgent);
  }

  async function loadDashboard() {
    const requests = [
      api("/reports/summary"),
      api("/faults"),
      api("/technicians"),
      api("/maintenance/plans?is_active=true"),
      api("/reports/fault-trend?period=weekly")
    ];
    const results = await Promise.allSettled(requests);
    const errors = [];
    if (results[0].status === "fulfilled") renderSummary(results[0].value, results[1].status === "fulfilled" ? (Array.isArray(results[1].value) ? results[1].value : (results[1].value.faults || [])) : []);
    else errors.push("آمار کلی");
    if (results[1].status === "fulfilled") renderFaults(results[1].value);
    else { $("#recentFaultRows").innerHTML = emptyRow(6, "دریافت درخواست‌ها ناموفق بود."); errors.push("درخواست‌ها"); }
    if (results[2].status === "fulfilled") renderTechnicians(results[2].value);
    else { $("#teamRows").innerHTML = emptyRow(3, "دریافت فهرست تعمیرکاران ناموفق بود."); errors.push("تعمیرکاران"); }
    if (results[3].status === "fulfilled") renderPlans(results[3].value);
    else { $("#upcomingRows").innerHTML = emptyRow(4, "دریافت برنامه سرویس ناموفق بود."); errors.push("برنامه سرویس"); }
    if (results[4].status === "fulfilled") renderTrend(results[4].value);
    else { $("#chartBars").innerHTML = '<div class="empty-state">نمودار در دسترس نیست.</div>'; errors.push("نمودار"); }
    if (errors.length) $("#dashboardError").textContent = `بخشی از اطلاعات بارگذاری نشد: ${errors.join("، ")}. صفحه را تازه‌سازی کنید.`;
  }

  const dateEl = $("#todayDate");
  if (dateEl) dateEl.textContent = new Intl.DateTimeFormat("fa-IR", {
    weekday: "long", year: "numeric", month: "long", day: "numeric"
  }).format(new Date());

  const menuButton = $("#mobileMenu");
  const sidebar = $("#sidebar");
  if (menuButton && sidebar) {
    menuButton.addEventListener("click", () => sidebar.classList.toggle("open"));
    document.addEventListener("click", event => {
      if (window.innerWidth < 760 && !event.target.closest("#sidebar") && !event.target.closest("#mobileMenu")) {
        sidebar.classList.remove("open");
      }
    });
  }

  loadDashboard().catch(error => {
    $("#dashboardError").textContent = error.message || "بارگذاری داشبورد ناموفق بود.";
  });
})();
