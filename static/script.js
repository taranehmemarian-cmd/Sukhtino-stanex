// آدرس API؛ چون پنل از همان FastAPI سرو می‌شود، از آدرس نسبی استفاده می‌کنیم.
const API_URL = "";

// A18: reuse the same idempotency key when the same form payload is retried.
function getIdempotencyKey(scope, payload) {
  const storageKey = `sookhtyar:idempotency:${scope}`;
  const fingerprint = JSON.stringify(payload);
  let storage;
  try {
    storage = globalThis.sessionStorage;
    if (!storage) throw new Error("ذخیره‌سازی امن درخواست در دسترس نیست.");
    const saved = JSON.parse(storage.getItem(storageKey) || 'null');
    if (saved && saved.fingerprint === fingerprint && saved.key) return saved.key;
    const key = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    storage.setItem(storageKey, JSON.stringify({ fingerprint, key }));
    const verified = JSON.parse(storage.getItem(storageKey) || 'null');
    if (!verified || verified.key !== key || verified.fingerprint !== fingerprint) {
      throw new Error("ذخیره کلید جلوگیری از ثبت تکراری تأیید نشد.");
    }
    return key;
  } catch (error) {
    throw new Error("امکان ذخیره کلید امن درخواست وجود ندارد؛ برای جلوگیری از ثبت تکراری، ارسال انجام نشد. دسترسی مرورگر به sessionStorage را فعال و دوباره تلاش کنید.");
  }
}
function clearIdempotencyKey(scope) { try { sessionStorage.removeItem(`sookhtyar:idempotency:${scope}`); } catch (_) {} }

let requests = [];

// تبدیل وضعیت دیتابیس به متن فارسی
function translateStatus(status) {
  const statuses = {
    "NEW": "در انتظار",
    "IN_PROGRESS": "در حال تعمیر",
    "COMPLETED": "تکمیل شده"
  };

  return statuses[status] || "در انتظار";
}

// جلوگیری از تفسیر داده‌های دریافتی به عنوان HTML
function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[character]);
}


// ==========================================
// ثبت و ویرایش برنامه‌های سرویس دوره‌ای
// ==========================================

let maintenanceEditingPlanId = null;

// شناسه برنامه‌ای که سوابق آن در حال نمایش است
let currentMaintenancePlanId = null;

// باز کردن مودال سوابق سرویس
async function showMaintenanceRecords(planId) {
  currentMaintenancePlanId = planId;

  const modal = document.getElementById("maintenanceRecordsModal");
  const list = document.getElementById("maintenanceRecordsList");
  const message = document.getElementById("maintenanceRecordsMessage");

  modal.classList.add("show");

  list.innerHTML = `
    <tr>
      <td colspan="4" class="empty-state">
        در حال دریافت سوابق...
      </td>
    </tr>
  `;

  message.textContent = "";

  try {
    const response = await fetch(
      `${API_URL}/maintenance/plans/${planId}/records`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "دریافت سوابق ناموفق بود.");
    }

    document.getElementById("maintenanceRecordsTitle").textContent =
      `سوابق سرویس برنامه شماره ${formatNumber(planId)}`;

    renderMaintenanceRecords(data.records);

  } catch (error) {
    list.innerHTML = `
      <tr>
        <td colspan="4" class="empty-state">
          خطا در دریافت سوابق
        </td>
      </tr>
    `;

    message.textContent = error.message;
  }
}

// نمایش سوابق در جدول
function renderMaintenanceRecords(records) {
  const list = document.getElementById("maintenanceRecordsList");

  if (!records || records.length === 0) {
    list.innerHTML = `
      <tr>
        <td colspan="4" class="empty-state">
          هنوز سابقه‌ای برای این برنامه ثبت نشده است.
        </td>
      </tr>
    `;
    return;
  }

  list.innerHTML = records.map(record => `
    <tr>
      <td>${escapeMaintenanceHTML(record.service_date)}</td>
      <td>${escapeMaintenanceHTML(record.technician_name || "ثبت نشده")}</td>
      <td>${escapeMaintenanceHTML(record.result)}</td>
      <td>${escapeMaintenanceHTML(record.notes || "-")}</td>
    </tr>
  `).join("");
}

// بستن مودال سوابق
function closeMaintenanceRecordsModal() {
  document.getElementById("maintenanceRecordsModal")
    .classList.remove("show");

  currentMaintenancePlanId = null;
}

// باز کردن پنجره ثبت برنامه جدید
async function openMaintenancePlanModal() {
  maintenanceEditingPlanId = null;

  const form = document.getElementById("maintenancePlanForm");
  const modal = document.getElementById("maintenancePlanModal");
  const title = document.getElementById("maintenanceModalTitle");
  const saveButton = document.getElementById("maintenancePlanSaveButton");
  const message = document.getElementById("maintenancePlanFormMessage");

  form.reset();
  document.getElementById("maintenanceStationInput").disabled = false;

  title.textContent = "ثبت برنامه سرویس جدید";
  saveButton.textContent = "ذخیره برنامه";
  message.textContent = "";

  modal.style.display = "flex";

  await loadMaintenanceStations();
}

// دریافت جایگاه‌ها برای فهرست انتخابی فرم
async function loadMaintenanceStations() {
  const select = document.getElementById("maintenanceStationInput");

  select.innerHTML = `<option value="">در حال دریافت جایگاه‌ها...</option>`;

  try {
    const response = await fetch(`${API_URL}/stations`);

    if (!response.ok) {
      throw new Error("دریافت فهرست جایگاه‌ها ناموفق بود.");
    }

    const data = await response.json();

    const stations = Array.isArray(data)
      ? data
      : (data.stations || []);

    select.innerHTML = `<option value="">انتخاب جایگاه</option>`;

    stations.forEach(station => {
      const option = document.createElement("option");

      option.value = station.station_id;
      option.textContent =
        `${station.station_name || station.name || station.station_id} (${station.station_id})`;

      select.appendChild(option);
    });

  } catch (error) {
    select.innerHTML = `<option value="">خطا در دریافت جایگاه‌ها</option>`;
    console.error("Maintenance stations error:", error);
  }
}

// بستن پنجره برنامه سرویس
function closeMaintenancePlanModal() {
  document.getElementById("maintenancePlanModal").style.display = "none";
}

// نمایش فرم ویرایش برنامه
async function editMaintenancePlan(planId) {
  const plan = maintenancePlans.find(item => item.id === planId);

  if (!plan) {
    alert("برنامه سرویس موردنظر پیدا نشد.");
    return;
  }

  maintenanceEditingPlanId = planId;

  const form = document.getElementById("maintenancePlanForm");
  const modal = document.getElementById("maintenancePlanModal");
  const title = document.getElementById("maintenanceModalTitle");
  const saveButton = document.getElementById("maintenancePlanSaveButton");
  const message = document.getElementById("maintenancePlanFormMessage");
  const stationSelect = document.getElementById("maintenanceStationInput");

  form.reset();

  title.textContent = "ویرایش برنامه سرویس";
  saveButton.textContent = "ذخیره تغییرات";
  message.textContent = "";

  modal.style.display = "flex";

  await loadMaintenanceStations();

  stationSelect.value = plan.station_id;
  stationSelect.disabled = true;

  document.getElementById("maintenanceEquipmentInput").value =
    plan.equipment_type;

  document.getElementById("maintenanceIntervalInput").value =
    plan.interval_days;

  document.getElementById("maintenanceLastDateInput").value =
    plan.last_service_date || "";

  document.getElementById("maintenanceNextDateInput").value =
    plan.next_service_date;

  document.getElementById("maintenanceDescriptionInput").value =
    plan.description || "";
}

// فعال‌سازی دوباره انتخاب جایگاه هنگام ثبت برنامه جدید
document.getElementById("maintenancePlanModal")
  ?.addEventListener("click", event => {
    if (event.target.id === "maintenancePlanModal") {
      closeMaintenancePlanModal();
    }
  });

// ارسال فرم ثبت یا ویرایش برنامه
document.getElementById("maintenancePlanForm")
  ?.addEventListener("submit", async event => {
    event.preventDefault();

    const message = document.getElementById("maintenancePlanFormMessage");
    const saveButton = document.getElementById("maintenancePlanSaveButton");
    const stationSelect = document.getElementById("maintenanceStationInput");

    const body = {
      equipment_type: document.getElementById("maintenanceEquipmentInput").value.trim(),
      interval_days: Number(document.getElementById("maintenanceIntervalInput").value),
      last_service_date: document.getElementById("maintenanceLastDateInput").value || null,
      next_service_date: document.getElementById("maintenanceNextDateInput").value,
      description: document.getElementById("maintenanceDescriptionInput").value.trim() || null
    };

    if (!maintenanceEditingPlanId) {
      body.station_id = stationSelect.value;
    }

    if (!maintenanceEditingPlanId && !body.station_id) {
      message.textContent = "لطفاً یک جایگاه انتخاب کنید.";
      message.className = "message error";
      return;
    }

    saveButton.disabled = true;
    saveButton.textContent = "در حال ذخیره...";

    try {
      const url = maintenanceEditingPlanId
        ? `${API_URL}/maintenance/plans/${maintenanceEditingPlanId}`
        : `${API_URL}/maintenance/plans`;

      const response = await fetch(url, {
        method: maintenanceEditingPlanId ? "PUT" : "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
      });

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail || "ذخیره برنامه سرویس ناموفق بود."
        );
      }

      const planAssetId = Number(document.getElementById("maintenanceAssetInput").value);
      const planId = maintenanceEditingPlanId || result.plan_id || result.id;
      if (planAssetId) {
        const linked = await fetch(`${API_URL}/maintenance/plans/${planId}/asset`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_id: planAssetId })
        }).catch(() => null);
        if (!linked || !linked.ok) alert("برنامه ذخیره شد، اما اتصال به تجهیز انجام نشد.");
      }

      alert(
        maintenanceEditingPlanId
          ? "برنامه سرویس با موفقیت ویرایش شد."
          : "برنامه سرویس جدید با موفقیت ثبت شد."
      );

      closeMaintenancePlanModal();
      await loadMaintenancePlans();

    } catch (error) {
      message.textContent = error.message;
      message.className = "message error";

    } finally {
      saveButton.disabled = false;
      saveButton.textContent = maintenanceEditingPlanId
        ? "ذخیره تغییرات"
        : "ذخیره برنامه";
    }
  });

// دریافت جایگاه‌ها برای فرم ثبت خرابی
async function loadStations() {
  const stationSelect = document.getElementById("station");
  const message = document.getElementById("stationMessage");

  stationSelect.innerHTML =
    '<option value="">در حال دریافت اطلاعات...</option>';

  try {
    const response = await fetch(`${API_URL}/stations`);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();

    if (!Array.isArray(data.stations)) {
      throw new Error("Invalid stations response");
    }

    stationSelect.innerHTML =
      '<option value="">انتخاب جایگاه</option>';

    data.stations.forEach(station => {
      const option = document.createElement("option");
      option.value = station.station_id;
      option.textContent =
        `${station.station_name} - ${station.city_or_district || ""}`;
      stationSelect.appendChild(option);
    });

    message.textContent =
      `${formatNumber(data.total)} جایگاه با موفقیت دریافت شد.`;
    message.className = "message success";

  } catch (error) {
    console.error("Station loading error:", error);

    stationSelect.innerHTML =
      '<option value="">دریافت جایگاه‌ها ناموفق بود</option>';

    message.textContent =
      "ارتباط با سرور برقرار نشد. سرور را بررسی کنید.";
    message.className = "message error";
  }
}

// دریافت درخواست‌های خرابی از دیتابیس
async function loadFaults() {
  const requestList = document.getElementById("requestList");

  requestList.innerHTML = `
    <tr>
      <td colspan="7" class="empty-state">
        در حال دریافت درخواست‌ها...
      </td>
    </tr>
  `;

  try {
    const response = await fetch(`${API_URL}/faults`);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();

    if (!Array.isArray(data.faults)) {
      throw new Error("ساختار پاسخ درخواست‌ها معتبر نیست.");
    }

    requests = data.faults.map(fault => ({
      id: fault.id,
      station: fault.station_name || fault.station_id,
      stationId: fault.station_id,
      equipment: fault.equipment_type,
      priority: fault.priority || "عادی",
      priorityReason: fault.priority_reason || "دلیل اولویت ثبت نشده است.",
      description: fault.description,
      affectedArea: fault.affected_area || "",
      isSafetyRisk: Boolean(fault.is_safety_risk),
      createdAt: fault.created_at || "",
      status: translateStatus(fault.status),
      statusCode: fault.status,
      workflowStatus: fault.workflow_status || "PENDING_APPROVAL",
      workflowStatusLabel: ({
        PENDING_APPROVAL: "در انتظار تأیید مدیر جایگاه",
        REJECTED: "رد شده",
        PUBLISHED: "آزاد و آماده پذیرش یا تخصیص مجدد",
        IN_PROGRESS: "در حال انجام",
        WAITING_CONFIRMATION: "در انتظار بررسی نتیجه تعمیر توسط جایگاه",
        REASSIGNMENT_REQUESTED: "رد نتیجه تعمیر؛ در انتظار تخصیص مجدد",
        COMPLETED: "تکمیل و تأیید نهایی شده"
      })[fault.workflow_status] || "",
      technicianId: fault.technician_id ?? null,
      worker: fault.technician_name || "تعیین نشده"
    }));

    updateTechnicianFilter();
    render();

  } catch (error) {
    console.error("Fault loading error:", error);

    requestList.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          دریافت درخواست‌ها ناموفق بود. ارتباط با سرور را بررسی کنید.
        </td>
      </tr>
    `;
  }
}

// به‌روزرسانی فهرست تعمیرکاران موجود در فیلتر
function updateTechnicianFilter() {
  const select = document.getElementById("technicianFilterFault");

  if (!select) return;

  const previousValue = select.value;

  const technicians = new Map();

  requests.forEach(request => {
    if (request.technicianId && request.worker !== "تعیین نشده") {
      technicians.set(
        String(request.technicianId),
        request.worker
      );
    }
  });

  select.innerHTML = `
    <option value="all">همه تعمیرکاران</option>
    <option value="unassigned">بدون تعمیرکار</option>
    ${Array.from(technicians.entries()).map(([id, name]) => `
      <option value="${escapeHTML(id)}">${escapeHTML(name)}</option>
    `).join("")}
  `;

  if (
    previousValue === "all" ||
    previousValue === "unassigned" ||
    technicians.has(previousValue)
  ) {
    select.value = previousValue;
  } else {
    select.value = "all";
  }
}

// نمایش درخواست‌ها و آمار پیشخوان
function render() {
  const priorityFilter =
    document.getElementById("filter")?.value || "all";

  const statusFilter =
    document.getElementById("statusFilter")?.value || "all";

  const technicianFilter =
    document.getElementById("technicianFilterFault")?.value || "all";

  const search =
    document.getElementById("search")?.value
      .trim()
      .toLocaleLowerCase() || "";

  const dateFrom =
    document.getElementById("dateFrom")?.value || "";

  const dateTo =
    document.getElementById("dateTo")?.value || "";

  let data = requests.filter(r => {
    const searchable = [
      r.id,
      r.station,
      r.stationId,
      r.equipment,
      r.worker
    ].join(" ").toLocaleLowerCase();

    const matchesSearch = searchable.includes(search);

    const matchesPriority =
      priorityFilter === "all" ||
      r.priority === priorityFilter;

    const matchesStatus =
      statusFilter === "all" ||
      r.statusCode === statusFilter;

    const matchesTechnician =
      technicianFilter === "all" ||
      (
        technicianFilter === "unassigned" &&
        !r.technicianId
      ) ||
      (
        technicianFilter !== "unassigned" &&
        technicianFilter !== "all" &&
        String(r.technicianId) === technicianFilter
      );

    const createdDate = String(r.createdAt || "").slice(0, 10);

    const matchesDateFrom =
      !dateFrom || (createdDate && createdDate >= dateFrom);

    const matchesDateTo =
      !dateTo || (createdDate && createdDate <= dateTo);

    return (
      matchesSearch &&
      matchesPriority &&
      matchesStatus &&
      matchesTechnician &&
      matchesDateFrom &&
      matchesDateTo
    );
  });

  const order = {
    "فوری": 0,
    "متوسط": 1,
    "عادی": 2
  };

  data.sort((a, b) =>
    (order[a.priority] ?? 3) - (order[b.priority] ?? 3)
  );

  const requestList = document.getElementById("requestList");

  if (data.length === 0) {
    requestList.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          درخواستی با فیلترهای انتخاب‌شده پیدا نشد.
        </td>
      </tr>
    `;
  } else {
    requestList.innerHTML = data.map(r => `
      <tr>
        <td><strong>#${formatNumber(r.id)}</strong></td>

        <td>
          <strong>${escapeHTML(r.station)}</strong>
          ${r.isSafetyRisk ? `<div style="margin-top:4px;"><span class="priority high">ریسک ایمنی</span></div>` : ""}
        </td>

        <td>${escapeHTML(r.equipment)}</td>

        <td>
          <span class="priority ${r.priority === "فوری" ? "high" :
        r.priority === "متوسط" ? "medium" : "low"
      }">${escapeHTML(r.priority)}</span>

          <small class="priority-reason">
            ${escapeHTML(r.priorityReason)}
          </small>
        </td>

        <td>
          <span class="status ${r.status === "در انتظار" ? "pending" :
        r.status === "در حال تعمیر" ? "progress" : "done"
      }">${escapeHTML(r.status)}</span>
          ${r.workflowStatusLabel ? `<small class="priority-reason">${escapeHTML(r.workflowStatusLabel)}</small>` : ""}
        </td>

        <td>${escapeHTML(r.worker)}</td>

        <td>
          <div class="station-actions">
            <button
              class="action"
              type="button"
              onclick="showFaultDetails(${r.id})">
              جزئیات
            </button>

            <button
              class="action"
              type="button"
              onclick="showHistory(${r.id})">
              تاریخچه
            </button>
          </div>
        </td>
      </tr>
    `).join("");
  }

  document.getElementById("total").innerText = formatNumber(requests.length);

  document.getElementById("urgent").innerText = formatNumber(
    requests.filter(r =>
      r.priority === "فوری" &&
      r.statusCode !== "COMPLETED"
    ).length
  );

  document.getElementById("working").innerText = formatNumber(
    requests.filter(r =>
      r.statusCode === "IN_PROGRESS"
    ).length
  );

  document.getElementById("completed").innerText = formatNumber(
    requests.filter(r =>
      r.statusCode === "COMPLETED"
    ).length
  );
}

// پاک‌کردن تمام فیلترهای درخواست خرابی
function clearFaultFilters() {
  document.getElementById("search").value = "";
  document.getElementById("filter").value = "all";
  document.getElementById("statusFilter").value = "all";
  document.getElementById("technicianFilterFault").value = "all";
  document.getElementById("dateFrom").value = "";
  document.getElementById("dateTo").value = "";

  render();
}

// تغییر وضعیت درخواست و ذخیره آن در دیتابیس
async function changeStatus(id) {
  const request = requests.find(item => item.id === id);
  if (!request) return;

  const states = ["NEW", "IN_PROGRESS", "COMPLETED"];
  const currentIndex = states.indexOf(request.statusCode);

  if (currentIndex === -1) {
    alert("وضعیت فعلی درخواست معتبر نیست.");
    return;
  }

  if (request.statusCode === "COMPLETED") {
    alert("این درخواست قبلاً تکمیل شده است.");
    return;
  }

  const nextStatus = states[currentIndex + 1];
  const button = document.getElementById(`status-button-${id}`);

  if (button) {
    button.disabled = true;
    button.textContent = "در حال تغییر...";
  }

  try {
    const response = await fetch(
      `${API_URL}/faults/${id}/status`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus })
      }
    );

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    await loadFaults();

  } catch (error) {
    console.error("Status update error:", error);
    alert("تغییر وضعیت انجام نشد. ارتباط با سرور را بررسی کنید.");

    if (button) {
      button.disabled = false;
      button.textContent = "تغییر وضعیت";
    }
  }
}

function openModal() {
  document.getElementById("modal").classList.add("show");
}

function closeModal() {
  document.getElementById("modal").classList.remove("show");
}

// عملیات گردش کار چهار نقش
async function workflowPost(url, body = {}) {
  const response = await fetch(`${API_URL}${url}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
  return data;
}
async function cancelFault(id) { const reason = prompt("دلیل لغو درخواست را وارد کنید:"); if (!reason || reason.trim().length < 3) return; try { await workflowPost(`/faults/${id}/cancel`, { reason }); alert("درخواست لغو شد؛ سابقه آن حفظ شده است."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function changeFaultPriority(id) { const priority = prompt("اولویت جدید را دقیقاً وارد کنید: فوری، متوسط یا عادی"); if (!["فوری", "متوسط", "عادی"].includes(priority)) return; const reason = prompt("دلیل تغییر اولویت را وارد کنید:"); if (!reason || reason.trim().length < 3) return; try { const response = await fetch(`${API_URL}/faults/${id}/priority`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ priority, reason }) }); const data = await response.json().catch(() => ({})); if (!response.ok) throw new Error(data.detail || "تغییر اولویت ناموفق بود"); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function approveFault(id) { try { await workflowPost(`/faults/${id}/approve`, { reason: "تأیید مدیر جایگاه" }); alert("درخواست تأیید و برای تعمیرکاران واجد تخصص منتشر شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function rejectFault(id) { const reason = prompt("دلیل رد درخواست را وارد کنید:"); if (!reason || reason.trim().length < 3) return; try { await workflowPost(`/faults/${id}/reject`, { reason }); alert("درخواست رد شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function confirmFaultCompletion(id) { if (!confirm("آیا انجام نهایی تعمیر را تأیید می‌کنید؟")) return; try { await workflowPost(`/faults/${id}/confirm-completion`, { reason: "تأیید نهایی مدیر جایگاه" }); alert("تعمیر نهایی تأیید شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function rejectFaultCompletion(id) { const reason = prompt("دلیل رد نتیجه تعمیر و درخواست تخصیص مجدد را وارد کنید:"); if (!reason || reason.trim().length < 3) return; try { await workflowPost(`/faults/${id}/reject-completion`, { reason: reason.trim() }); alert("نتیجه تعمیر رد شد و درخواست برای تخصیص مجدد به مدیر خدمات ارسال شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function acceptMission(id) { try { await workflowPost(`/faults/${id}/accept`); alert("مأموریت با موفقیت پذیرفته شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function unableMission(id) { const reason = prompt("علت عدم امکان انجام مأموریت:"); if (!reason || reason.trim().length < 3) return; try { await workflowPost(`/faults/${id}/unable`, { reason }); alert("عدم امکان انجام مأموریت ثبت شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function submitForConfirmation(id) { try { await workflowPost(`/faults/${id}/submit-for-confirmation`, { reason: "اقدامات تعمیراتی ثبت شد؛ آماده بررسی جایگاه" }); alert("نتیجه برای تأیید مدیر جایگاه ارسال شد."); await loadFaults(); await showFaultDetails(id); } catch (e) { alert(e.message); } }
async function submitRepairAction(id) { const action = document.getElementById("repairActionText")?.value.trim(); const notes = document.getElementById("repairActionNotes")?.value.trim(); if (!action || action.length < 5) { alert("شرح اقدام باید حداقل ۵ نویسه باشد."); return; } const payload = { technician_id: currentAuthenticatedUser.technician_id, action_description: action, notes }; const scope = `repair-action-${id}`; try { const response = await fetch(`${API_URL}/faults/${id}/actions`, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": getIdempotencyKey(scope, payload) }, body: JSON.stringify(payload) }); const data = await response.json().catch(() => ({})); if (!response.ok) throw new Error(data.detail || "ثبت اقدام ناموفق بود"); clearIdempotencyKey(scope); alert("اقدام تعمیراتی ثبت شد."); await showFaultDetails(id); } catch (e) { alert(e.message); } }

// دریافت و نمایش تاریخچه تغییر وضعیت
async function showHistory(id) {
  const modal = document.getElementById("historyModal");
  const content = document.getElementById("historyContent");

  modal.classList.add("show");
  content.innerHTML = `<p class="empty-state">در حال دریافت تاریخچه...</p>`;

  try {
    const response = await fetch(`${API_URL}/faults/${id}/history`);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();

    const workflowHistory = data.workflow_history || [];
    if ((!data.history || data.history.length === 0) && workflowHistory.length === 0) {
      content.innerHTML = `<p class="empty-state">هنوز تغییری برای این درخواست ثبت نشده است.</p>`;
      return;
    }

    const statusNames = {
      NEW: "جدید",
      IN_PROGRESS: "در حال بررسی",
      COMPLETED: "تکمیل شده"
    };
    const workflowNames = {
      SUBMITTED_BY_OPERATOR: "ثبت خرابی توسط اپراتور", APPROVED: "تأیید مدیر جایگاه",
      REJECTED: "رد درخواست توسط مدیر جایگاه", ACCEPTED: "پذیرش مأموریت توسط تعمیرکار",
      TECHNICIAN_UNABLE: "اعلام عدم امکان انجام مأموریت", TECHNICIAN_DECLINED: "عدم پذیرش مأموریت",
      SUBMITTED_FOR_CONFIRMATION: "ارسال نتیجه برای تأیید جایگاه", MANAGER_CONFIRMED: "تأیید نهایی تعمیر",
      MANAGER_REJECTED_COMPLETION: "رد نتیجه تعمیر و درخواست تخصیص مجدد",
      MANAGER_REASSIGNED: "ارجاع یا تخصیص مجدد مأموریت", CANCELLED: "لغو درخواست", PRIORITY_CHANGED: "تغییر اولویت"
    };

    content.innerHTML = `
      <div class="history-list">
        ${(data.history || []).map(item => `
          <div class="history-item"><p><strong>${escapeHTML(statusNames[item.old_status] || "شروع")} ← ${escapeHTML(statusNames[item.new_status] || item.new_status)}</strong></p><small>${escapeHTML(formatFaultDate(item.changed_at))}</small></div>
        `).join("")}
        ${workflowHistory.map(item => `
          <div class="history-item"><p><strong>${escapeHTML(workflowNames[item.event_type] || item.event_type)}</strong></p><small>${escapeHTML(item.actor_name || "سامانه")} | ${escapeHTML(formatFaultDate(item.created_at))}</small>${item.reason ? `<p>${escapeHTML(item.reason)}</p>` : ""}</div>
        `).join("")}
      </div>
    `;

  } catch (error) {
    console.error("History loading error:", error);
    content.innerHTML = `<p class="empty-state">دریافت تاریخچه ناموفق بود.</p>`;
  }
}

function closeHistoryModal() {
  document.getElementById("historyModal").classList.remove("show");
}

// ---------------- جزئیات کامل درخواست خرابی ----------------

function formatFaultDate(value) {
  if (!value) return "ثبت نشده";

  let normalized = String(value).trim().replace(" ", "T");

  if (!/[zZ]|[+-]\d{2}:\d{2}$/.test(normalized)) {
    normalized += "Z";
  }

  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return String(value);

  return new Intl.DateTimeFormat("fa-IR", {
    timeZone: "Asia/Tehran",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }).format(date);
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString("fa-IR");
}

function createFaultDetailItem(label, value) {
  return `
        <div class="detail-item">
          <small>${escapeHTML(label)}</small>
          <strong>${escapeHTML(value ?? "ثبت نشده")}</strong>
        </div>
      `;
}

async function showFaultDetails(id) {
  const fault = requests.find(item => Number(item.id) === Number(id));

  if (!fault) {
    alert("اطلاعات این درخواست پیدا نشد. فهرست درخواست‌ها را به‌روزرسانی کنید.");
    return;
  }

  const modal = document.getElementById("faultDetailsModal");
  const content = document.getElementById("faultDetailsContent");
  const title = document.getElementById("faultDetailsTitle");

  if (!modal || !content) {
    alert("مودال جزئیات درخواست در index.html پیدا نشد. ابتدا کد مودال را به HTML اضافه کنید.");
    return;
  }

  if (title) title.textContent = `جزئیات درخواست شماره ${formatNumber(fault.id)}`;
  modal.classList.add("show");
  content.innerHTML = `<p class="empty-state">در حال دریافت اطلاعات درخواست...</p>`;

  async function fetchSection(url, key) {
    const response = await fetch(url);
    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : `دریافت ${key} ناموفق بود.`
      );
    }

    return data;
  }

  const [
    historyResult,
    assignmentsResult,
    actionsResult,
    techniciansResult
  ] = await Promise.allSettled([
    fetchSection(`${API_URL}/faults/${id}/history`, "تاریخچه"),
    ["service_manager", "station_manager", "technician"].includes(currentAuthenticatedUser?.role)
      ? fetchSection(`${API_URL}/faults/${id}/assignments`, "سوابق تخصیص")
      : Promise.resolve([]),
    ["service_manager", "station_manager", "technician"].includes(currentAuthenticatedUser?.role)
      ? fetchSection(`${API_URL}/faults/${id}/actions`, "اقدامات تعمیراتی")
      : Promise.resolve([]),
    currentAuthenticatedUser?.role === "service_manager"
      ? fetchSection(`${API_URL}/technicians`, "فهرست تعمیرکاران")
      : Promise.resolve({ status: "fulfilled", value: [] })
  ]);

  const historyData =
    historyResult.status === "fulfilled"
      ? (historyResult.value.history || [])
      : [];

  const assignmentsData =
    assignmentsResult.status === "fulfilled"
      ? (Array.isArray(assignmentsResult.value)
        ? assignmentsResult.value
        : (assignmentsResult.value.assignments || []))
      : [];

  const actionsData =
    actionsResult.status === "fulfilled"
      ? (Array.isArray(actionsResult.value)
        ? actionsResult.value
        : (actionsResult.value.actions || []))
      : [];

  const techniciansData =
    techniciansResult.status === "fulfilled" &&
      Array.isArray(techniciansResult.value)
      ? techniciansResult.value.filter(item => Number(item.is_active) === 1)
      : [];
  const normalizeSpecialty = value => String(value || "")
    .trim()
    .toLocaleLowerCase()
    .replace(/[ي]/g, "ی")
    .replace(/[ك]/g, "ک")
    .replace(/\u200c/g, " ")
    .replace(/\s+/g, " ");
  const equipmentKey = normalizeSpecialty(fault.equipment);
  const equipmentAliases = {
    "تجهیزات گاز": ["cng", "gas", "تجهیزات cng", "تعمیر تجهیزات cng", "cng maintenance", "cng repair"],
    "نازل سوخت": ["نازل", "nozzle", "nazel", "fuel nozzle"],
    "پمپ سوخت": ["پمپ", "pump", "fuel pump"],
    "تجهیزات برقی": ["برق", "electrical", "electric"]
  };
  const matchingAliases = Object.entries(equipmentAliases)
    .find(([name]) => equipmentKey === normalizeSpecialty(name))?.[1] || [];
  const eligibleTechniciansData = techniciansData.filter(technician => {
    const specialties = String(technician.specialty || "")
      .split(/[,،;؛|]/)
      .map(normalizeSpecialty)
      .filter(Boolean);
    const targets = [equipmentKey, ...matchingAliases.map(normalizeSpecialty)];
    return specialties.some(value => targets.some(target =>
      value === target || value.includes(target) || target.includes(value)
    ));
  });

  const activeAssignment = assignmentsData.find(item => !item.ended_at);
  const currentWorker =
    activeAssignment?.technician_name ||
    "تعمیرکاری تخصیص داده نشده است.";

  const safetyText = fault.isSafetyRisk ? "بله (ریسک ایمنی)" : "خیر";
  const createdText = formatFaultDate(fault.createdAt);

  const historyNames = {
    NEW: "در انتظار",
    IN_PROGRESS: "در حال تعمیر",
    COMPLETED: "تکمیل شده"
  };

  const workflowHistoryData =
    historyResult.status === "fulfilled"
      ? (historyResult.value.workflow_history || [])
      : [];
  const workflowEventNames = {
    SUBMITTED_BY_OPERATOR: "ثبت خرابی توسط اپراتور",
    APPROVED: "تأیید مدیر جایگاه",
    REJECTED: "رد درخواست توسط مدیر جایگاه",
    ACCEPTED: "پذیرش مأموریت توسط تعمیرکار",
    TECHNICIAN_UNABLE: "اعلام عدم امکان انجام مأموریت",
    TECHNICIAN_DECLINED: "عدم پذیرش مأموریت",
    SUBMITTED_FOR_CONFIRMATION: "ارسال نتیجه برای تأیید جایگاه",
    MANAGER_CONFIRMED: "تأیید نهایی تعمیر",
    MANAGER_REJECTED_COMPLETION: "رد نتیجه تعمیر و درخواست تخصیص مجدد",
    MANAGER_REASSIGNED: "ارجاع یا تخصیص مجدد مأموریت",
    CANCELLED: "لغو درخواست",
    PRIORITY_CHANGED: "تغییر اولویت"
  };
  const historyHTML = historyResult.status === "rejected"
    ? `<p class="empty-state">دریافت تاریخچه ناموفق بود: ${escapeHTML(historyResult.reason.message)}</p>`
    : (historyData.length || workflowHistoryData.length)
      ? `
            <div class="history-list">
              ${historyData.map(item => `
                <div class="history-item">
                  <p>
                    <strong>${escapeHTML(historyNames[item.old_status] || "شروع")} ← ${escapeHTML(historyNames[item.new_status] || item.new_status || "نامشخص")}</strong>
                  </p>
                  <small>${escapeHTML(formatFaultDate(item.changed_at))}</small>
                </div>
              `).join("")}
              ${workflowHistoryData.map(item => `
                <div class="history-item">
                  <p><strong>${escapeHTML(workflowEventNames[item.event_type] || item.event_type)}</strong></p>
                  <small>${escapeHTML(item.actor_name || "سامانه")} | ${escapeHTML(formatFaultDate(item.created_at))}</small>
                  ${item.reason ? `<p>علت / توضیحات: ${escapeHTML(item.reason)}</p>` : ""}
                </div>
              `).join("")}
            </div>
          `
      : `<p class="empty-state">هنوز تغییری برای این درخواست ثبت نشده است.</p>`;

  const assignmentsHTML = assignmentsResult.status === "rejected"
    ? `<p class="empty-state">دریافت سوابق تخصیص ناموفق بود: ${escapeHTML(assignmentsResult.reason.message)}</p>`
    : assignmentsData.length
      ? `
            <div class="fault-detail-records">
              ${assignmentsData.map(item => `
                <div class="fault-detail-record">
                  <div class="fault-detail-record-header">
                    <strong>${escapeHTML(item.technician_name || "تعمیرکار نامشخص")}</strong>
                    <span class="status ${item.ended_at ? "done" : "progress"}">
                      ${item.ended_at ? "پایان‌یافته" : "تخصیص فعال"}
                    </span>
                  </div>
                  <p>تخصص: ${escapeHTML(item.specialty || "ثبت نشده")}</p>
                  <p>شماره تماس: ${escapeHTML(item.technician_phone || "ثبت نشده")}</p>
                  <p>زمان تخصیص: ${escapeHTML(formatFaultDate(item.assigned_at))}</p>
                  <p>زمان پایان: ${escapeHTML(formatFaultDate(item.ended_at))}</p>
                  ${item.notes ? `<p>توضیحات: ${escapeHTML(item.notes)}</p>` : ""}
                </div>
              `).join("")}
            </div>
          `
      : `<p class="empty-state">هنوز تعمیرکاری به این درخواست تخصیص داده نشده است.</p>`;

  const actionsHTML = actionsResult.status === "rejected"
    ? `<p class="empty-state">دریافت اقدامات تعمیراتی ناموفق بود: ${escapeHTML(actionsResult.reason.message)}</p>`
    : actionsData.length
      ? `
            <div class="fault-detail-records">
              ${actionsData.map(item => `
                <div class="fault-detail-record">
                  <strong>${escapeHTML(item.action_description || "شرح اقدام ثبت نشده")}</strong>
                  <p>تعمیرکار: ${escapeHTML(item.technician_name || "ثبت نشده")}</p>
                  <p>زمان انجام: ${escapeHTML(formatFaultDate(item.performed_at))}</p>
                  ${item.notes ? `<p>توضیحات: ${escapeHTML(item.notes)}</p>` : ""}
                </div>
              `).join("")}
            </div>
          `
      : `<p class="empty-state">هنوز اقدام تعمیراتی برای این درخواست ثبت نشده است.</p>`;

  let assignmentFormHTML = "";
  if (currentAuthenticatedUser?.role === "service_manager") {
    if (!["PUBLISHED", "IN_PROGRESS", "REASSIGNMENT_REQUESTED"].includes(fault.workflowStatus)) {
      assignmentFormHTML = `<p class="empty-state">در این مرحله امکان تخصیص یا ارجاع مجدد وجود ندارد.</p>`;
    } else if (techniciansResult.status === "rejected") {
      assignmentFormHTML = `<p class="empty-state">دریافت فهرست تعمیرکاران ناموفق بود.</p>`;
    } else if (!eligibleTechniciansData.length) {
      assignmentFormHTML = `<p class="empty-state">تعمیرکار فعال با تخصص متناسب با این تجهیز پیدا نشد.</p>`;
    } else {
      const previousAssignment = assignmentsData.find(item => item.ended_at && Number(item.technician_id) !== Number(activeAssignment?.technician_id));
      const previousTechnicianButton = (!activeAssignment && fault.workflowStatus === "REASSIGNMENT_REQUESTED" && previousAssignment)
        ? `<button class="action" type="button" onclick="assignPreviousTechnicianToFault(${Number(fault.id)}, ${Number(previousAssignment.technician_id)})">بازگرداندن به تعمیرکار قبلی (${escapeHTML(previousAssignment.technician_name || "تعمیرکار قبلی")})</button>`
        : "";
      assignmentFormHTML = `
        <div class="fault-assignment-form">
          ${previousTechnicianButton}
          <div class="form-group"><label for="faultTechnicianSelect">انتخاب تعمیرکار جدید برای تخصیص یا ارجاع مجدد</label>
            <select id="faultTechnicianSelect"><option value="">انتخاب تعمیرکار</option>
              ${eligibleTechniciansData.map(technician => `<option value="${Number(technician.id)}" ${activeAssignment && Number(activeAssignment.technician_id) === Number(technician.id) ? "selected" : ""}>${escapeHTML(technician.full_name)}${technician.specialty ? ` - ${escapeHTML(technician.specialty)}` : ""}</option>`).join("")}
            </select></div>
          <div class="form-group"><label for="faultAssignmentNotes">توضیحات ارجاع (اختیاری)</label><textarea id="faultAssignmentNotes" rows="2"></textarea></div>
          <button id="faultAssignButton" class="btn btn-primary" type="button" onclick="assignTechnicianToFault(${Number(fault.id)})">${activeAssignment ? "ثبت ارجاع مجدد" : "تخصیص دستی / ارجاع مجدد"}</button>
          <div id="faultAssignmentMessage" class="message" role="status" aria-live="polite"></div>
        </div>`;
    }
  }

  let workflowActionsHTML = "";
  const role = currentAuthenticatedUser?.role;
  const canCancel = ["station_manager", "station_operator"].includes(role) && ["PENDING_APPROVAL", "REJECTED", "PUBLISHED"].includes(fault.workflowStatus);
  const priorityAction = role === "service_manager" && !["COMPLETED", "CANCELLED", "REJECTED"].includes(fault.workflowStatus) ? `<button class="action" onclick="changeFaultPriority(${fault.id})">تغییر اولویت با ذکر دلیل</button>` : "";
  if (role === "station_manager" && fault.workflowStatus === "PENDING_APPROVAL") {
    workflowActionsHTML = `<div class="fault-assignment-form"><p>این درخواست در انتظار بررسی شماست.</p><div class="form-actions" style="margin-top:0;"><button class="btn btn-primary" onclick="approveFault(${fault.id})">تأیید و انتشار مأموریت</button> <button class="action danger-action" onclick="rejectFault(${fault.id})">رد درخواست</button></div></div>`;
  } else if (role === "station_manager" && fault.workflowStatus === "WAITING_CONFIRMATION") {
    workflowActionsHTML = `<div class="fault-assignment-form"><p>نتیجه تعمیر را بررسی کنید. در صورت تأیید، درخواست تکمیل می‌شود؛ در صورت رد، دلیل ثبت و درخواست برای تخصیص مجدد به مدیر خدمات ارسال خواهد شد.</p><div class="form-actions" style="margin-top:0;"><button class="btn btn-primary" onclick="confirmFaultCompletion(${fault.id})">تأیید نهایی تعمیر</button> <button class="action danger-action" onclick="rejectFaultCompletion(${fault.id})">رد نتیجه و درخواست تخصیص مجدد</button></div></div>`;
  } else if (role === "technician" && fault.workflowStatus === "PUBLISHED") {
    workflowActionsHTML = `<div class="fault-assignment-form"><p>این مأموریت آزاد و متناسب با تخصص شماست.</p><div class="form-actions" style="margin-top:0;"><button class="btn btn-primary" onclick="acceptMission(${fault.id})">پذیرش مأموریت</button> <button class="action danger-action" onclick="unableMission(${fault.id})">عدم امکان انجام</button></div></div>`;
  } else if (role === "technician" && fault.workflowStatus === "IN_PROGRESS") {
    workflowActionsHTML = `<div class="fault-assignment-form"><div class="form-group"><label for="repairActionText">شرح اقدام انجام‌شده</label><textarea id="repairActionText" rows="3" minlength="5" placeholder="شرح دقیق اقدام تعمیراتی"></textarea></div><div class="form-group"><label for="repairActionNotes">نتیجه / توضیحات تکمیلی</label><textarea id="repairActionNotes" rows="2"></textarea></div><div class="form-actions" style="margin-top:0;"><button class="btn" onclick="submitRepairAction(${fault.id})">ثبت اقدام تعمیراتی</button> <button class="btn btn-primary" onclick="submitForConfirmation(${fault.id})">ارسال نتیجه برای تأیید جایگاه</button> <button class="action danger-action" onclick="unableMission(${fault.id})">اعلام عدم امکان ادامه</button></div></div>`;
  }
  if (canCancel) workflowActionsHTML += `<div class="fault-assignment-form"><button class="action danger-action" onclick="cancelFault(${fault.id})">لغو درخواست با ذکر دلیل</button></div>`;
  if (priorityAction) workflowActionsHTML += `<div class="fault-assignment-form">${priorityAction}</div>`;

  content.innerHTML = `
        <section class="fault-detail-section">
          <h4>اطلاعات اصلی درخواست</h4>
          <div class="detail-grid">
            ${createFaultDetailItem("شماره درخواست", `#${formatNumber(fault.id)}`)}
            ${createFaultDetailItem("نام جایگاه", fault.station)}
            ${createFaultDetailItem("شناسه جایگاه", fault.stationId)}
            ${createFaultDetailItem("نوع تجهیز", fault.equipment)}
            ${createFaultDetailItem("محل خرابی", fault.affectedArea || "مشخص نشده")}
            ${createFaultDetailItem("زمان ثبت", createdText)}
            ${createFaultDetailItem("وضعیت فعلی", fault.status)}
            ${createFaultDetailItem("مرحله گردش کار", fault.workflowStatusLabel || fault.status)}
            ${createFaultDetailItem("خطر ایمنی", safetyText)}
          </div>
          <div class="fault-detail-description">
            <small>شرح خرابی</small>
            <p>${escapeHTML(fault.description || "شرحی ثبت نشده است.")}</p>
          </div>
        </section>

        <section class="fault-detail-section">
          <h4>اولویت‌بندی درخواست</h4>
          <div class="detail-grid">
            ${createFaultDetailItem("اولویت", fault.priority)}
            ${createFaultDetailItem("دلیل اولویت", fault.priorityReason)}
          </div>
        </section>

        ${["service_manager", "station_manager", "technician"].includes(role) ? `<section class="fault-detail-section"><h4>تعمیرکار فعلی</h4><div class="detail-grid">${createFaultDetailItem("تعمیرکار تخصیص‌یافته", currentWorker)}${createFaultDetailItem("تعداد سوابق تخصیص", formatNumber(assignmentsData.length))}</div></section>` : ""}

        ${workflowActionsHTML ? `<section class="fault-detail-section"><h4>اقدامات مجاز این مرحله</h4>${workflowActionsHTML}</section>` : ""}
        ${assignmentFormHTML ? `<section class="fault-detail-section"><h4>مدیریت ارجاع مأموریت</h4>${assignmentFormHTML}</section>` : ""}

        <section class="fault-detail-section">
          <h4>تاریخچه تغییر وضعیت</h4>
          ${historyHTML}
        </section>

        ${["service_manager", "station_manager", "technician"].includes(role) ? `<section class="fault-detail-section"><h4>سوابق تخصیص تعمیرکار</h4>${assignmentsHTML}</section><section class="fault-detail-section"><h4>اقدامات تعمیراتی</h4>${actionsHTML}</section>` : ""}
      `;
}

// ثبت تخصیص تعمیرکار از داخل پنجره جزئیات درخواست
async function assignTechnicianToFault(faultId) {
  const technicianSelect = document.getElementById("faultTechnicianSelect");
  const notesInput = document.getElementById("faultAssignmentNotes");
  const button = document.getElementById("faultAssignButton");
  const message = document.getElementById("faultAssignmentMessage");

  if (!technicianSelect || !button || !message) {
    console.error("Assignment form is incomplete", {
      technicianSelectFound: Boolean(technicianSelect),
      buttonFound: Boolean(button),
      messageFound: Boolean(message)
    });
    alert("فرم تخصیص کامل بارگذاری نشده است. صفحه را تازه‌سازی کنید و دوباره تلاش کنید.");
    return;
  }

  const technicianId = Number(technicianSelect.value);

  if (!technicianId) {
    message.textContent = "لطفاً ابتدا یک تعمیرکار انتخاب کنید.";
    message.className = "message error";
    return;
  }

  const payload = {
    technician_id: technicianId,
    notes: notesInput?.value.trim() || null
  };

  button.disabled = true;
  button.textContent = "در حال ثبت تخصیص...";
  message.textContent = "";
  message.className = "message";

  try {
    const response = await fetch(`${API_URL}/faults/${faultId}/assign`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify(payload)
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "ثبت تخصیص تعمیرکار ناموفق بود."
      );
    }

    await showFaultDetails(faultId);
    alert("تعمیرکار با موفقیت به درخواست تخصیص داده شد.");

    await loadFaults();

  } catch (error) {
    console.error("Technician assignment error:", error);
    message.textContent = error.message || "ثبت تخصیص ناموفق بود.";
    message.className = "message error";
    button.disabled = false;
    button.textContent = "تخصیص تعمیرکار";
  }
}


async function assignPreviousTechnicianToFault(faultId, technicianId) {
  if (!confirm("آیا مأموریت به تعمیرکار قبلی بازگردانده شود؟")) return;
  try {
    await workflowPost(`/faults/${faultId}/assign`, {
      technician_id: Number(technicianId),
      notes: "بازگشت مأموریت به تعمیرکار قبلی طبق تصمیم مدیر خدمات"
    });
    alert("مأموریت به تعمیرکار قبلی بازگردانده شد.");
    await loadFaults();
    await showFaultDetails(faultId);
  } catch (error) {
    alert(error.message || "بازگرداندن مأموریت ناموفق بود.");
  }
}

function closeFaultDetailsModal() {
  document.getElementById("faultDetailsModal")?.classList.remove("show");
}

// ثبت درخواست جدید
document.getElementById("requestForm").addEventListener(
  "submit",
  async function (event) {
    event.preventDefault();

    const stationId = document.getElementById("station").value;
    const equipment = document.getElementById("equipment").value.trim();
    const affectedArea = document.getElementById("affectedArea").value.trim();
    const description = document.getElementById("description").value.trim();
    const safetyRisk = document.getElementById("isSafetyRisk").checked;

    if (!stationId) {
      alert("لطفاً یک جایگاه انتخاب کنید.");
      return;
    }

    if (!equipment) {
      alert("لطفاً نوع تجهیز را وارد کنید.");
      return;
    }

    if (description.length < 5) {
      alert("شرح خرابی باید حداقل ۵ کاراکتر باشد.");
      return;
    }

    const submitButton = document.getElementById("submitButton");
    submitButton.disabled = true;
    submitButton.textContent = "در حال ثبت...";

    try {
      const faultPayload = { station_id: stationId, equipment_type: equipment, description, affected_area: affectedArea, is_safety_risk: safetyRisk };
      const response = await fetch(`${API_URL}/faults`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": getIdempotencyKey("create-fault", faultPayload) },
        body: JSON.stringify(faultPayload)
      });

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : "خطا در ثبت درخواست"
        );
      }

      alert(
        "درخواست با موفقیت ثبت شد." +
        "\nشماره درخواست: " + result.fault_id +
        "\nاولویت انتخاب‌شده: " + result.priority
      );

      clearIdempotencyKey("create-fault");
      const assetId = Number(document.getElementById("assetSelect").value);
      if (assetId) {
        const linked = await fetch(`${API_URL}/faults/${result.fault_id}/asset`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_id: assetId })
        }).catch(() => null);
        if (!linked || !linked.ok) alert("خرابی ثبت شد، اما اتصال به تجهیز انجام نشد.");
      }
      this.reset();
      closeModal();
      await loadFaults();

    } catch (error) {
      console.error("Fault submission error:", error);
      alert("ثبت درخواست ناموفق بود: " + error.message);

    } finally {
      submitButton.disabled = false;
      submitButton.textContent = "ثبت درخواست";
    }
  }
);

// اتصال تمام فیلترهای درخواست خرابی به تابع render
[
  "search",
  "filter",
  "statusFilter",
  "technicianFilterFault",
  "dateFrom",
  "dateTo"
].forEach(id => {
  const element = document.getElementById(id);

  if (!element) return;

  element.addEventListener(
    id === "search" ? "input" : "change",
    render
  );
});


// ---------------- مدیریت اعلان‌ها ----------------

async function loadNotifications() {
  const list = document.getElementById("notificationList");
  const message = document.getElementById("notificationPageMessage");

  if (!list) return;

  list.innerHTML = `
    <div class="empty-state">
      در حال دریافت اعلان‌ها...
    </div>
  `;

  try {
    const response = await fetch(
      `${API_URL}/notifications?unread_only=false&limit=100`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "دریافت اعلان‌ها ناموفق بود."
      );
    }

    if (!Array.isArray(data.notifications)) {
      throw new Error("ساختار پاسخ اعلان‌ها معتبر نیست.");
    }

    const notifications = data.notifications;
    const total = Number(data.total || 0);
    const unread = Number(data.unread_count || 0);
    const read = Math.max(total - unread, 0);

    document.getElementById("notificationTotal").textContent =
      formatNumber(total);

    document.getElementById("notificationUnread").textContent =
      formatNumber(unread);

    document.getElementById("notificationRead").textContent =
      formatNumber(read);

    const badge = document.getElementById("notification-badge");

    if (badge) {
      badge.textContent = formatNumber(unread);
      badge.style.display = unread > 0 ? "inline-flex" : "none";
    }

    if (notifications.length === 0) {
      list.innerHTML = `
        <div class="empty-state">
          هیچ اعلانی برای نمایش وجود ندارد.
        </div>
      `;
    } else {
      renderNotifications(notifications);
    }

    if (message) {
      message.textContent = "";
      message.className = "message";
    }

  } catch (error) {
    console.error("Notification loading error:", error);

    list.innerHTML = `
      <div class="empty-state">
        ${escapeHTML(error.message || "دریافت اعلان‌ها ناموفق بود.")}
      </div>
    `;

    if (message) {
      message.textContent = "دریافت اعلان‌ها با خطا مواجه شد.";
      message.className = "message error";
    }
  }
}

function renderNotifications(notifications) {
  const list = document.getElementById("notificationList");

  const typeLabels = {
    urgent_fault: "خرابی فوری",
    technician_assigned: "تخصیص تکنسین",
    fault_status_changed: "تغییر وضعیت خرابی",
    maintenance_record_created: "سرویس دوره‌ای",
    maintenance_plan_created: "برنامه سرویس",
    maintenance_due: "سررسید سرویس",
    maintenance_overdue: "سرویس عقب‌افتاده",
    repair_action_added: "اقدام تعمیراتی",
    fault_approved: "تأیید خرابی",
    fault_rejected: "رد خرابی",
    mission_accepted: "پذیرش مأموریت",
    awaiting_station_confirmation: "در انتظار تأیید جایگاه",
    repair_result_rejected: "رد نتیجه تعمیر",
    fault_completed: "تکمیل تعمیر",
    technician_unable: "عدم امکان انجام مأموریت",
    subscription_created: "ثبت اشتراک",
    subscription_activated: "فعال‌سازی اشتراک",
    subscription_cancelled: "لغو اشتراک"
  };

  list.innerHTML = notifications.map(notification => {
    const isRead = Number(notification.is_read) === 1;

    return `
      <div class="notification-item ${isRead ? "read" : "unread"}">

        <div class="notification-content">

          <div class="notification-header">
            <strong>
              ${escapeHTML(notification.title)}
            </strong>

            <span class="notification-type">
              ${escapeHTML(
                typeLabels[notification.notification_type] || "اعلان"
              )}
            </span>
          </div>

          <p>
            ${escapeHTML(notification.message)}
          </p>

          <div class="notification-meta">
            <small>
              ${escapeHTML(formatFaultDate(notification.created_at))}
            </small>

            <small>
              ${isRead ? "خوانده‌شده" : "خوانده‌نشده"}
            </small>
          </div>

          ${!isRead ? `
            <button
              class="action"
              type="button"
              onclick="markNotificationAsRead(${Number(notification.id)})">
              علامت‌گذاری به‌عنوان خوانده‌شده
            </button>
          ` : ""}
        </div>

      </div>
    `;
  }).join("");
}

let managedStations = [];
let editingStationId = null;

async function markNotificationAsRead(id) {
  try {
    const response = await fetch(
      `${API_URL}/notifications/${encodeURIComponent(id)}/read`,
      {
        method: "PATCH"
      }
    );

    const result = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof result.detail === "string"
          ? result.detail
          : "تغییر وضعیت اعلان ناموفق بود."
      );
    }

    await loadNotifications();

    const message = document.getElementById("notificationPageMessage");

    if (message) {
      message.textContent = "اعلان با موفقیت خوانده‌شده شد.";
      message.className = "message success";
    }

  } catch (error) {
    console.error("Mark notification as read error:", error);

    const message = document.getElementById("notificationPageMessage");

    if (message) {
      message.textContent = error.message || "عملیات ناموفق بود.";
      message.className = "message error";
    }
  }
}

async function markAllNotificationsAsRead() {
  try {
    const response = await fetch(
      `${API_URL}/notifications/read-all`,
      {
        method: "PATCH"
      }
    );

    const result = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof result.detail === "string"
          ? result.detail
          : "خوانده‌شده کردن اعلان‌ها ناموفق بود."
      );
    }

    await loadNotifications();

    const message = document.getElementById("notificationPageMessage");

    if (message) {
      message.textContent = "همه اعلان‌ها با موفقیت خوانده‌شده شدند.";
      message.className = "message success";
    }

  } catch (error) {
    console.error("Mark all notifications as read error:", error);

    const message = document.getElementById("notificationPageMessage");

    if (message) {
      message.textContent = error.message || "عملیات ناموفق بود.";
      message.className = "message error";
    }
  }
}

// نمایش صفحه انتخاب‌شده
function showPage(page) {
  const notificationsPage = document.getElementById("notificationsPage");
  const dashboardPage = document.getElementById("dashboardPage");
  const stationsPage = document.getElementById("stationsPage");
  const reportsPage = document.getElementById("reportsPage");
  const maintenancePage = document.getElementById("maintenancePage");
  const techniciansPage = document.getElementById("techniciansPage");
  const usersPage = document.getElementById("usersPage");
  const companiesPage = document.getElementById("companiesPage");
  const subscriptionsPage = document.getElementById("subscriptionsPage");

  dashboardPage.classList.toggle(
    "page-hidden",
    !["dashboard", "faults"].includes(page)
  );

  stationsPage.classList.toggle("page-hidden", page !== "stations");
  reportsPage.classList.toggle("page-hidden", page !== "reports");
  maintenancePage.classList.toggle(
    "page-hidden",
    page !== "maintenance"
  );
  techniciansPage.classList.toggle("page-hidden", page !== "technicians");
  usersPage?.classList.toggle("page-hidden", page !== "users");
  companiesPage?.classList.toggle("page-hidden", page !== "companies");
  subscriptionsPage?.classList.toggle("page-hidden", page !== "subscriptions");
  notificationsPage.classList.toggle(
    "page-hidden",
    page !== "notifications"
  );

  document.querySelectorAll(".nav-item[data-page]").forEach(item => {
    item.classList.toggle("active", item.dataset.page === page);
  });

  if (page === "stations") {
    loadStationsForManagement();
  } else if (page === "reports") {
    loadAllReports();
  } else if (page === "technicians") {
    loadTechnicians();
  } else if (page === "users") {
    loadUsers();
  } else if (page === "companies") {
    loadServiceCompaniesPage();
  } else if (page === "subscriptions") {
    loadSubscriptionData();
  } else if (page === "maintenance") {
    loadMaintenancePlans();
  } else if (page === "notifications") {
    loadNotifications();
  } else if (page === "faults") {
    document.getElementById("sectionFaults")
      ?.scrollIntoView({ behavior: "smooth" });
  } else {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}


// ---------------- مدیریت جایگاه‌ها ----------------

function showStationMessage(message, type = "") {
  const el = document.getElementById("stationPageMessage");
  el.textContent = message;
  el.className = `message ${type}`;
}

async function loadStationsForManagement() {
  const list = document.getElementById("stationList");

  list.innerHTML = `
    <tr><td colspan="8" class="empty-state">
      در حال دریافت اطلاعات جایگاه‌ها...
    </td></tr>
  `;

  try {
    const response = await fetch(`${API_URL}/stations`);
    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "دریافت جایگاه‌ها ناموفق بود."
      );
    }

    if (!Array.isArray(data.stations)) {
      throw new Error("ساختار پاسخ سرور برای فهرست جایگاه‌ها معتبر نیست.");
    }

    managedStations = data.stations;

    document.getElementById("stationTotal").textContent =
      formatNumber(data.total ?? managedStations.length);

    renderManagedStations();
    showStationMessage("اطلاعات جایگاه‌ها با موفقیت دریافت شد.", "success");

  } catch (error) {
    console.error("Station management loading error:", error);

    list.innerHTML = `
      <tr><td colspan="8" class="empty-state">
        ${escapeHTML(error.message || "خطا در دریافت اطلاعات")}
      </td></tr>
    `;

    document.getElementById("stationTotal").textContent = "۰";
    document.getElementById("stationVisible").textContent = "۰";

    showStationMessage(
      "ارتباط با سرور برقرار نشد یا دریافت اطلاعات با خطا مواجه شد.",
      "error"
    );
  }
}

function renderManagedStations() {
  const search = document.getElementById("stationSearch")
    .value.trim().toLocaleLowerCase();

  const filtered = managedStations.filter(station => {
    const searchable = [
      station.station_id,
      station.station_name,
      station.city_or_district,
      station.county,
      station.fuel_types,
      station.phone
    ].join(" ").toLocaleLowerCase();

    return searchable.includes(search);
  });

  document.getElementById("stationVisible").textContent = formatNumber(filtered.length);

  const list = document.getElementById("stationList");

  if (!filtered.length) {
    list.innerHTML = `
      <tr><td colspan="8" class="empty-state">
        جایگاهی با این مشخصات پیدا نشد.
      </td></tr>
    `;
    return;
  }

  list.innerHTML = filtered.map(station => `
    <tr>
      <td><strong>${escapeHTML(station.station_id)}</strong></td>
      <td>${escapeHTML(station.station_name)}</td>
      <td>${escapeHTML(station.city_or_district || "—")}</td>
      <td>${escapeHTML(station.county || "—")}</td>
      <td>${escapeHTML(station.fuel_types || "—")}</td>
      <td>${escapeHTML(station.service_company_name || "بدون قرارداد فعال")}</td>
      <td>${escapeHTML(station.verification_status || "—")}</td>
      <td>
        <div class="station-actions">
          <button class="action" type="button" onclick="showStationDetails('${escapeHTML(station.station_id)}')">جزئیات</button>
          ${currentAuthenticatedUser?.role === "station_manager" ? `
            <button class="action" type="button" onclick="editStation('${escapeHTML(station.station_id)}')">ویرایش</button>
            <button class="action danger-action" type="button" onclick="deleteStation('${escapeHTML(station.station_id)}')">غیرفعال‌سازی</button>
          ` : ""}
        </div>
      </td>
    </tr>
  `).join("");
}

function openStationModal(station = null) {
  editingStationId = station ? station.station_id : null;

  document.getElementById("stationForm").reset();

  const message = document.getElementById("stationFormMessage");
  message.textContent = "";
  message.className = "message";

  document.getElementById("stationModalTitle").textContent =
    station ? "ویرایش اطلاعات جایگاه" : "ثبت جایگاه جدید";

  document.getElementById("stationIdInput").disabled = !!station;

  const fields = {
    stationIdInput: station?.station_id,
    stationNameInput: station?.station_name,
    stationCityInput: station?.city_or_district,
    stationCountyInput: station?.county,
    stationAddressInput: station?.address_or_location_code,
    stationFuelInput: station?.fuel_types,
    stationPhoneInput: station?.phone,
    stationVerificationInput: station?.verification_status,
    stationSourceInput: station?.source
  };

  Object.entries(fields).forEach(([id, value]) => {
    document.getElementById(id).value = value ?? "";
  });

  document.getElementById("stationModal").classList.add("show");
}

function closeStationModal() {
  document.getElementById("stationModal").classList.remove("show");
  editingStationId = null;
}

function editStation(stationId) {
  const station = managedStations.find(
    item => item.station_id === stationId
  );

  if (!station) {
    alert("اطلاعات جایگاه پیدا نشد. فهرست را به‌روزرسانی کنید.");
    return;
  }

  openStationModal(station);
}

async function showStationDetails(stationId) {
  const content = document.getElementById("stationDetailsContent");

  content.innerHTML = `<p class="empty-state">در حال دریافت جزئیات...</p>`;
  document.getElementById("stationDetailsModal").classList.add("show");

  try {
    const response = await fetch(
      `${API_URL}/stations/${encodeURIComponent(stationId)}`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "دریافت جزئیات ناموفق بود."
      );
    }

    const station = data.station || data;

    const details = [
      ["شناسه جایگاه", station.station_id],
      ["نام جایگاه", station.station_name],
      ["شهر / منطقه", station.city_or_district],
      ["شهرستان", station.county],
      ["نشانی / کد موقعیت", station.address_or_location_code],
      ["نوع سوخت", station.fuel_types],
      ["شرکت خدماتی فعال", station.service_company_name],
      ["شروع قرارداد خدماتی", station.service_contract_start_date],
      ["شماره تماس", station.phone],
      ["وضعیت بررسی", station.verification_status],
      ["منبع اطلاعات", station.source]
    ];

    content.innerHTML = `
      <div class="detail-grid">
        ${details.map(([label, value]) => `
          <div class="detail-item">
            <small>${escapeHTML(label)}</small>
            <strong>${escapeHTML(value || "ثبت نشده")}</strong>
          </div>
        `).join("")}
      </div>
    `;

  } catch (error) {
    console.error("Station details error:", error);
    content.innerHTML = `<p class="empty-state">${escapeHTML(error.message || "دریافت جزئیات جایگاه ناموفق بود.")}</p>`;
  }
}

function closeStationDetails() {
  document.getElementById("stationDetailsModal").classList.remove("show");
}

async function deleteStation(stationId) {
  const station = managedStations.find(
    item => item.station_id === stationId
  );

  const stationName = station?.station_name || stationId;

  if (!confirm(
    `آیا از حذف جایگاه «${stationName}» مطمئن هستید؟\nاگر برای این جایگاه درخواست خرابی ثبت شده باشد، سرور اجازه حذف نمی‌دهد.`
  )) return;

  try {
    const response = await fetch(
      `${API_URL}/stations/${encodeURIComponent(stationId)}`,
      { method: "DELETE" }
    );

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "حذف جایگاه ناموفق بود."
      );
    }

    alert("جایگاه با موفقیت حذف شد.");

    await loadStationsForManagement();
    await loadStations();

  } catch (error) {
    console.error("Station deletion error:", error);
    alert("حذف جایگاه انجام نشد: " + (error.message || "خطای نامشخص"));
  }
}

document.getElementById("stationForm").addEventListener(
  "submit",
  async function (event) {
    event.preventDefault();

    const payload = {
      station_id: document.getElementById("stationIdInput").value.trim(),
      station_name: document.getElementById("stationNameInput").value.trim(),
      city_or_district: document.getElementById("stationCityInput").value.trim() || null,
      county: document.getElementById("stationCountyInput").value.trim() || null,
      address_or_location_code: document.getElementById("stationAddressInput").value.trim() || null,
      fuel_types: document.getElementById("stationFuelInput").value.trim() || null,
      phone: document.getElementById("stationPhoneInput").value.trim() || null,
      verification_status: document.getElementById("stationVerificationInput").value.trim() || null,
      source: document.getElementById("stationSourceInput").value.trim() || null
    };

    if (payload.station_name.length < 2) {
      alert("نام جایگاه باید حداقل دو کاراکتر باشد.");
      return;
    }

    const saveButton = document.getElementById("stationSaveButton");
    const message = document.getElementById("stationFormMessage");

    saveButton.disabled = true;
    saveButton.textContent = "در حال ذخیره...";

    try {
      const isEdit = Boolean(editingStationId);

      const url = isEdit
        ? `${API_URL}/stations/${encodeURIComponent(editingStationId)}`
        : `${API_URL}/stations`;

      const body = { ...payload };

      if (isEdit) delete body.station_id;

      const response = await fetch(url, {
        method: isEdit ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });

      const result = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : "ذخیره اطلاعات جایگاه ناموفق بود."
        );
      }

      closeStationModal();

      alert(
        isEdit
          ? "اطلاعات جایگاه با موفقیت ویرایش شد."
          : "جایگاه جدید با موفقیت ثبت شد."
      );

      await loadStationsForManagement();
      await loadStations();

    } catch (error) {
      console.error("Station save error:", error);
      message.textContent = error.message || "ذخیره اطلاعات ناموفق بود.";
      message.className = "message error";

    } finally {
      saveButton.disabled = false;
      saveButton.textContent = "ذخیره اطلاعات";
    }
  }
);

document.getElementById("stationSearch").addEventListener(
  "input",
  renderManagedStations
);


// ---------------- گزارش عملکرد ----------------

function createReportBar(label, value, maxValue) {
  const number = Number(value || 0);
  const max = Math.max(Number(maxValue || 0), 1);

  const width = number === 0
    ? 0
    : Math.max((number / max) * 100, 2);

  return `
    <div class="report-bar-row">
      <span>${escapeHTML(label)}</span>
      <div class="report-bar">
        <div class="report-bar-fill" style="width:${width}%"></div>
      </div>
      <strong>${formatNumber(number)}</strong>
    </div>
  `;
}

function renderStatusChart(faults) {
  const values = [
    ["جدید", faults.new_faults],
    ["در حال تعمیر", faults.in_progress_faults],
    ["تکمیل‌شده", faults.completed_faults]
  ];

  const max = Math.max(
    ...values.map(item => Number(item[1] || 0)),
    1
  );

  document.getElementById("statusChart").innerHTML =
    values.map(item =>
      createReportBar(item[0], item[1], max)
    ).join("");
}

function renderPriorityChart(faults) {
  const values = [
    ["فوری", faults.urgent_faults],
    ["متوسط", faults.medium_faults],
    ["عادی", faults.normal_faults]
  ];

  const max = Math.max(
    ...values.map(item => Number(item[1] || 0)),
    1
  );

  document.getElementById("priorityChart").innerHTML =
    values.map(item =>
      createReportBar(item[0], item[1], max)
    ).join("");
}

async function loadFaultTrend() {
  const chart = document.getElementById("trendChart");
  const message = document.getElementById("trendMessage");
  const periodSelect = document.getElementById("faultTrendPeriod");

  if (!chart || !message || !periodSelect) return;

  const period = periodSelect.value;

  chart.innerHTML = "";
  message.textContent = "در حال دریافت اطلاعات نمودار...";
  message.className = "report-loading";

  try {
    const response = await fetch(
      `${API_URL}/reports/fault-trend?period=${encodeURIComponent(period)}`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "دریافت اطلاعات روند خرابی‌ها ناموفق بود."
      );
    }

    if (!Array.isArray(data.data)) {
      throw new Error("ساختار اطلاعات نمودار معتبر نیست.");
    }

    if (data.data.length === 0) {
      chart.innerHTML = `
        <div class="empty-state">
          هنوز اطلاعاتی برای نمایش روند خرابی‌ها وجود ندارد.
        </div>
      `;

      message.textContent = "اطلاعاتی برای این بازه زمانی ثبت نشده است.";
      message.className = "report-loading";
      return;
    }

    const maxValue = Math.max(
      ...data.data.map(item => Number(item.count || 0)),
      1
    );

    chart.innerHTML = data.data.map(item =>
      createReportBar(item.label, item.count, maxValue)
    ).join("");

    const periodNames = {
      daily: "روزانه",
      weekly: "هفتگی",
      monthly: "ماهانه"
    };

    const totalFaults = data.data.reduce(
      (sum, item) => sum + Number(item.count || 0),
      0
    );

    message.textContent =
      `نمایش ${formatNumber(data.total_periods)} بازه ${periodNames[period]}؛ ` +
      `مجموع ${formatNumber(totalFaults)} درخواست خرابی`;

    message.className = "message success";

  } catch (error) {
    console.error("Fault trend loading error:", error);

    chart.innerHTML = `
      <div class="empty-state">
        دریافت نمودار روند خرابی‌ها ناموفق بود.
      </div>
    `;

    message.textContent = error.message || "خطا در دریافت اطلاعات نمودار.";
    message.className = "message error";
  }
}

async function loadEquipmentReport() {
  const message = document.getElementById("equipmentReportMessage");
  const chart = document.getElementById("equipmentChart");
  const table = document.getElementById("equipmentReportList");

  if (!message || !chart || !table) return;

  message.textContent = "در حال دریافت اطلاعات تجهیزات...";
  message.className = "report-loading";

  chart.innerHTML = "";
  table.innerHTML = "";

  try {
    const response = await fetch(
      `${API_URL}/reports/equipment`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail || "دریافت گزارش تجهیزات ناموفق بود."
      );
    }

    if (!Array.isArray(data.data)) {
      throw new Error("ساختار اطلاعات گزارش معتبر نیست.");
    }

    if (data.data.length === 0) {
      message.textContent = "هنوز اطلاعاتی برای نمایش وجود ندارد.";

      table.innerHTML = `
                <tr>
                    <td colspan="5">اطلاعاتی ثبت نشده است.</td>
                </tr>
            `;
      return;
    }

    const maxValue = Math.max(
      ...data.data.map(item => Number(item.total_faults || 0)),
      1
    );

    chart.innerHTML = data.data.map(item =>
      createReportBar(
        item.equipment_type,
        item.total_faults,
        maxValue
      )
    ).join("");

    table.innerHTML = data.data.map(item => `
            <tr>
                <td>${escapeHTML(item.equipment_type)}</td>
                <td>${formatNumber(item.total_faults)}</td>
                <td>${formatNumber(item.urgent_faults)}</td>
                <td>${formatNumber(item.completed_faults)}</td>
                <td>${formatNumber(item.safety_risks)}</td>
            </tr>
        `).join("");

    message.textContent =
      `تعداد انواع تجهیزات دارای گزارش: ${formatNumber(data.total_equipment_types)}`;

    message.className = "message success";

  } catch (error) {
    console.error("Equipment report error:", error);

    message.textContent =
      error.message || "خطا در دریافت گزارش تجهیزات.";

    message.className = "message error";

    chart.innerHTML = "";

    table.innerHTML = `
            <tr>
                <td colspan="5">دریافت اطلاعات ناموفق بود.</td>
            </tr>
        `;
  }
}

function renderStationReport(stations) {
  const list = document.getElementById("stationReportList");

  if (!stations.length) {
    list.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          اطلاعاتی برای نمایش وجود ندارد.
        </td>
      </tr>
    `;
    return;
  }

  list.innerHTML = stations.map(station => `
    <tr>
      <td><strong>${escapeHTML(station.station_id)}</strong></td>
      <td>${escapeHTML(station.station_name)}</td>
      <td>${escapeHTML(station.county || "—")}</td>
      <td>${formatNumber(station.total_faults)}</td>
      <td>${formatNumber(station.urgent_faults)}</td>
      <td>${formatNumber(station.safety_risk_faults)}</td>
      <td>${formatNumber(station.completed_faults)}</td>
    </tr>
  `).join("");
}

function renderTechnicianReport(technicians) {
  const list = document.getElementById("technicianReportList");

  if (!technicians.length) {
    list.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          اطلاعاتی برای نمایش وجود ندارد.
        </td>
      </tr>
    `;
    return;
  }

  list.innerHTML = technicians.map(technician => `
    <tr>
      <td><strong>${escapeHTML(technician.full_name)}</strong></td>
      <td>${escapeHTML(technician.specialty || "—")}</td>
      <td>
        <span class="report-status ${technician.is_active ? "done" : "pending"
    }">
          ${technician.is_active ? "فعال" : "غیرفعال"}
        </span>
      </td>
      <td>${formatNumber(technician.total_assignments)}</td>
      <td>${formatNumber(technician.completed_faults)}</td>
      <td>${formatNumber(technician.active_assignments)}</td>
      <td>${formatNumber(technician.total_repair_actions)}</td>
    </tr>
  `).join("");
}

async function loadAllReports() {
  const message = document.getElementById("reportMessage");

  message.textContent = "در حال دریافت گزارش‌ها...";
  message.className = "message";

  try {
    const [
      summaryResponse,
      stationsResponse,
      techniciansResponse
    ] = await Promise.all([
      fetch(`${API_URL}/reports/summary`),
      fetch(`${API_URL}/reports/stations`),
      fetch(`${API_URL}/reports/technicians`)
    ]);

    if (
      !summaryResponse.ok ||
      !stationsResponse.ok ||
      !techniciansResponse.ok
    ) {
      throw new Error("دریافت یکی از گزارش‌ها از سرور ناموفق بود.");
    }

    const [
      summary,
      stationData,
      technicianData
    ] = await Promise.all([
      summaryResponse.json(),
      stationsResponse.json(),
      techniciansResponse.json()
    ]);

    document.getElementById("reportTotalFaults").textContent =
      formatNumber(summary.faults.total_faults);

    document.getElementById("reportUrgentFaults").textContent =
      formatNumber(summary.faults.urgent_faults);

    document.getElementById("reportTotalStations").textContent =
      formatNumber(summary.stations.total_stations);

    document.getElementById("reportActiveTechnicians").textContent =
      formatNumber(summary.technicians.active_technicians);

    renderStatusChart(summary.faults);
    renderPriorityChart(summary.faults);

    await loadFaultTrend();
    await loadEquipmentReport();

    renderStationReport(stationData.stations || []);
    renderTechnicianReport(technicianData.technicians || []);

    message.textContent =
      "تمام گزارش‌ها با موفقیت به‌روزرسانی شدند.";

    message.className = "message success";

  } catch (error) {
    console.error("Reports loading error:", error);

    message.textContent =
      "دریافت گزارش‌ها ناموفق بود: " + error.message;

    message.className = "message error";
  }
}


// ---------------- مدیریت تعمیرکاران ----------------
let managedTechnicians = [];
let editingTechnicianId = null;

function showTechnicianMessage(message, type = "") {
  const el = document.getElementById("technicianPageMessage");
  el.textContent = message;
  el.className = `message ${type}`;
}

async function loadTechnicians() {
  const list = document.getElementById("technicianList");
  list.innerHTML = '<tr><td colspan="6" class="empty-state">در حال دریافت اطلاعات تعمیرکاران...</td></tr>';
  try {
    const response = await fetch(`${API_URL}/technicians`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "دریافت تعمیرکاران ناموفق بود.");
    const rows = Array.isArray(data) ? data : data.technicians;
    if (!Array.isArray(rows)) throw new Error("ساختار پاسخ سرور برای فهرست تعمیرکاران معتبر نیست.");
    managedTechnicians = rows;
    document.getElementById("technicianTotal").textContent = formatNumber(rows.length);
    document.getElementById("technicianActive").textContent = formatNumber(rows.filter(t => Boolean(t.is_active)).length);
    document.getElementById("technicianInactive").textContent = formatNumber(rows.filter(t => !t.is_active).length);
    renderManagedTechnicians();
    await loadDashboardTechnicians();
    showTechnicianMessage("اطلاعات تعمیرکاران با موفقیت دریافت شد.", "success");
  } catch (error) {
    console.error("Technician loading error:", error);
    list.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHTML(error.message || "خطا در دریافت اطلاعات")}</td></tr>`;
    showTechnicianMessage("ارتباط با سرور برقرار نشد یا دریافت اطلاعات با خطا مواجه شد.", "error");
  }
}

function renderManagedTechnicians() {
  const search = document.getElementById("technicianSearch")
    .value.trim().toLocaleLowerCase();

  const filter = document.getElementById("technicianFilter").value;

  const filtered = managedTechnicians.filter(t => {
    const active = Boolean(t.is_active);

    const matchesStatus =
      filter === "all" ||
      (filter === "active" && active) ||
      (filter === "inactive" && !active);

    const searchable = [
      t.id,
      t.full_name,
      t.phone,
      t.specialty
    ].join(" ").toLocaleLowerCase();

    return matchesStatus && searchable.includes(search);
  });

  const list = document.getElementById("technicianList");

  if (!filtered.length) {
    list.innerHTML = `
      <tr>
        <td colspan="6" class="empty-state">
          تعمیرکاری با این مشخصات پیدا نشد.
        </td>
      </tr>
    `;
    return;
  }

  list.innerHTML = filtered.map(t => `
    <tr>
      <td><strong>#${formatNumber(t.id)}</strong></td>
      <td>${escapeHTML(t.full_name || "—")}</td>
      <td>${escapeHTML(t.phone || "—")}</td>
      <td>${escapeHTML(t.specialty || "—")}</td>

      <td>
        <span class="technician-status ${t.is_active ? "active" : "inactive"}">
          ${t.is_active ? "فعال" : "غیرفعال"}
        </span>
      </td>

      <td>
        <div class="technician-actions">

          <button
            class="action"
            type="button"
            onclick="showTechnicianDetails(${Number(t.id)})">
            جزئیات
          </button>

          <button
            class="action"
            type="button"
            onclick="editTechnician(${Number(t.id)})">
            ویرایش
          </button>

          ${t.is_active
      ? `
                <button
                  class="action danger-action"
                  type="button"
                  onclick="deactivateTechnician(${Number(t.id)})">
                  غیرفعال‌سازی
                </button>
              `
      : `
                <button
                  class="action"
                  type="button"
                  onclick="activateTechnician(${Number(t.id)})">
                  فعال‌سازی مجدد
                </button>
              `
    }

        </div>
      </td>
    </tr>
  `).join("");
}

function openTechnicianModal(technician = null) {
  editingTechnicianId = technician ? technician.id : null;
  document.getElementById("technicianForm").reset();
  const message = document.getElementById("technicianFormMessage");
  message.textContent = ""; message.className = "message";
  document.getElementById("technicianModalTitle").textContent = technician ? "ویرایش اطلاعات تعمیرکار" : "ثبت تعمیرکار جدید";
  document.getElementById("technicianNameInput").value = technician?.full_name || "";
  document.getElementById("technicianPhoneInput").value = technician?.phone || "";
  document.getElementById("technicianSpecialtyInput").value = technician?.specialty || "";
  document.getElementById("technicianModal").classList.add("show");
}
function closeTechnicianModal() {
  document.getElementById("technicianModal").classList.remove("show");
  editingTechnicianId = null;
}
function editTechnician(id) {
  const technician = managedTechnicians.find(t => Number(t.id) === Number(id));
  if (!technician) return alert("اطلاعات تعمیرکار پیدا نشد. فهرست را به‌روزرسانی کنید.");
  openTechnicianModal(technician);
}

async function showTechnicianDetails(id) {
  const content = document.getElementById("technicianDetailsContent");
  content.innerHTML = `<p class="empty-state">در حال دریافت جزئیات...</p>`;
  document.getElementById("technicianDetailsModal").classList.add("show");
  try {
    const response = await fetch(`${API_URL}/technicians/${encodeURIComponent(id)}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "دریافت جزئیات ناموفق بود.");
    const t = data.technician || data;
    const details = [["شناسه", t.id], ["نام و نام خانوادگی", t.full_name], ["شماره تماس", t.phone], ["تخصص", t.specialty], ["وضعیت", t.is_active ? "فعال" : "غیرفعال"]];
    content.innerHTML = `<div class="detail-grid">${details.map(([label, value]) => `<div class="detail-item"><small>${escapeHTML(label)}</small><strong>${escapeHTML(value ?? "ثبت نشده")}</strong></div>`).join("")}</div>`;
  } catch (error) {
    console.error("Technician details error:", error);
    content.innerHTML = `<p class="empty-state">${escapeHTML(error.message || "دریافت جزئیات تعمیرکار ناموفق بود.")}</p>`;
  }
}
function closeTechnicianDetails() {
  document.getElementById("technicianDetailsModal").classList.remove("show");
}

async function deactivateTechnician(id) {
  const technician = managedTechnicians.find(
    t => Number(t.id) === Number(id)
  );

  if (!technician) return;

  if (!confirm(
    `آیا از غیرفعال‌کردن «${technician.full_name}» مطمئن هستید؟ سوابق و تخصیص‌های قبلی حذف نمی‌شوند.`
  )) return;

  try {
    const response = await fetch(
      `${API_URL}/technicians/${encodeURIComponent(id)}/deactivate`,
      { method: "PATCH" }
    );

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "غیرفعال‌سازی تعمیرکار ناموفق بود."
      );
    }

    alert("تعمیرکار با موفقیت غیرفعال شد. سوابق قبلی حفظ شده‌اند.");
    await loadTechnicians();

  } catch (error) {
    console.error("Technician deactivation error:", error);
    alert("غیرفعال‌سازی انجام نشد: " + (error.message || "خطای نامشخص"));
  }
}

async function activateTechnician(id) {
  const technician = managedTechnicians.find(
    t => Number(t.id) === Number(id)
  );

  if (!technician) return;

  if (!confirm(
    `آیا می‌خواهید تعمیرکار «${technician.full_name}» دوباره فعال شود؟`
  )) return;

  try {
    const response = await fetch(
      `${API_URL}/technicians/${encodeURIComponent(id)}/activate`,
      { method: "PATCH" }
    );

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "فعال‌سازی مجدد تعمیرکار ناموفق بود."
      );
    }

    alert(
      "تعمیرکار با موفقیت فعال شد. اطلاعات و سوابق قبلی او حفظ شده‌اند."
    );

    await loadTechnicians();

  } catch (error) {
    console.error("Technician activation error:", error);

    alert(
      "فعال‌سازی مجدد انجام نشد: " +
      (error.message || "خطای نامشخص")
    );
  }
}

document.getElementById("technicianForm").addEventListener("submit", async function (event) {
  event.preventDefault();
  const payload = {
    full_name: document.getElementById("technicianNameInput").value.trim(),
    phone: document.getElementById("technicianPhoneInput").value.trim() || null,
    specialty: document.getElementById("technicianSpecialtyInput").value.trim() || null
  };
  if (payload.full_name.length < 2) return alert("نام تعمیرکار باید حداقل دو کاراکتر باشد.");
  const button = document.getElementById("technicianSaveButton");
  const message = document.getElementById("technicianFormMessage");
  button.disabled = true; button.textContent = "در حال ذخیره...";
  try {
    const isEdit = editingTechnicianId !== null;
    const url = isEdit ? `${API_URL}/technicians/${encodeURIComponent(editingTechnicianId)}` : `${API_URL}/technicians`;
    const response = await fetch(url, { method: isEdit ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "ذخیره اطلاعات تعمیرکار ناموفق بود.");
    closeTechnicianModal();
    alert(isEdit ? "اطلاعات تعمیرکار با موفقیت ویرایش شد." : "تعمیرکار جدید با موفقیت ثبت شد.");
    await loadTechnicians();
  } catch (error) {
    console.error("Technician save error:", error);
    message.textContent = error.message || "ذخیره اطلاعات ناموفق بود.";
    message.className = "message error";
  } finally {
    button.disabled = false; button.textContent = "ذخیره اطلاعات";
  }
});
document.getElementById("technicianSearch").addEventListener("input", renderManagedTechnicians);
document.getElementById("technicianFilter").addEventListener("change", renderManagedTechnicians);

// ---------------- وضعیت واقعی تعمیرکاران در پیشخوان ----------------

async function loadDashboardTechnicians() {
  const container = document.getElementById("dashboardTechnicians");
  const message = document.getElementById("dashboardTechniciansMessage");

  container.innerHTML = `
    <div class="empty-state">
      در حال دریافت اطلاعات تعمیرکاران...
    </div>
  `;

  message.textContent = "";
  message.className = "message";

  try {
    const response = await fetch(`${API_URL}/reports/technicians`);

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "دریافت وضعیت تعمیرکاران ناموفق بود."
      );
    }

    if (!Array.isArray(data.technicians)) {
      throw new Error("ساختار اطلاعات تعمیرکاران معتبر نیست.");
    }

    const technicians = data.technicians;

    if (technicians.length === 0) {
      container.innerHTML = `
        <div class="empty-state">
          هنوز تعمیرکاری در سامانه ثبت نشده است.
        </div>
      `;
      return;
    }

    container.innerHTML = technicians.map(technician => {

      const isActive = Boolean(technician.is_active);
      const activeAssignments =
        Number(technician.active_assignments || 0);

      let statusText;
      let statusClass;

      if (!isActive) {
        statusText = "غیرفعال";
        statusClass = "inactive";
      } else if (activeAssignments > 0) {
        statusText = "مشغول تعمیر";
        statusClass = "busy";
      } else {
        statusText = "آماده اعزام";
        statusClass = "online";
      }

      return `
        <div class="worker">
          <div class="worker-info">
            <div class="worker-avatar">🛠</div>

            <div>
              <strong>${escapeHTML(technician.full_name || "بدون نام")}</strong>
              <br>
              <span style="color:var(--muted);font-size:11.5px;">
                ${escapeHTML(technician.specialty || "تخصص ثبت نشده")}
              </span>
            </div>
          </div>

          <div style="text-align:left">
            <span class="${statusClass}">
              ● ${statusText}
            </span>

            ${isActive && activeAssignments > 0
          ? `<div style="font-size:11px;color:var(--muted);margin-top:4px">
                     ${formatNumber(activeAssignments)} تخصیص فعال
                   </div>`
          : ""
        }
          </div>
        </div>
      `;

    }).join("");

    message.textContent =
      `${formatNumber(technicians.length)} تعمیرکار از پایگاه داده دریافت شد.`;

    message.className = "message success";

  } catch (error) {
    console.error("Dashboard technicians error:", error);

    container.innerHTML = `
      <div class="empty-state">
        دریافت وضعیت تعمیرکاران ناموفق بود.
      </div>
    `;

    message.textContent = error.message || "خطا در ارتباط با سرور.";
    message.className = "message error";
  }
}


// ==========================================
// مدیریت سرویس‌های دوره‌ای
// ==========================================

let maintenancePlans = [];

function escapeMaintenanceHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[char]);
}

async function loadMaintenancePlans() {
  const tableBody = document.getElementById("maintenancePlanList");
  const message = document.getElementById("maintenancePageMessage");

  if (!tableBody) return;

  tableBody.innerHTML = `
    <tr>
      <td colspan="8" class="empty-state">در حال دریافت اطلاعات...</td>
    </tr>
  `;

  try {
    const response = await fetch(`${API_URL}/maintenance/plans`);

    if (!response.ok) {
      throw new Error("دریافت برنامه‌های سرویس ناموفق بود.");
    }

    const data = await response.json();

    maintenancePlans = data.plans || [];

    renderMaintenancePlans();

    if (message) {
      message.textContent = "";
      message.className = "message";
    }

  } catch (error) {
    tableBody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          خطا در دریافت برنامه‌های سرویس
        </td>
      </tr>
    `;

    if (message) {
      message.textContent = error.message;
      message.className = "message error";
    }

    console.error("Maintenance error:", error);
  }
}

function renderMaintenancePlans() {
  const tableBody = document.getElementById("maintenancePlanList");
  if (!tableBody) return;

  const searchValue = (
    document.getElementById("maintenanceSearch")?.value || ""
  ).trim().toLowerCase();

  const statusFilter =
    document.getElementById("maintenanceStatusFilter")?.value || "all";

  let overdue = 0;
  let dueToday = 0;
  let upcoming = 0;

  maintenancePlans.forEach(plan => {
    if (plan.service_status === "عقب‌افتاده") overdue++;
    if (plan.service_status === "سررسید امروز") dueToday++;
    if (plan.service_status === "نزدیک به موعد") upcoming++;
  });

  document.getElementById("maintenanceTotal").textContent =
    formatNumber(maintenancePlans.length);

  document.getElementById("maintenanceOverdue").textContent = formatNumber(overdue);
  document.getElementById("maintenanceDueToday").textContent = formatNumber(dueToday);
  document.getElementById("maintenanceUpcoming").textContent = formatNumber(upcoming);

  const filteredPlans = maintenancePlans.filter(plan => {
    const searchText = [
      plan.station_name,
      plan.station_id,
      plan.equipment_type
    ].join(" ").toLowerCase();

    const matchesSearch = searchText.includes(searchValue);

    const status = plan.is_active
      ? plan.service_status
      : "غیرفعال";

    const matchesStatus =
      statusFilter === "all" || status === statusFilter;

    return matchesSearch && matchesStatus;
  });

  if (filteredPlans.length === 0) {
    tableBody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          برنامه سرویسی برای نمایش وجود ندارد.
        </td>
      </tr>
    `;
    return;
  }

  tableBody.innerHTML = filteredPlans.map(plan => {
    const status = plan.is_active
      ? plan.service_status
      : "غیرفعال";

    let statusClass = "normal";

    if (status === "عقب‌افتاده") statusClass = "urgent";
    else if (status === "سررسید امروز") statusClass = "warning";
    else if (status === "نزدیک به موعد") statusClass = "warning";
    else if (status === "غیرفعال") statusClass = "inactive";

    return `
      <tr>
        <td><strong>#${formatNumber(plan.id)}</strong></td>
        <td>${escapeMaintenanceHTML(plan.station_name)}</td>
        <td>${escapeMaintenanceHTML(plan.equipment_type)}</td>
        <td>${formatNumber(plan.interval_days)} روز</td>
        <td>${escapeMaintenanceHTML(plan.last_service_date || "ثبت نشده")}</td>
        <td>${escapeMaintenanceHTML(plan.next_service_date)}</td>
        <td>
          <span class="status ${statusClass}">
            ${escapeMaintenanceHTML(status)}
          </span>
        </td>
        <td>
          <div class="station-actions">
            <button class="action" type="button"
              onclick="showMaintenanceRecords(${plan.id})">
              سوابق
            </button>
            <button class="action" type="button"
              onclick="editMaintenancePlan(${plan.id})">
              ویرایش
            </button>
            <button
              class="action"
              type="button"
              onclick="showMaintenanceDetails(${plan.id})">
              جزئیات
            </button>
            ${plan.is_active ? `
              <button class="action danger-action" type="button"
                onclick="deactivateMaintenancePlan(${plan.id})">
                غیرفعال‌سازی
              </button>
            ` : ""}
          </div>
        </td>
      </tr>
    `;
  }).join("");
}

document.getElementById("maintenanceSearch")
  ?.addEventListener("input", renderMaintenancePlans);

document.getElementById("maintenanceStatusFilter")
  ?.addEventListener("change", renderMaintenancePlans);

async function deactivateMaintenancePlan(planId) {
  const plan = maintenancePlans.find(item => item.id === planId);

  if (!plan) {
    alert("برنامه سرویس موردنظر پیدا نشد.");
    return;
  }

  const confirmed = confirm(
    `آیا از غیرفعال‌سازی برنامه سرویس «${plan.equipment_type}» در جایگاه «${plan.station_name}» مطمئن هستید؟`
  );

  if (!confirmed) return;

  try {
    const response = await fetch(
      `${API_URL}/maintenance/plans/${planId}/deactivate`,
      {
        method: "PATCH"
      }
    );

    const result = await response.json();

    if (!response.ok) {
      throw new Error(
        result.detail || "غیرفعال‌سازی برنامه ناموفق بود."
      );
    }

    alert("برنامه سرویس با موفقیت غیرفعال شد.");

    await loadMaintenancePlans();

  } catch (error) {
    alert(error.message);
    console.error("Deactivate maintenance plan error:", error);
  }
}

async function openMaintenanceRecordForm() {
  const container = document.getElementById(
    "maintenanceRecordFormContainer"
  );

  const form = document.getElementById("maintenanceRecordForm");
  const message = document.getElementById(
    "maintenanceRecordFormMessage"
  );

  form.reset();
  message.textContent = "";

  container.style.display = "block";

  const technicianSelect = document.getElementById(
    "maintenanceRecordTechnician"
  );

  technicianSelect.innerHTML =
    '<option value="">بدون انتخاب تعمیرکار</option>';

  try {
    const response = await fetch(`${API_URL}/technicians`);
    const technicians = await response.json();

    if (!response.ok) {
      throw new Error(
        technicians.detail || "دریافت فهرست تعمیرکاران ناموفق بود."
      );
    }

    technicians
      .filter(technician => Number(technician.is_active) === 1)
      .forEach(technician => {
        const option = document.createElement("option");

        option.value = technician.id;
        option.textContent = technician.full_name;

        technicianSelect.appendChild(option);
      });

  } catch (error) {
    message.textContent = error.message;
    console.error("Load technicians error:", error);
  }
}

function closeMaintenanceRecordForm() {
  document.getElementById(
    "maintenanceRecordFormContainer"
  ).style.display = "none";

  document.getElementById("maintenanceRecordForm").reset();

  document.getElementById(
    "maintenanceRecordFormMessage"
  ).textContent = "";
}

document.getElementById("maintenanceRecordForm")
  .addEventListener("submit", async function (event) {

    event.preventDefault();

    if (!currentMaintenancePlanId) {
      alert("برنامه سرویس انتخاب نشده است.");
      return;
    }

    const technicianValue = document.getElementById(
      "maintenanceRecordTechnician"
    ).value;

    const data = {
      technician_id: technicianValue
        ? Number(technicianValue)
        : null,

      service_date: document.getElementById(
        "maintenanceRecordDate"
      ).value,

      result: document.getElementById(
        "maintenanceRecordResult"
      ).value.trim(),

      notes: document.getElementById(
        "maintenanceRecordNotes"
      ).value.trim() || null
    };

    const message = document.getElementById(
      "maintenanceRecordFormMessage"
    );

    const saveButton = document.getElementById(
      "maintenanceRecordSaveButton"
    );

    message.textContent = "";
    saveButton.disabled = true;
    saveButton.textContent = "در حال ثبت...";

    try {
      const response = await fetch(
        `${API_URL}/maintenance/plans/${currentMaintenancePlanId}/records`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify(data)
        }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail || "ثبت سرویس ناموفق بود."
        );
      }

      alert(
        `سرویس با موفقیت ثبت شد.\nموعد بعدی: ${result.next_service_date}`
      );

      closeMaintenanceRecordForm();

      await showMaintenanceRecords(currentMaintenancePlanId);
      await loadMaintenancePlans();

    } catch (error) {
      message.textContent = error.message;
      console.error("Create maintenance record error:", error);

    } finally {
      saveButton.disabled = false;
      saveButton.textContent = "ثبت سرویس";
    }
  });

async function showMaintenanceDetails(planId) {
  const modal = document.getElementById("maintenanceDetailsModal");
  const content = document.getElementById("maintenanceDetailsContent");

  modal.classList.add("show");

  content.innerHTML = `
    <p class="empty-state">در حال دریافت اطلاعات...</p>
  `;

  try {
    const response = await fetch(
      `${API_URL}/maintenance/plans/${planId}`
    );

    const plan = await response.json();

    if (!response.ok) {
      throw new Error(
        plan.detail || "دریافت جزئیات برنامه ناموفق بود."
      );
    }

    content.innerHTML = `
      <div class="detail-grid">

        <div class="detail-item">
          <span>شناسه برنامه</span>
          <strong>#${escapeMaintenanceHTML(formatNumber(plan.id))}</strong>
        </div>

        <div class="detail-item">
          <span>نام جایگاه</span>
          <strong>${escapeMaintenanceHTML(plan.station_name || "-")}</strong>
        </div>

        <div class="detail-item">
          <span>نوع تجهیز</span>
          <strong>${escapeMaintenanceHTML(plan.equipment_type)}</strong>
        </div>

        <div class="detail-item">
          <span>فاصله سرویس</span>
          <strong>${escapeMaintenanceHTML(formatNumber(plan.interval_days))} روز</strong>
        </div>

        <div class="detail-item">
          <span>آخرین سرویس</span>
          <strong>${escapeMaintenanceHTML(plan.last_service_date || "ثبت نشده")}</strong>
        </div>

        <div class="detail-item">
          <span>موعد سرویس بعدی</span>
          <strong>${escapeMaintenanceHTML(plan.next_service_date)}</strong>
        </div>

        <div class="detail-item">
          <span>وضعیت برنامه</span>
          <strong>${escapeMaintenanceHTML(plan.service_status || "-")}</strong>
        </div>

        <div class="detail-item">
          <span>وضعیت فعال بودن</span>
          <strong>${Number(plan.is_active) === 1 ? "فعال" : "غیرفعال"}</strong>
        </div>

        <div class="detail-item" style="grid-column:1/-1">
          <span>توضیحات</span>
          <strong>${escapeMaintenanceHTML(plan.description || "توضیحاتی ثبت نشده است.")}</strong>
        </div>

      </div>
    `;

  } catch (error) {
    content.innerHTML = `
      <p class="empty-state">
        ${escapeMaintenanceHTML(error.message)}
      </p>
    `;

    console.error("Maintenance details error:", error);
  }
}

function closeMaintenanceDetailsModal() {
  document.getElementById("maintenanceDetailsModal")
    .classList.remove("show");
}

// ---------------- مدیریت کاربران و تخصیص نقش ----------------
async function loadUsers() {
  const body = document.getElementById("usersTableBody");
  if (!body || currentAuthenticatedUser?.role !== "service_manager") return;
  try {
    const response = await fetch(`${API_URL}/users`);
    const data = await response.json().catch(() => []);
    if (!response.ok) throw new Error(data.detail || "دریافت کاربران ناموفق بود");
    const roles = { station_manager: "مدیر جایگاه", station_operator: "اپراتور جایگاه", technician: "تعمیرکار", service_manager: "مدیر شرکت خدماتی" };
    body.innerHTML = data.length ? data.map(user => `<tr><td><strong>${escapeHTML(user.full_name)}</strong></td><td>${escapeHTML(user.username)}</td><td>${roles[user.role] || user.role}</td><td>${escapeHTML(user.station_ids || user.technician_specialty || (user.technician_id ? `تعمیرکار #${user.technician_id}` : "—"))}</td><td><span class="technician-status ${user.is_active ? "active" : "inactive"}">${user.is_active ? "فعال" : "غیرفعال"}</span></td><td>${user.role === "service_manager" && !currentAuthenticatedUser?.is_platform_admin ? "—" : `<div class="station-actions">${user.role !== "service_manager" ? `<button class="action" onclick="editUser(${user.id}, '${escapeHTML(user.full_name).replace(/'/g, "&#39;")}', '${user.role}', '${escapeHTML(user.station_ids || "")}')">ویرایش</button>` : ""} <button class="action ${user.is_active ? "danger-action" : ""}" onclick="toggleUserActive(${user.id}, ${user.is_active ? "false" : "true"}, '${escapeHTML(user.full_name).replace(/'/g, "&#39;")}')">${user.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}</button></div>`}</td></tr>`).join("") : `<tr><td colspan="6" class="empty-state">کاربری ثبت نشده است.</td></tr>`;
  } catch (error) { body.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHTML(error.message)}</td></tr>`; }
}

const userRoleSelect = document.getElementById("newUserRole");
if (userRoleSelect) userRoleSelect.addEventListener("change", () => {
  const isTechnician = userRoleSelect.value === "technician";
  document.getElementById("newUserStationsGroup").style.display = isTechnician ? "none" : "";
  document.getElementById("newUserTechnicianGroup").style.display = isTechnician ? "" : "none";
});

document.getElementById("userCreateForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const role = document.getElementById("newUserRole").value;
  const stationIds = document.getElementById("newUserStations").value.split(/[،,]/).map(x => x.trim()).filter(Boolean);
  const payload = { username: document.getElementById("newUsername").value.trim(), password: document.getElementById("newUserPassword").value, full_name: document.getElementById("newUserFullName").value.trim(), role, station_ids: role === "technician" ? [] : stationIds, technician_id: role === "technician" ? Number(document.getElementById("newUserTechnicianId").value) : null };
  const message = document.getElementById("userCreateMessage");
  try {
    const response = await fetch(`${API_URL}/users`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "ایجاد کاربر ناموفق بود");
    message.textContent = "حساب کاربری با موفقیت ایجاد شد."; message.className = "message success";
    event.target.reset(); document.getElementById("newUserStationsGroup").style.display = ""; document.getElementById("newUserTechnicianGroup").style.display = "none"; await loadUsers();
  } catch (error) { message.textContent = error.message; message.className = "message error"; }
});

async function editUser(userId, currentName, role, currentStations) {
  const fullName = prompt("نام و نام خانوادگی:", currentName);
  if (!fullName || fullName.trim().length < 2) return;
  const payload = { full_name: fullName.trim() };
  if (role === "station_manager" || role === "station_operator") {
    const stationText = prompt(role === "station_manager" ? "شناسه جایگاه‌ها (با ویرگول جدا کنید):" : "شناسه یک جایگاه:", currentStations);
    if (stationText === null) return;
    payload.station_ids = stationText.split(/[،,]/).map(x => x.trim()).filter(Boolean);
  }

  try {
    const response = await fetch(`${API_URL}/users/${userId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "ویرایش کاربر ناموفق بود");

    if (confirm("آیا می‌خواهید رمز عبور این کاربر را هم بازنشانی کنید؟")) {
      const newPassword = prompt("رمز عبور جدید را وارد کنید (حداقل ۸ نویسه):");
      if (newPassword === null) {
        await loadUsers();
        return;
      }
      if (newPassword.length < 8) throw new Error("رمز عبور باید حداقل ۸ نویسه داشته باشد.");
      const confirmPassword = prompt("رمز عبور جدید را دوباره وارد کنید:");
      if (confirmPassword === null) {
        await loadUsers();
        return;
      }
      if (newPassword !== confirmPassword) throw new Error("تکرار رمز عبور با رمز جدید مطابقت ندارد.");

      const resetResponse = await fetch(`${API_URL}/users/${userId}/password`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ new_password: newPassword })
      });
      const resetData = await resetResponse.json().catch(() => ({}));
      if (!resetResponse.ok) throw new Error(resetData.detail || "بازنشانی رمز عبور ناموفق بود");
      alert("مشخصات و رمز عبور کاربر با موفقیت به‌روزرسانی شد.");
    }

    await loadUsers();
  } catch (error) {
    alert(error.message);
    await loadUsers();
  }
}

async function toggleUserActive(userId, active, fullName) {
  if (!confirm(`${active ? "فعال‌سازی" : "غیرفعال‌سازی"} حساب «${fullName}» انجام شود؟`)) return;
  try {
    const response = await fetch(`${API_URL}/users/${userId}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ full_name: fullName, is_active: active }) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "به‌روزرسانی حساب ناموفق بود");
    await loadUsers();
  } catch (error) { alert(error.message); }
}

// ---------------- مدیریت شرکت‌های خدماتی و قراردادها ----------------

async function loadServiceCompaniesPage() {
  if (!currentAuthenticatedUser?.is_platform_admin) return;
  const companyBody = document.getElementById("companiesTableBody");
  const contractsBody = document.getElementById("contractsTableBody");
  try {
    const [companyResponse, stationResponse, contractResponse] = await Promise.all([
      fetch(`${API_URL}/service-companies`),
      fetch(`${API_URL}/stations`),
      fetch(`${API_URL}/station-service-contracts`)
    ]);
    const [companyData, stationData, contractData] = await Promise.all([
      companyResponse.json(), stationResponse.json(), contractResponse.json()
    ]);
    if (!companyResponse.ok) throw new Error(companyData.detail || "دریافت شرکت‌ها ناموفق بود.");
    if (!stationResponse.ok) throw new Error(stationData.detail || "دریافت جایگاه‌ها ناموفق بود.");
    if (!contractResponse.ok) throw new Error(contractData.detail || "دریافت قراردادها ناموفق بود.");

    const companies = companyData.companies || [];
    const stations = stationData.stations || [];
    const contracts = contractData.contracts || [];
    const companyOptions = companies.map(c => `<option value="${c.id}">${escapeHTML(c.company_name)}</option>`).join("");
    document.getElementById("managerCompanyId").innerHTML = `<option value="">انتخاب شرکت</option>${companyOptions}`;
    document.getElementById("contractCompanyId").innerHTML = `<option value="">انتخاب شرکت</option>${companyOptions}`;
    document.getElementById("contractStationId").innerHTML = `<option value="">انتخاب جایگاه</option>${stations.map(st => `<option value="${escapeHTML(st.station_id)}">${escapeHTML(st.station_name)} (${escapeHTML(st.station_id)})</option>`).join("")}`;

    companyBody.innerHTML = companies.length ? companies.map(c => `<tr>
      <td>${formatNumber(c.id)}</td><td><strong>${escapeHTML(c.company_name)}</strong></td>
      <td>${escapeHTML(c.phone || "—")}</td><td>${formatNumber(c.active_stations || 0)}</td>
      <td>${formatNumber(c.technician_count || 0)}</td>
      <td><span class="technician-status ${c.is_active ? "active" : "inactive"}">${c.is_active ? "فعال" : "غیرفعال"}</span></td>
      <td>
        <div class="station-actions">
          <button class="action edit-company-button" data-id="${c.id}" data-name="${escapeHTML(c.company_name)}" data-national-id="${escapeHTML(c.national_id || "")}" data-phone="${escapeHTML(c.phone || "")}" data-email="${escapeHTML(c.email || "")}" data-address="${escapeHTML(c.address || "")}">ویرایش</button>
          <button class="action" onclick="toggleServiceCompany(${c.id}, ${c.is_active ? "false" : "true"})">${c.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}</button>
        </div>
      </td>
    </tr>`).join("") : `<tr><td colspan="7">شرکتی ثبت نشده است.</td></tr>`;

    contractsBody.innerHTML = contracts.length ? contracts.map(c => `<tr>
      <td>${escapeHTML(c.station_name)} (${escapeHTML(c.station_id)})</td>
      <td>${escapeHTML(c.company_name)}</td><td>${escapeHTML(c.start_date || "—")}</td>
      <td>${escapeHTML(c.end_date || "—")}</td>
      <td><span class="technician-status ${c.status === "ACTIVE" ? "active" : "inactive"}">${c.status === "ACTIVE" ? "فعال" : "پایان‌یافته"}</span></td>
      <td>${escapeHTML(c.notes || "—")}</td></tr>`).join("") : `<tr><td colspan="6">قراردادی ثبت نشده است.</td></tr>`;
  } catch (error) {
    companyBody.innerHTML = `<tr><td colspan="7">${escapeHTML(error.message)}</td></tr>`;
    contractsBody.innerHTML = `<tr><td colspan="6">${escapeHTML(error.message)}</td></tr>`;
  }
}

document.getElementById("serviceCompanyForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const message = document.getElementById("companyFormMessage");
  const payload = {
    company_name: document.getElementById("companyName").value.trim(),
    national_id: document.getElementById("companyNationalId").value.trim() || null,
    phone: document.getElementById("companyPhone").value.trim() || null,
    email: document.getElementById("companyEmail").value.trim() || null,
    address: document.getElementById("companyAddress").value.trim() || null
  };
  try {
    const response = await fetch(`${API_URL}/service-companies`, {
      method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ثبت شرکت ناموفق بود.");
    message.textContent = "شرکت با موفقیت ثبت شد.";
    message.className = "message success";
    event.target.reset();
    await loadServiceCompaniesPage();
  } catch (error) { message.textContent = error.message; message.className = "message error"; }
});

async function toggleServiceCompany(companyId, isActive) {
  const action = isActive ? "فعال" : "غیرفعال";
  if (!confirm(`شرکت ${action} شود؟`)) return;
  try {
    const response = await fetch(`${API_URL}/service-companies/${companyId}`, {
      method: "PUT", headers: {"Content-Type":"application/json"}, body: JSON.stringify({is_active:isActive})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "تغییر وضعیت شرکت ناموفق بود.");
    await loadServiceCompaniesPage();
  } catch (error) { alert(error.message); }
}

document.getElementById("companiesTableBody")?.addEventListener("click", async event => {
  const button = event.target.closest(".edit-company-button");
  if (!button) return;
  const companyId = Number(button.dataset.id);
  const companyName = prompt("نام شرکت:", button.dataset.name || "");
  if (companyName === null) return;
  const nationalId = prompt("شناسه ملی:", button.dataset.nationalId || "");
  if (nationalId === null) return;
  const phone = prompt("شماره تماس:", button.dataset.phone || "");
  if (phone === null) return;
  const email = prompt("ایمیل:", button.dataset.email || "");
  if (email === null) return;
  const address = prompt("نشانی:", button.dataset.address || "");
  if (address === null) return;
  try {
    const response = await fetch(`${API_URL}/service-companies/${companyId}`, {
      method:"PUT", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        company_name:companyName.trim(), national_id:nationalId.trim() || null,
        phone:phone.trim() || null, email:email.trim() || null, address:address.trim() || null
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ویرایش شرکت ناموفق بود.");
    await loadServiceCompaniesPage();
  } catch(error) { alert(error.message); }
});

document.getElementById("companyManagerForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const companyId = document.getElementById("managerCompanyId").value;
  const message = document.getElementById("companyManagerMessage");
  try {
    const response = await fetch(`${API_URL}/service-companies/${companyId}/manager`, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        full_name:document.getElementById("companyManagerName").value.trim(),
        username:document.getElementById("companyManagerUsername").value.trim(),
        password:document.getElementById("companyManagerPassword").value
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ایجاد مدیر شرکت ناموفق بود.");
    message.textContent = "حساب مدیر شرکت ایجاد شد.";
    message.className = "message success";
    event.target.reset();
  } catch(error) { message.textContent = error.message; message.className = "message error"; }
});

document.getElementById("stationContractForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const message = document.getElementById("contractFormMessage");
  const payload = {
    station_id:document.getElementById("contractStationId").value,
    service_company_id:Number(document.getElementById("contractCompanyId").value),
    start_date:document.getElementById("contractStartDate").value || null,
    notes:document.getElementById("contractNotes").value.trim() || null
  };
  const stationLabel = document.getElementById("contractStationId").selectedOptions[0]?.textContent || payload.station_id;
  if (!confirm(`با ثبت این قرارداد، قرارداد فعال قبلی جایگاه «${stationLabel}» پایان می‌یابد. ادامه می‌دهید؟`)) return;
  try {
    const response = await fetch(`${API_URL}/station-service-contracts`, {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ثبت قرارداد ناموفق بود.");
    message.textContent = "قرارداد جدید ثبت شد و قرارداد قبلی در تاریخچه باقی ماند.";
    message.className = "message success";
    event.target.reset();
    await loadServiceCompaniesPage();
  } catch(error) { message.textContent = error.message; message.className = "message error"; }
});

// ---------------- احراز هویت و اجرای اولیه سامانه ----------------

const AUTH_TOKEN_KEY = "sookhtyar_access_token";
const nativeFetch = window.fetch.bind(window);
let currentAuthenticatedUser = null;
let authRedirecting = false;

window.fetch = function (input, init = {}) {
  const requestUrl = typeof input === "string" ? input : input.url;
  const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
  const token = sessionStorage.getItem(AUTH_TOKEN_KEY);
  if (token && !String(requestUrl).includes("/auth/login")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return nativeFetch(input, { ...init, headers }).then(response => {
    if (response.status === 401 && token && !String(requestUrl).includes("/auth/login") && !authRedirecting) {
      authRedirecting = true;
      sessionStorage.removeItem(AUTH_TOKEN_KEY);
      showLoginScreen("نشست ورود منقضی شده است. لطفاً دوباره وارد شوید.");
    }
    return response;
  });
};

function showLoginScreen(message = "") {
  document.getElementById("appLayout").style.display = "none";
  document.getElementById("loginScreen").style.display = "flex";
  const messageBox = document.getElementById("loginMessage");
  messageBox.textContent = message;
  document.getElementById("loginPassword").value = "";
}

function showApplication(user) {
  currentAuthenticatedUser = user || {};
  document.getElementById("loginScreen").style.display = "none";
  document.getElementById("appLayout").style.display = "";
  const name = currentAuthenticatedUser.full_name || currentAuthenticatedUser.username || "کاربر سامانه";
  const roleNames = {
    service_manager: "مدیر خدمات",
    station_manager: "مدیر جایگاه",
    station_operator: "اپراتور جایگاه",
    technician: "تعمیرکار"
  };
  document.getElementById("currentUserName").textContent = name;
  document.getElementById("currentUserRole").textContent =
    currentAuthenticatedUser.is_platform_admin ? "مدیر کل سوختینو" :
    (roleNames[currentAuthenticatedUser.role] || "حساب کاربری");
  const avatarEl = document.querySelector(".profile .avatar");
  if (avatarEl && name.trim()) {
    avatarEl.textContent = name.trim().charAt(0);
  }
  applyRoleNavigation();
  initializeApplication();
}

function applyRoleNavigation() {
  const role = currentAuthenticatedUser?.role;
  const permissions = {
    service_manager: ["dashboard", "faults", "stations", "technicians", "users", "reports", "maintenance", "notifications", "subscriptions"],
    station_manager: ["dashboard", "faults", "stations", "maintenance", "notifications", "subscriptions"],
    station_operator: ["dashboard", "faults", "notifications", "subscriptions"],
    technician: ["dashboard", "faults", "notifications", "subscriptions"]
  };
  if (currentAuthenticatedUser?.is_platform_admin) permissions.service_manager.push("companies");
  const allowed = permissions[role] || [];
  document.querySelectorAll(".nav-item[data-page]").forEach(item => { item.style.display = allowed.includes(item.dataset.page) ? "flex" : "none"; });
  const registerFaultButton = document.getElementById("registerFaultButton");
  if (registerFaultButton) registerFaultButton.style.display = role === "station_operator" ? "inline-flex" : "none";
  const addStationButton = document.getElementById("addStationButton");
  if (addStationButton) addStationButton.style.display = role === "station_manager" ? "inline-flex" : "none";
  const dashboardTechSection = document.getElementById("dashboardTechnicians")?.closest(".section");
  if (dashboardTechSection) dashboardTechSection.style.display = role === "service_manager" ? "" : "none";
  const dashboardTitle = document.querySelector("#dashboardPage .topbar h1");
  if (dashboardTitle) dashboardTitle.textContent = ({ service_manager: "پیشخوان مدیر شرکت خدماتی", station_manager: "پیشخوان مدیر جایگاه", station_operator: "پیشخوان اپراتور جایگاه", technician: "پیشخوان تعمیرکار" })[role] || "پیشخوان سوختینو";
}

function initializeApplication() {
  render();
  loadStations();
  loadFaults();
  if (currentAuthenticatedUser?.role === "service_manager") { loadDashboardTechnicians(); loadUsers(); }
  loadNotifications();
}

async function changeOwnPassword() {
  const currentPassword = prompt("رمز عبور فعلی را وارد کنید:");
  if (currentPassword === null) return;

  const newPassword = prompt("رمز عبور جدید را وارد کنید (حداقل ۸ نویسه):");
  if (newPassword === null) return;
  if (newPassword.length < 8) {
    alert("رمز عبور جدید باید حداقل ۸ نویسه داشته باشد.");
    return;
  }

  const confirmation = prompt("رمز عبور جدید را دوباره وارد کنید:");
  if (confirmation === null) return;
  if (newPassword !== confirmation) {
    alert("تکرار رمز عبور با رمز جدید مطابقت ندارد.");
    return;
  }

  try {
    const response = await fetch(`${API_URL}/auth/change-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword
      })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "تغییر رمز عبور ناموفق بود");
    logout("رمز عبور تغییر کرد. لطفاً با رمز جدید دوباره وارد شوید.");
  } catch (error) {
    alert(error.message);
  }
}

async function logout(message = "") {
  sessionStorage.removeItem(AUTH_TOKEN_KEY);
  currentAuthenticatedUser = null;
  authRedirecting = false;
  showLoginScreen(message);
}

const passwordInput = document.getElementById("loginPassword");
const togglePasswordButton = document.getElementById("togglePassword");

togglePasswordButton.addEventListener("click", function () {
  const shouldShowPassword = passwordInput.type === "password";
  passwordInput.type = shouldShowPassword ? "text" : "password";
  togglePasswordButton.innerHTML = shouldShowPassword
    ? '<svg class="eye-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>'
    : '<svg class="eye-off-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"/><path d="M9.9 5.2A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a15.7 15.7 0 0 1-3.1 3.8M6.2 6.2C3.5 8 2 12 2 12s3.6 7 10 7c1.2 0 2.3-.2 3.3-.6"/></svg>';
  const label = shouldShowPassword ? "مخفی‌کردن رمز عبور" : "نمایش رمز عبور";
  togglePasswordButton.setAttribute("aria-label", label);
  togglePasswordButton.setAttribute("title", label);
  togglePasswordButton.setAttribute("aria-pressed", String(shouldShowPassword));
});

document.getElementById("loginForm").addEventListener("submit", async function (event) {
  event.preventDefault();
  const username = document.getElementById("loginUsername").value.trim();
  const password = document.getElementById("loginPassword").value;
  const button = document.getElementById("loginButton");
  const message = document.getElementById("loginMessage");
  button.disabled = true;
  button.textContent = "در حال ورود...";
  message.textContent = "";
  try {
    const response = await nativeFetch(`${API_URL}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(typeof result.detail === "string" ? result.detail : "نام کاربری یا رمز عبور صحیح نیست.");
    }
    const token = result.access_token || result.token;
    if (!token) throw new Error("توکن ورود از سرور دریافت نشد. پاسخ API را بررسی کنید.");
    sessionStorage.setItem(AUTH_TOKEN_KEY, token);
    let user = result.user || null;
    if (!user) {
      const meResponse = await window.fetch(`${API_URL}/auth/me`);
      const meResult = await meResponse.json().catch(() => ({}));
      if (!meResponse.ok) throw new Error(meResult.detail || "دریافت اطلاعات حساب کاربری ناموفق بود.");
      user = meResult.user || meResult;
    }
    showApplication(user);
  } catch (error) {
    sessionStorage.removeItem(AUTH_TOKEN_KEY);
    message.textContent = error.message || "ورود ناموفق بود.";
  } finally {
    button.disabled = false;
    button.textContent = "ورود به سامانه";
  }
});

async function checkExistingLogin() {
  const token = sessionStorage.getItem(AUTH_TOKEN_KEY);
  if (!token) {
    showLoginScreen();
    return;
  }
  try {
    const response = await nativeFetch(`${API_URL}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error("نشست ورود منقضی شده است. دوباره وارد شوید.");
    showApplication(result.user || result);
  } catch (error) {
    sessionStorage.removeItem(AUTH_TOKEN_KEY);
    showLoginScreen(error.message);
  }
}

checkExistingLogin();


// =========================================================
// اشتراک‌ها و صورتحساب‌ها - بدون اتصال درگاه پرداخت
// =========================================================
let subscriptionPlansCache = [];
let subscriptionCompaniesCache = [];
let subscriptionStationsCache = [];

function subscriptionStatusLabel(status) {
  return ({ ACTIVE: "فعال", PENDING: "در انتظار پرداخت", EXPIRED: "منقضی", CANCELLED: "لغوشده" })[status] || status;
}
function subscriptionAccountLabel(type) {
  return type === "service_company" ? "شرکت خدماتی" : "جایگاه سوخت";
}
function subscriptionAmount(value, currency) {
  return `${formatNumber(value)} ${escapeHTML(currency || "IRR")}`;
}
function renderSubscriptionPlanOptions() {
  const type = document.getElementById("subAccountType")?.value || "service_company";
  const select = document.getElementById("subPlanSelect");
  if (!select) return;
  const options = subscriptionPlansCache.filter(plan => plan.account_type === type && Number(plan.is_active) === 1);
  select.innerHTML = `<option value="">انتخاب پلن</option>` + options.map(plan =>
    `<option value="${Number(plan.id)}">${escapeHTML(plan.name)} - ${plan.billing_cycle === "yearly" ? "سالانه" : "ماهانه"} - ${subscriptionAmount(plan.price_amount, plan.currency)}</option>`
  ).join("");
}


function renderSubscriptionAccountOptions() {
  const select = document.getElementById("subAccountId");
  const type = document.getElementById("subAccountType")?.value || "service_company";
  if (!select) return;
  let options = [];
  if (type === "service_company") {
    options = subscriptionCompaniesCache.filter(company => Number(company.is_active) === 1).map(company => ({
      value: String(company.id),
      label: company.company_name
    }));
  } else {
    options = subscriptionStationsCache.map(station => ({
      value: station.station_id,
      label: `${station.station_name} (${station.station_id})`
    }));
  }
  select.innerHTML = `<option value="">انتخاب حساب</option>` + options.map(item =>
    `<option value="${escapeHTML(item.value)}">${escapeHTML(item.label)}</option>`
  ).join("");
}

async function loadSubscriptionData() {
  const subBody = document.getElementById("subscriptionTableBody");
  const invoiceBody = document.getElementById("invoiceTableBody");
  if (!subBody || !invoiceBody) return;
  subBody.innerHTML = `<tr><td colspan="8">در حال دریافت...</td></tr>`;
  invoiceBody.innerHTML = `<tr><td colspan="8">در حال دریافت...</td></tr>`;
  const isAdmin = Boolean(currentAuthenticatedUser?.is_platform_admin);
  const role = currentAuthenticatedUser?.role;
  const canCreateOwn = isAdmin || role === "service_manager" || role === "station_manager";
  document.getElementById("subscriptionAdminOverview").style.display = isAdmin ? "grid" : "none";
  document.getElementById("subscriptionPlanAdminCard").style.display = isAdmin ? "" : "none";
  document.getElementById("subscriptionCreateAdminCard").style.display = canCreateOwn ? "" : "none";
  const accountTypeSelect = document.getElementById("subAccountType");
  if (!isAdmin && accountTypeSelect) {
    accountTypeSelect.value = role === "station_manager" ? "station" : "service_company";
    accountTypeSelect.disabled = true;
  } else if (accountTypeSelect) {
    accountTypeSelect.disabled = false;
  }
  try {
    subscriptionCompaniesCache = [];
    subscriptionStationsCache = [];
    if (isAdmin || role === "service_manager") {
      const companyResponse = await fetch(`${API_URL}/service-companies`);
      const companyData = await companyResponse.json();
      if (companyResponse.ok) subscriptionCompaniesCache = companyData.companies || [];
    }
    if (isAdmin || role === "station_manager") {
      const stationResponse = await fetch(`${API_URL}/stations`);
      const stationData = await stationResponse.json();
      if (stationResponse.ok) subscriptionStationsCache = stationData.stations || [];
    }
    const [plansResponse, subsResponse, invoicesResponse] = await Promise.all([
      fetch(`${API_URL}/subscription/plans`),
      fetch(`${API_URL}/subscriptions`),
      fetch(`${API_URL}/invoices`)
    ]);
    const [plansData, subsData, invoicesData] = await Promise.all([
      plansResponse.json(), subsResponse.json(), invoicesResponse.json()
    ]);
    if (!plansResponse.ok) throw new Error(plansData.detail || "دریافت پلن‌ها ناموفق بود.");
    if (!subsResponse.ok) throw new Error(subsData.detail || "دریافت اشتراک‌ها ناموفق بود.");
    if (!invoicesResponse.ok) throw new Error(invoicesData.detail || "دریافت صورتحساب‌ها ناموفق بود.");
    subscriptionPlansCache = plansData.plans || [];
    renderSubscriptionPlanOptions();
    renderSubscriptionAccountOptions();
    const accountSelect = document.getElementById("subAccountId");
    if (accountSelect && !isAdmin) accountSelect.disabled = false;
    const planBody = document.getElementById("subscriptionPlanTableBody");
    if (planBody) {
      planBody.innerHTML = isAdmin
        ? (subscriptionPlansCache.length ? subscriptionPlansCache.map(plan => `
            <tr>
              <td>${escapeHTML(plan.name)}</td>
              <td>${subscriptionAccountLabel(plan.account_type)}</td>
              <td>${plan.billing_cycle === "yearly" ? "سالانه" : "ماهانه"}</td>
              <td>${formatNumber(plan.duration_days)} روز</td>
              <td>${subscriptionAmount(plan.price_amount, plan.currency)}</td>
              <td>${Number(plan.is_active) ? "فعال" : "غیرفعال"}</td>
              <td><button class="action" onclick="editSubscriptionPlan(${Number(plan.id)})">ویرایش</button> <button class="action ${Number(plan.is_active) ? "danger-action" : ""}" onclick="toggleSubscriptionPlan(${Number(plan.id)}, ${Number(plan.is_active) ? "false" : "true"})">${Number(plan.is_active) ? "غیرفعال‌سازی" : "فعال‌سازی"}</button></td>
            </tr>`).join("") : `<tr><td colspan="7">هنوز پلنی تعریف نشده است.</td></tr>`)
        : "";
    }

    const subscriptions = subsData.subscriptions || [];
    subBody.innerHTML = subscriptions.length ? subscriptions.map(item => {
      const canManage = isAdmin || role === "service_manager" || role === "station_manager";
      const actions = canManage ? `
        <button class="action" onclick="showSubscriptionHistory(${Number(item.id)})">تاریخچه</button>
        ${item.status !== "CANCELLED" ? `<button class="action" onclick="renewSubscription(${Number(item.id)})">صدور تمدید</button>` : ""}
        ${isAdmin && item.status !== "CANCELLED" ? `<button class="action danger-action" onclick="cancelSubscription(${Number(item.id)})">لغو</button>` : ""}
      ` : `<button class="action" onclick="showSubscriptionHistory(${Number(item.id)})">تاریخچه</button>`;
      return `<tr>
        <td>${escapeHTML(item.account_name || item.account_id)}</td>
        <td>${subscriptionAccountLabel(item.account_type)}</td>
        <td>${escapeHTML(item.plan_name)}</td>
        <td>${escapeHTML(item.start_date)}</td>
        <td>${escapeHTML(item.end_date)}</td>
        <td>${subscriptionAmount(item.price_amount, item.currency)}</td>
        <td><span class="status ${item.status === "ACTIVE" ? "done" : item.status === "PENDING" ? "warning" : "inactive"}">${subscriptionStatusLabel(item.status)}</span></td>
        <td>${actions}</td>
      </tr>`;
    }).join("") : `<tr><td colspan="8" class="empty-state">اشتراکی برای این حساب ثبت نشده است.</td></tr>`;

    const invoices = invoicesData.invoices || [];
    invoiceBody.innerHTML = invoices.length ? invoices.map(item => `
      <tr>
        <td>${escapeHTML(item.invoice_number)}</td>
        <td>${escapeHTML(item.account_name || item.account_id)}</td>
        <td>${escapeHTML(item.plan_name)}</td>
        <td>${subscriptionAmount(item.amount, item.currency)}</td>
        <td>${escapeHTML(item.issue_date)}</td>
        <td>${escapeHTML(item.due_date)}</td>
        <td><span class="status ${item.status === "PAID" ? "done" : item.status === "UNPAID" ? "warning" : "inactive"}">${item.status === "PAID" ? "پرداخت‌شده" : item.status === "UNPAID" ? "پرداخت‌نشده" : "باطل‌شده"}</span></td>
        <td>${isAdmin && item.status === "UNPAID" ? `<button class="action" onclick="markInvoicePaid(${Number(item.id)})">ثبت پرداخت دستی</button>` : "—"}</td>
      </tr>
    `).join("") : `<tr><td colspan="8" class="empty-state">صورتحسابی برای نمایش وجود ندارد.</td></tr>`;

    if (isAdmin) {
      const overviewResponse = await fetch(`${API_URL}/admin/overview`);
      const overview = await overviewResponse.json();
      if (overviewResponse.ok) {
        document.getElementById("subOverviewCompanies").textContent = formatNumber(overview.companies);
        document.getElementById("subOverviewStations").textContent = formatNumber(overview.stations);
        document.getElementById("subOverviewActive").textContent = formatNumber(overview.active_subscriptions);
        document.getElementById("subOverviewPending").textContent = formatNumber(overview.pending_subscriptions);
        document.getElementById("subOverviewUnpaid").textContent = formatNumber(overview.unpaid_invoices);
      }
    }
  } catch (error) {
    subBody.innerHTML = `<tr><td colspan="8" class="empty-state">${escapeHTML(error.message)}</td></tr>`;
    invoiceBody.innerHTML = `<tr><td colspan="8" class="empty-state">دریافت صورتحساب‌ها ناموفق بود.</td></tr>`;
  }
}

document.getElementById("subAccountType")?.addEventListener("change", () => {
  renderSubscriptionPlanOptions();
  renderSubscriptionAccountOptions();
});
document.getElementById("subscriptionPlanForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const message = document.getElementById("subscriptionPlanMessage");
  const payload = {
    name: document.getElementById("subPlanName").value.trim(),
    account_type: document.getElementById("subPlanAccountType").value,
    billing_cycle: document.getElementById("subPlanCycle").value,
    duration_days: Number(document.getElementById("subPlanDuration").value),
    price_amount: Number(document.getElementById("subPlanPrice").value),
    currency: document.getElementById("subPlanCurrency").value.trim() || "IRR",
    description: document.getElementById("subPlanDescription").value.trim() || null,
    is_active: true
  };
  try {
    const response = await fetch(`${API_URL}/subscription/plans`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ثبت پلن ناموفق بود.");
    message.textContent = "پلن با موفقیت ثبت شد.";
    message.className = "message success";
    event.target.reset();
    document.getElementById("subPlanDuration").value = "30";
    document.getElementById("subPlanPrice").value = "0";
    document.getElementById("subPlanCurrency").value = "IRR";
    await loadSubscriptionData();
  } catch (error) {
    message.textContent = error.message;
    message.className = "message error";
  }
});

document.getElementById("subscriptionCreateForm")?.addEventListener("submit", async event => {
  event.preventDefault();
  const message = document.getElementById("subscriptionCreateMessage");
  const payload = {
    account_type: document.getElementById("subAccountType").value,
    account_id: document.getElementById("subAccountId").value.trim(),
    plan_id: Number(document.getElementById("subPlanSelect").value),
    start_date: document.getElementById("subStartDate").value || null,
    notes: document.getElementById("subCreateNotes").value.trim() || null
  };
  try {
    const response = await fetch(`${API_URL}/subscriptions`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ایجاد اشتراک ناموفق بود.");
    message.textContent = `اشتراک ثبت شد. شماره صورتحساب: ${data.invoice_id}`;
    message.className = "message success";
    event.target.reset();
    renderSubscriptionPlanOptions();
    await loadSubscriptionData();
  } catch (error) {
    message.textContent = error.message;
    message.className = "message error";
  }
});



async function showSubscriptionHistory(subscriptionId) {
  try {
    const response = await fetch(`${API_URL}/subscriptions/${subscriptionId}/history`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "دریافت تاریخچه اشتراک ناموفق بود.");
    if (!data.history?.length) {
      alert("برای این اشتراک هنوز رویدادی ثبت نشده است.");
      return;
    }
    const lines = data.history.map(item =>
      `${formatFaultDate(item.created_at)} | ${item.event_type} | ${item.actor_name || "سامانه"}\n${item.details || ""}`
    );
    alert(lines.join("\n\n"));
  } catch (error) { alert(error.message); }
}

async function editSubscriptionPlan(planId) {
  const plan = subscriptionPlansCache.find(item => Number(item.id) === Number(planId));
  if (!plan) return;
  const name = prompt("نام پلن:", plan.name);
  if (name === null) return;
  const priceText = prompt("مبلغ پلن به ریال:", String(plan.price_amount));
  if (priceText === null) return;
  const durationText = prompt("مدت پلن به روز:", String(plan.duration_days));
  if (durationText === null) return;
  const description = prompt("توضیحات:", plan.description || "") ;
  if (description === null) return;
  try {
    const response = await fetch(`${API_URL}/subscription/plans/${planId}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name.trim(), price_amount: Number(priceText), duration_days: Number(durationText), description })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ویرایش پلن ناموفق بود.");
    await loadSubscriptionData();
  } catch (error) { alert(error.message); }
}
async function toggleSubscriptionPlan(planId, isActive) {
  if (!confirm(isActive ? "پلن فعال شود؟" : "پلن غیرفعال شود؟")) return;
  try {
    const response = await fetch(`${API_URL}/subscription/plans/${planId}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_active: isActive })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "تغییر وضعیت پلن ناموفق بود.");
    await loadSubscriptionData();
  } catch (error) { alert(error.message); }
}

async function markInvoicePaid(invoiceId) {
  const paymentMethod = prompt("روش ثبت پرداخت را وارد کنید (مثلاً کارت‌به‌کارت، حواله، نقدی):", "manual");
  if (!paymentMethod) return;
  const reference = prompt("شماره پیگیری یا مرجع پرداخت (اختیاری):") || null;
  try {
    const response = await fetch(`${API_URL}/invoices/${invoiceId}/mark-paid`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ payment_method: paymentMethod, reference })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "ثبت پرداخت ناموفق بود.");
    alert("پرداخت ثبت شد و اشتراک فعال گردید.");
    await loadSubscriptionData();
  } catch (error) { alert(error.message); }
}

async function renewSubscription(subscriptionId) {
  const planIdText = prompt("شناسه پلن جدید برای تمدید (خالی = همان پلن فعلی):");
  if (planIdText === null) return;
  const payload = { plan_id: planIdText.trim() ? Number(planIdText) : null, notes: "تمدید از پنل مدیریت" };
  try {
    const response = await fetch(`${API_URL}/subscriptions/${subscriptionId}/renew`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "صدور صورتحساب تمدید ناموفق بود.");
    alert(`صورتحساب تمدید صادر شد. شماره: ${data.invoice_id}`);
    await loadSubscriptionData();
  } catch (error) { alert(error.message); }
}

async function cancelSubscription(subscriptionId) {
  const reason = prompt("دلیل لغو اشتراک را وارد کنید:");
  if (!reason || reason.trim().length < 3) return;
  try {
    const response = await fetch(`${API_URL}/subscriptions/${subscriptionId}/cancel`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "لغو اشتراک ناموفق بود.");
    alert("اشتراک لغو شد.");
    await loadSubscriptionData();
  } catch (error) { alert(error.message); }
}

// فهرست تجهیزات همان جایگاه برای فرم ثبت خرابی
async function loadFaultAssets() {
  const select = document.getElementById("assetSelect");
  const stationId = document.getElementById("station").value;
  select.length = 1;
  if (!stationId) return;
  const response = await fetch(`${API_URL}/equipment/assets?station_id=${encodeURIComponent(stationId)}`).catch(() => null);
  if (!response || !response.ok) return;
  for (const asset of (await response.json()).assets) {
    select.add(new Option([asset.name, asset.code].filter(Boolean).join(" - "), asset.id));
  }
}
document.getElementById("station").addEventListener("change", loadFaultAssets);
document.getElementById("assetSelect").addEventListener("focus", function () { if (this.length === 1) loadFaultAssets(); });

async function loadPlanAssets() {
  const select = document.getElementById("maintenanceAssetInput");
  const stationId = document.getElementById("maintenanceStationInput").value;
  select.length = 1;
  if (!stationId) return;
  const response = await fetch(`${API_URL}/equipment/assets?station_id=${encodeURIComponent(stationId)}`).catch(() => null);
  if (!response || !response.ok) return;
  for (const asset of (await response.json()).assets) {
    select.add(new Option([asset.name, asset.code].filter(Boolean).join(" - "), asset.id));
  }
}
document.getElementById("maintenanceStationInput").addEventListener("change", loadPlanAssets);
document.getElementById("maintenanceAssetInput").addEventListener("focus", function () { if (this.length === 1) loadPlanAssets(); });

// تجهیزات قابل مشاهده برای کاربر جاری (دامنه دید سمت سرور)
async function loadContractAssets() {
  const box = document.getElementById("contractAssets");
  const response = await fetch(`${API_URL}/equipment/assets`).catch(() => null);
  if (!response || !response.ok) return;
  const { assets } = await response.json();
  box.textContent = assets.length ? "" : "تجهیزی ثبت نشده است.";
  for (const asset of assets) {
    const row = document.createElement("p");
    row.textContent = [asset.station_id, asset.name, asset.brand, asset.model, asset.health].filter(Boolean).join(" | ") + " ";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "تاریخچه";
    button.onclick = async () => {
      const r = await fetch(`${API_URL}/equipment/assets/${asset.id}/history`);
      if (!r.ok) return alert("دریافت تاریخچه ناموفق بود.");
      const d = await r.json();
      alert([
        ...d.faults.map(f => `خرابی #${f.id} | ${f.description}`),
        ...d.services.map(s => `سرویس | ${s.service_date} | ${s.result}`),
        ...d.reports.map(p => `گزارش تعمیر | ${p.operations} | تست: ${p.test_result}`),
        ...d.plans.map(x => `برنامه سرویس | ${x.next_service_date} | ${x.status}`),
        ...d.changes.map(x => `تغییر | ${x.created_at} | ${x.event}`),
        ...d.parts.map(p => `قطعه | ${p.name} × ${p.quantity}`)
      ].join("\n") || "سابقه‌ای ثبت نشده است.");
    };
    row.append(button);
    box.append(row);
  }
}
document.getElementById("contractAssets").closest("section").addEventListener("mouseenter", function () {
  if (!document.getElementById("contractAssets").childNodes.length) loadContractAssets();
});
document.addEventListener("click", () => setTimeout(() => {
  const box = document.getElementById("contractAssets");
  if (box.offsetParent && !box.childNodes.length) loadContractAssets();
}, 0));
