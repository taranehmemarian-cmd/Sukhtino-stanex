// آدرس API؛ چون پنل از همان FastAPI سرو می‌شود، از آدرس نسبی استفاده می‌کنیم.
const API_URL = "";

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
      `سوابق سرویس برنامه شماره ${planId}`;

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
      `${data.total} جایگاه با موفقیت دریافت شد.`;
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
    // جست‌وجو در شماره درخواست، جایگاه، تجهیز و تعمیرکار
    const searchable = [
      r.id,
      r.station,
      r.stationId,
      r.equipment,
      r.worker
    ].join(" ").toLocaleLowerCase();

    const matchesSearch = searchable.includes(search);

    // فیلتر اولویت
    const matchesPriority =
      priorityFilter === "all" ||
      r.priority === priorityFilter;

    // فیلتر وضعیت
    const matchesStatus =
      statusFilter === "all" ||
      r.statusCode === statusFilter;

    // فیلتر تعمیرکار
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

    // فیلتر بازه زمانی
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

  // مرتب‌سازی بر اساس اولویت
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
        <td>#${r.id}</td>

        <td>
          <strong>${escapeHTML(r.station)}</strong>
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
        </td>

        <td>${escapeHTML(r.worker)}</td>

        <td>
          <button
            class="action"
            id="status-button-${r.id}"
            onclick="changeStatus(${r.id})"
            ${r.statusCode === "COMPLETED" ? "disabled" : ""}>
            تغییر وضعیت
          </button>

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
        </td>
      </tr>
    `).join("");
  }

  // آمار پیشخوان همیشه بر اساس تمام درخواست‌هاست، نه نتایج فیلتر
  document.getElementById("total").innerText = requests.length;

  document.getElementById("urgent").innerText =
    requests.filter(r =>
      r.priority === "فوری" &&
      r.statusCode !== "COMPLETED"
    ).length;

  document.getElementById("working").innerText =
    requests.filter(r =>
      r.statusCode === "IN_PROGRESS"
    ).length;

  document.getElementById("completed").innerText =
    requests.filter(r =>
      r.statusCode === "COMPLETED"
    ).length;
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

// دریافت و نمایش تاریخچه تغییر وضعیت
async function showHistory(id) {
  const modal = document.getElementById("historyModal");
  const content = document.getElementById("historyContent");

  modal.classList.add("show");
  content.textContent = "در حال دریافت تاریخچه...";

  try {
    const response = await fetch(`${API_URL}/faults/${id}/history`);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();

    if (!data.history || data.history.length === 0) {
      content.textContent = "هنوز تغییری برای این درخواست ثبت نشده است.";
      return;
    }

    const statusNames = {
      NEW: "جدید",
      IN_PROGRESS: "در حال بررسی",
      COMPLETED: "تکمیل شده"
    };

    content.innerHTML = `
      <div class="history-list">
        ${data.history.map(item => `
          <div class="history-item">
            <p>
              ${escapeHTML(statusNames[item.old_status] || "شروع")}
              ←
              ${escapeHTML(statusNames[item.new_status] || item.new_status)}
            </p>
            <small>${escapeHTML(item.changed_at)}</small>
          </div>
        `).join("")}
      </div>
    `;

  } catch (error) {
    console.error("History loading error:", error);
    content.textContent = "دریافت تاریخچه ناموفق بود.";
  }
}

function closeHistoryModal() {
  document.getElementById("historyModal").classList.remove("show");
}

// ---------------- جزئیات کامل درخواست خرابی ----------------


// تبدیل تاریخ دریافتی از سرور به تاریخ و ساعت ایران با نمایش فارسی
function formatFaultDate(value) {
  if (!value) return "ثبت نشده";

  let normalized = String(value).trim().replace(" ", "T");

  // زمان‌های قدیمی SQLite بدون منطقه زمانی ذخیره شده‌اند و UTC هستند.
  // برای تشخیص درست، آن‌ها را UTC در نظر می‌گیریم.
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

// نمایش اعداد با قالب فارسی
function formatNumber(value) {
  return Number(value || 0).toLocaleString("fa-IR");
}


// ساخت یک بخش از جزئیات به‌صورت کارت اطلاعات
function createFaultDetailItem(label, value) {
  return `
        <div class="detail-item">
          <small>${escapeHTML(label)}</small>
          <strong>${escapeHTML(value ?? "ثبت نشده")}</strong>
        </div>
      `;
}

// دریافت جزئیات درخواست، تاریخچه، تخصیص‌ها و اقدامات تعمیراتی
// دریافت جزئیات درخواست، تاریخچه، تخصیص‌ها و اقدامات تعمیراتی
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

  if (title) title.textContent = `جزئیات درخواست شماره ${fault.id}`;
  modal.classList.add("show");
  content.textContent = "در حال دریافت اطلاعات درخواست...";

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
    fetchSection(`${API_URL}/faults/${id}/assignments`, "سوابق تخصیص"),
    fetchSection(`${API_URL}/faults/${id}/actions`, "اقدامات تعمیراتی"),
    fetchSection(`${API_URL}/technicians`, "فهرست تعمیرکاران")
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

  const activeAssignment = assignmentsData.find(item => !item.ended_at);
  const currentWorker =
    activeAssignment?.technician_name ||
    "تعمیرکاری تخصیص داده نشده است.";

  const safetyText = fault.isSafetyRisk ? "بله" : "خیر";
  const createdText = formatFaultDate(fault.createdAt);

  const historyNames = {
    NEW: "در انتظار",
    IN_PROGRESS: "در حال تعمیر",
    COMPLETED: "تکمیل شده"
  };

  const historyHTML = historyResult.status === "rejected"
    ? `<p class="empty-state">دریافت تاریخچه ناموفق بود: ${escapeHTML(historyResult.reason.message)}</p>`
    : historyData.length
      ? `
            <div class="history-list">
              ${historyData.map(item => `
                <div class="history-item">
                  <p>
                    ${escapeHTML(historyNames[item.old_status] || "شروع")}
                    ←
                    ${escapeHTML(historyNames[item.new_status] || item.new_status || "نامشخص")}
                  </p>
                  <small>${escapeHTML(formatFaultDate(item.changed_at))}</small>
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

  if (fault.statusCode === "COMPLETED") {
    assignmentFormHTML = `
          <p class="empty-state">
            این درخواست تکمیل شده است و امکان تخصیص تعمیرکار جدید ندارد.
          </p>
        `;
  } else if (techniciansResult.status === "rejected") {
    assignmentFormHTML = `
          <p class="empty-state">
            دریافت فهرست تعمیرکاران ناموفق بود:
            ${escapeHTML(techniciansResult.reason.message)}
          </p>
        `;
  } else if (!techniciansData.length) {
    assignmentFormHTML = `
          <p class="empty-state">
            تعمیرکار فعالی برای تخصیص وجود ندارد. ابتدا از بخش مدیریت تعمیرکاران، یک تعمیرکار فعال ثبت یا فعال کنید.
          </p>
        `;
  } else {
    assignmentFormHTML = `
          <div class="fault-assignment-form">
            <div class="form-group">
              <label for="faultTechnicianSelect">انتخاب تعمیرکار</label>
              <select id="faultTechnicianSelect">
                <option value="">انتخاب تعمیرکار</option>
                ${techniciansData.map(technician => `
                  <option value="${Number(technician.id)}"
                    ${activeAssignment && Number(activeAssignment.technician_id) === Number(technician.id) ? "selected" : ""}>
                    ${escapeHTML(technician.full_name)}
                    ${technician.specialty ? ` - ${escapeHTML(technician.specialty)}` : ""}
                  </option>
                `).join("")}
              </select>
            </div>
            <div class="form-group">
              <label for="faultAssignmentNotes">توضیحات تخصیص (اختیاری)</label>
              <textarea id="faultAssignmentNotes" rows="2"
                placeholder="مثلاً زمان مراجعه یا توضیحات لازم برای تعمیرکار"></textarea>
            </div>
            <p class="fault-assignment-hint">
              در صورت انتخاب تعمیرکار جدید، تخصیص قبلی پایان می‌یابد و در سوابق باقی می‌ماند.
            </p>
            <div id="faultAssignmentMessage" class="message"></div>
            <button class="btn btn-primary" type="button"
              id="faultAssignButton"
              onclick="assignTechnicianToFault(${Number(fault.id)})">
              ${activeAssignment ? "ثبت تغییر تعمیرکار" : "تخصیص تعمیرکار"}
            </button>
          </div>
        `;
  }

  content.innerHTML = `
        <section class="fault-detail-section">
          <h4>اطلاعات اصلی درخواست</h4>
          <div class="detail-grid">
            ${createFaultDetailItem("شماره درخواست", `#${fault.id}`)}
            ${createFaultDetailItem("نام جایگاه", fault.station)}
            ${createFaultDetailItem("شناسه جایگاه", fault.stationId)}
            ${createFaultDetailItem("نوع تجهیز", fault.equipment)}
            ${createFaultDetailItem("محل خرابی", fault.affectedArea || "مشخص نشده")}
            ${createFaultDetailItem("زمان ثبت", createdText)}
            ${createFaultDetailItem("وضعیت فعلی", fault.status)}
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

        <section class="fault-detail-section">
          <h4>تعمیرکار فعلی</h4>
          <div class="detail-grid">
            ${createFaultDetailItem("تعمیرکار تخصیص‌یافته", currentWorker)}
            ${createFaultDetailItem("تعداد سوابق تخصیص", formatNumber(assignmentsData.length))}
          </div>
        </section>

        <section class="fault-detail-section">
          <h4>تخصیص تعمیرکار</h4>
          ${assignmentFormHTML}
        </section>

        <section class="fault-detail-section">
          <h4>تاریخچه تغییر وضعیت</h4>
          ${historyHTML}
        </section>

        <section class="fault-detail-section">
          <h4>سوابق تخصیص تعمیرکار</h4>
          ${assignmentsHTML}
        </section>

        <section class="fault-detail-section">
          <h4>اقدامات تعمیراتی</h4>
          ${actionsHTML}
        </section>
      `;
}

// ثبت تخصیص تعمیرکار از داخل پنجره جزئیات درخواست
async function assignTechnicianToFault(faultId) {
  const technicianSelect = document.getElementById("faultTechnicianSelect");
  const notesInput = document.getElementById("faultAssignmentNotes");
  const button = document.getElementById("faultAssignButton");
  const message = document.getElementById("faultAssignmentMessage");

  if (!technicianSelect || !button || !message) return;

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

    // به‌روزرسانی فهرست‌های اصلی و آمار مرتبط
    await loadFaults();

  } catch (error) {
    console.error("Technician assignment error:", error);
    message.textContent = error.message || "ثبت تخصیص ناموفق بود.";
    message.className = "message error";
    button.disabled = false;
    button.textContent = "تخصیص تعمیرکار";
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
    const priority = document.getElementById("priority").value;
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

    if (!priority) {
      alert("لطفاً اولویت خرابی را انتخاب کنید.");
      return;
    }

    const submitButton = document.getElementById("submitButton");
    submitButton.disabled = true;
    submitButton.textContent = "در حال ثبت...";

    try {
      const response = await fetch(`${API_URL}/faults`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          station_id: stationId,
          equipment_type: equipment,
          description: description,
          affected_area: affectedArea,
          priority: priority,
          is_safety_risk: safetyRisk
        })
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


// ---------------- مدیریت صفحات ----------------


// ---------------- مدیریت اعلان‌ها ----------------

// دریافت و نمایش اعلان‌ها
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
    // دریافت همه اعلان‌ها، چه خوانده‌شده و چه خوانده‌نشده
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

    // به‌روزرسانی آمار اعلان‌ها
    document.getElementById("notificationTotal").textContent =
      formatNumber(total);

    document.getElementById("notificationUnread").textContent =
      formatNumber(unread);

    document.getElementById("notificationRead").textContent =
      formatNumber(read);

    // به‌روزرسانی نشانگر کنار منوی اعلان‌ها
    const badge = document.getElementById("notification-badge");

    if (badge) {
      badge.textContent = formatNumber(unread);
      badge.style.display = unread > 0 ? "inline-flex" : "none";
    }

    // اگر اعلانی وجود نداشت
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



// نمایش فهرست اعلان‌ها
function renderNotifications(notifications) {
  const list = document.getElementById("notificationList");

  const typeLabels = {
    urgent_fault: "خرابی فوری",
    technician_assigned: "تخصیص تکنسین",
    fault_status_changed: "تغییر وضعیت خرابی",
    maintenance_record_created: "سرویس دوره‌ای"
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


async function markNotificationAsRead(notificationId) {
  try {
    const response = await fetch(
      `${API_URL}/notifications/${notificationId}/read`,
      {
        method: "PATCH"
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail || "علامت‌گذاری اعلان ناموفق بود."
      );
    }

    // دریافت مجدد اعلان‌ها و به‌روزرسانی آمار
    await loadNotifications();

    const message = document.getElementById(
      "notificationPageMessage"
    );

    if (message) {
      message.textContent = "اعلان با موفقیت خوانده شد.";
      message.className = "message success";
    }

  } catch (error) {
    console.error("Mark notification as read error:", error);

    const message = document.getElementById(
      "notificationPageMessage"
    );

    if (message) {
      message.textContent =
        error.message || "خطا در خوانده‌شده کردن اعلان.";
      message.className = "message error";
    }
  }
}


let managedStations = [];
let editingStationId = null;



// خوانده‌شده کردن یک اعلان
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

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail || "خوانده‌شده کردن اعلان‌ها ناموفق بود."
      );
    }

    await loadNotifications();

    const message = document.getElementById(
      "notificationPageMessage"
    );

    if (message) {
      message.textContent = "همه اعلان‌ها با موفقیت خوانده شدند.";
      message.className = "message success";
    }

  } catch (error) {
    console.error("Mark all notifications as read error:", error);

    const message = document.getElementById(
      "notificationPageMessage"
    );

    if (message) {
      message.textContent =
        error.message || "خطا در خوانده‌شده کردن اعلان‌ها.";
      message.className = "message error";
    }
  }
}


// خوانده‌شده کردن همه اعلان‌ها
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
    <tr><td colspan="7" class="empty-state">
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
      data.total ?? managedStations.length;

    renderManagedStations();
    showStationMessage("اطلاعات جایگاه‌ها با موفقیت دریافت شد.", "success");

  } catch (error) {
    console.error("Station management loading error:", error);

    list.innerHTML = `
      <tr><td colspan="7" class="empty-state">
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

  document.getElementById("stationVisible").textContent = filtered.length;

  const list = document.getElementById("stationList");

  if (!filtered.length) {
    list.innerHTML = `
      <tr><td colspan="7" class="empty-state">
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
      <td>${escapeHTML(station.verification_status || "—")}</td>
      <td>
        <div class="station-actions">
          <button class="action" type="button"
            onclick="showStationDetails('${escapeHTML(station.station_id)}')">
            جزئیات
          </button>
          <button class="action" type="button"
            onclick="editStation('${escapeHTML(station.station_id)}')">
            ویرایش
          </button>
          <button class="action danger-action" type="button"
            onclick="deleteStation('${escapeHTML(station.station_id)}')">
            حذف
          </button>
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

  content.textContent = "در حال دریافت جزئیات...";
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
    content.textContent =
      error.message || "دریافت جزئیات جایگاه ناموفق بود.";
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

// نمایش اعداد با قالب فارسی
function formatNumber(value) {
  return Number(value || 0).toLocaleString("fa-IR");
}

// ساخت نوار نمودار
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

// نمودار وضعیت درخواست‌ها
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

// نمودار اولویت درخواست‌ها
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
// دریافت و نمایش نمودار روند خرابی‌ها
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

    message.className = "report-status";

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


// دریافت و نمایش گزارش خرابی بر اساس نوع تجهیز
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

    // محاسبه بیشترین تعداد خرابی برای نمودار
    const maxValue = Math.max(
      ...data.data.map(item => Number(item.total_faults || 0)),
      1
    );

    // ساخت نمودار
    chart.innerHTML = data.data.map(item =>
      createReportBar(
        item.equipment_type,
        item.total_faults,
        maxValue
      )
    ).join("");

    // ساخت جدول اطلاعات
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

    message.className = "report-status";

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


// جدول گزارش جایگاه‌ها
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

// جدول گزارش تعمیرکاران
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

// دریافت هم‌زمان هر سه گزارش از API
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

    // آمار کلی
    document.getElementById("reportTotalFaults").textContent =
      formatNumber(summary.faults.total_faults);

    document.getElementById("reportUrgentFaults").textContent =
      formatNumber(summary.faults.urgent_faults);

    document.getElementById("reportTotalStations").textContent =
      formatNumber(summary.stations.total_stations);

    document.getElementById("reportActiveTechnicians").textContent =
      formatNumber(summary.technicians.active_technicians);

    // نمودارها
    renderStatusChart(summary.faults);
    renderPriorityChart(summary.faults);

    // به‌روزرسانی نمودار روند خرابی‌ها
    await loadFaultTrend();
    await loadEquipmentReport();

    // جدول‌ها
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
      <td><strong>#${escapeHTML(t.id)}</strong></td>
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
  content.textContent = "در حال دریافت جزئیات...";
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
    content.textContent = error.message || "دریافت جزئیات تعمیرکار ناموفق بود.";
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


// فعال‌سازی مجدد تعمیرکار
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
            <div class="worker-avatar">👨🏻‍🔧</div>

            <div>
              <strong>${escapeHTML(technician.full_name || "بدون نام")}</strong>
              <br>
              <span style="color:#888">
                ${escapeHTML(technician.specialty || "تخصص ثبت نشده")}
              </span>
            </div>
          </div>

          <div style="text-align:left">
            <span class="${statusClass}">
              ● ${statusText}
            </span>

            ${isActive && activeAssignments > 0
          ? `<div style="font-size:10px;color:#888;margin-top:5px">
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

// جلوگیری از ورود کد HTML ناخواسته در اطلاعات دریافتی
function escapeMaintenanceHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[char]);
}

// دریافت برنامه‌های سرویس از API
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

// نمایش برنامه‌ها و آمار آن‌ها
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
    maintenancePlans.length;

  document.getElementById("maintenanceOverdue").textContent = overdue;
  document.getElementById("maintenanceDueToday").textContent = dueToday;
  document.getElementById("maintenanceUpcoming").textContent = upcoming;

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
        <td>${plan.id}</td>
        <td>${escapeMaintenanceHTML(plan.station_name)}</td>
        <td>${escapeMaintenanceHTML(plan.equipment_type)}</td>
        <td>${plan.interval_days}</td>
        <td>${escapeMaintenanceHTML(plan.last_service_date || "ثبت نشده")}</td>
        <td>${escapeMaintenanceHTML(plan.next_service_date)}</td>
        <td>
          <span class="status ${statusClass}">
            ${escapeMaintenanceHTML(status)}
          </span>
        </td>
        <td>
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
            <button class="action" type="button"
              onclick="deactivateMaintenancePlan(${plan.id})">
              غیرفعال‌سازی
            </button>
          ` : ""}
        </td>
      </tr>
    `;
  }).join("");
}

// فیلتر زنده برنامه‌های سرویس
document.getElementById("maintenanceSearch")
  ?.addEventListener("input", renderMaintenancePlans);

document.getElementById("maintenanceStatusFilter")
  ?.addEventListener("change", renderMaintenancePlans);

// ==========================================
// غیرفعال‌سازی برنامه سرویس
// ==========================================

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

// باز کردن فرم ثبت سرویس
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

  // دریافت تعمیرکاران فعال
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


// بستن فرم ثبت سرویس
function closeMaintenanceRecordForm() {
  document.getElementById(
    "maintenanceRecordFormContainer"
  ).style.display = "none";

  document.getElementById("maintenanceRecordForm").reset();

  document.getElementById(
    "maintenanceRecordFormMessage"
  ).textContent = "";
}

// ثبت سرویس جدید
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

      // به‌روزرسانی سوابق و فهرست برنامه‌ها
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

// نمایش جزئیات برنامه سرویس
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
          <strong>${escapeMaintenanceHTML(plan.id)}</strong>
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
          <strong>${escapeMaintenanceHTML(plan.interval_days)} روز</strong>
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


// بستن پنجره جزئیات
function closeMaintenanceDetailsModal() {
  document.getElementById("maintenanceDetailsModal")
    .classList.remove("show");
}

// ---------------- اجرای اولیه سامانه ----------------

render();
loadStations();
loadFaults();
loadDashboardTechnicians();
loadNotifications();