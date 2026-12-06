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

        requests = data.faults.map(fault => ({
          id: fault.id,
          station: fault.station_name || fault.station_id,
          stationId: fault.station_id,
          equipment: fault.equipment_type,
          priority: fault.priority || "عادی",
          priorityReason: fault.priority_reason || "دلیل اولویت ثبت نشده است.",
          description: fault.description,
          status: translateStatus(fault.status),
          statusCode: fault.status,
          worker: "تعیین نشده"
        }));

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

    // نمایش درخواست‌ها و آمار پیشخوان
    function render() {
      const filter = document.getElementById("filter").value;
      const search = document.getElementById("search").value.trim();

      let data = requests.filter(r =>
        (filter === "all" || r.priority === filter) &&
        (
          String(r.station || "").includes(search) ||
          String(r.equipment || "").includes(search)
        )
      );

      const order = {
        "فوری": 0,
        "متوسط": 1,
        "عادی": 2
      };

      data.sort((a, b) =>
        (order[a.priority] ?? 3) - (order[b.priority] ?? 3)
      );

      if (data.length === 0) {
        document.getElementById("requestList").innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          درخواستی برای نمایش وجود ندارد.
        </td>
      </tr>
    `;
      } else {
        document.getElementById("requestList").innerHTML =
          data.map(r => `
        <tr>
          <td>#${r.id}</td>
          <td><strong>${escapeHTML(r.station)}</strong></td>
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

            <button class="action" onclick="showHistory(${r.id})">
              تاریخچه
            </button>
          </td>
        </tr>
      `).join("");
      }

      document.getElementById("total").innerText = requests.length;

      document.getElementById("urgent").innerText =
        requests.filter(r =>
          r.priority === "فوری" && r.statusCode !== "COMPLETED"
        ).length;

      document.getElementById("working").innerText =
        requests.filter(r => r.statusCode === "IN_PROGRESS").length;

      document.getElementById("completed").innerText =
        requests.filter(r => r.statusCode === "COMPLETED").length;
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

    // ثبت درخواست جدید
    document.getElementById("requestForm").addEventListener(
      "submit",
      async function (event) {
        event.preventDefault();

        const stationId = document.getElementById("station").value;
        const equipment = document.getElementById("equipment").value.trim();
        const affectedArea = document.getElementById("affectedArea").value.trim();
        const description = document.getElementById("description").value.trim();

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
          const response = await fetch(`${API_URL}/faults`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              station_id: stationId,
              equipment_type: equipment,
              description: description,
              affected_area: affectedArea,
              is_safety_risk: document.getElementById("isSafetyRisk").checked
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
            "\nاولویت تشخیص‌داده‌شده: " + (result.priority || "نامشخص") +
            "\nدلیل تشخیص: " + (result.priority_reason || "ثبت نشده")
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

    document.getElementById("search").addEventListener("input", render);


    // ---------------- مدیریت صفحات ----------------

    let managedStations = [];
    let editingStationId = null;

    // نمایش صفحه انتخاب‌شده
    function showPage(page) {
      const dashboardPage = document.getElementById("dashboardPage");
      const stationsPage = document.getElementById("stationsPage");
      const reportsPage = document.getElementById("reportsPage");
      const techniciansPage = document.getElementById("techniciansPage");

      dashboardPage.classList.toggle(
        "page-hidden",
        !["dashboard", "faults"].includes(page)
      );

      stationsPage.classList.toggle("page-hidden", page !== "stations");
      reportsPage.classList.toggle("page-hidden", page !== "reports");
      techniciansPage.classList.toggle("page-hidden", page !== "technicians");

      document.querySelectorAll(".nav-item[data-page]").forEach(item => {
        item.classList.toggle("active", item.dataset.page === page);
      });

      if (page === "stations") {
        loadStationsForManagement();
      } else if (page === "reports") {
        loadAllReports();
      } else if (page === "technicians") {
        loadTechnicians();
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

    // ---------------- اجرای اولیه سامانه ----------------

    render();
    loadStations();
    loadFaults();
    loadDashboardTechnicians();
