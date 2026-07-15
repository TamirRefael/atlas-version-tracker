import { api, downloadExport } from "./api.js";
import { $, ClientTable } from "./dom.js";
import { escapeHtml, formatDate, israelDateISO, statusBadge } from "./formatters.js";
import { createPageState } from "./state.js";
import { authState, toast } from "./ui.js";

export const initHistory = async () => {
  let history = await api("/api/history");
  let filteredHistory = [];
  const table = new ClientTable("#history-table", (item) => `
    <tr>
      <td>${escapeHtml(formatDate(item.checked_at))}</td>
      <td>${escapeHtml(item.process_name || "בדיקה ידנית")}</td>
      <td class="system-cell"><strong>${escapeHtml(item.system_name)}</strong><small>${escapeHtml(item.subsystem_name)}</small></td>
      <td>${escapeHtml(item.pod_name || "—")}</td>
      <td>${escapeHtml(item.previous_version || "—")}</td>
      <td><strong>${escapeHtml(item.new_version || "—")}</strong></td>
      <td>${item.is_changed ? '<span class="change changed">השתנה</span>' : '<span class="change unchanged">ללא שינוי</span>'}</td>
      <td>${statusBadge(item.status)}</td>
    </tr>`, 20);
  const filter = () => {
    const query = $("#history-search").value.trim().toLowerCase();
    const status = $("#history-status").value;
    const change = $("#history-change").value;
    const dateFrom = $("#history-date-from").value;
    const dateTo = $("#history-date-to").value;
    filteredHistory = history.filter((item) => {
      const itemDate = israelDateISO(item.checked_at);
      return `${item.system_name} ${item.subsystem_name} ${item.pod_name || ""} ${item.process_name} ${item.previous_version} ${item.new_version}`.toLowerCase().includes(query)
        && (!status || item.status === status)
        && (!change || String(item.is_changed) === change)
        && (!dateFrom || (itemDate && itemDate >= dateFrom))
        && (!dateTo || (itemDate && itemDate <= dateTo));
    });
    table.setRows(filteredHistory);
  };
  const pageState = createPageState("history");
  const saveFilters = () => pageState.set("filters", {
    search: $("#history-search").value,
    status: $("#history-status").value,
    change: $("#history-change").value,
    dateFrom: $("#history-date-from").value,
    dateTo: $("#history-date-to").value,
  });
  const restoreSelect = (selector, value) => {
    const element = $(selector);
    if ([...element.options].some((option) => option.value === value)) element.value = value;
  };
  const savedFilters = pageState.get("filters");
  if (savedFilters) {
    if (typeof savedFilters.search === "string") $("#history-search").value = savedFilters.search;
    if (typeof savedFilters.status === "string") restoreSelect("#history-status", savedFilters.status);
    if (typeof savedFilters.change === "string") restoreSelect("#history-change", savedFilters.change);
    if (typeof savedFilters.dateFrom === "string") $("#history-date-from").value = savedFilters.dateFrom;
    if (typeof savedFilters.dateTo === "string") $("#history-date-to").value = savedFilters.dateTo;
  }
  table.restoreState(pageState.get("table"));
  table.onStateChange = () => pageState.set("table", table.getState());
  [
    "#history-search",
    "#history-status",
    "#history-change",
    "#history-date-from",
    "#history-date-to",
  ].forEach((selector) => $(selector).addEventListener("input", () => {
    saveFilters();
    filter();
  }));
  $("#export-history-excel").addEventListener("click", () =>
    downloadExport(
      "/api/export/history/excel",
      filteredHistory,
      "atlas_history.xlsx"
    ).catch((error) => toast(error.message, "error"))
  );
  $("#export-history-pdf").addEventListener("click", () =>
    downloadExport(
      "/api/export/history/pdf",
      filteredHistory,
      "atlas_history.pdf"
    ).catch((error) => toast(error.message, "error"))
  );

  // Admin-only: delete history within a date range, optionally for a single
  // system. The button and dialog are only rendered for admins.
  const deleteButton = $("#delete-history");
  if (authState.isAdmin && deleteButton) {
    const dialog = $("#delete-history-dialog");
    const deleteForm = $("#delete-history-form");
    const deleteError = $("#delete-history-error");
    const systemSelect = $("#delete-history-system");
    const setDeleteError = (message = "") => {
      deleteError.textContent = message;
      deleteError.hidden = !message;
    };
    let systemsLoaded = false;
    const loadSystems = async () => {
      if (systemsLoaded) return;
      const systems = await api("/api/systems");
      systems.forEach((system) => {
        const option = document.createElement("option");
        option.value = String(system.id);
        option.textContent = system.subsystem_name
          ? `${system.system_name} — ${system.subsystem_name}`
          : system.system_name;
        systemSelect.append(option);
      });
      systemsLoaded = true;
    };
    deleteButton.addEventListener("click", async () => {
      setDeleteError();
      deleteForm.reset();
      try {
        await loadSystems();
      } catch (error) {
        toast(error.message, "error");
        return;
      }
      dialog.showModal();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target.closest(".modal-close")) dialog.close();
    });
    deleteForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      setDeleteError();
      const fromDate = $("#delete-history-from").value;
      const toDate = $("#delete-history-to").value;
      if (!fromDate || !toDate) {
        setDeleteError("יש לבחור תאריך התחלה ותאריך סיום");
        return;
      }
      if (fromDate > toDate) {
        setDeleteError("תאריך ההתחלה חייב להיות לפני תאריך הסיום");
        return;
      }
      try {
        const result = await api("/api/history", {
          method: "DELETE",
          body: {
            from_date: fromDate,
            to_date: toDate,
            system_id: systemSelect.value || null,
          },
        });
        dialog.close();
        history = await api("/api/history");
        filter();
        toast(`נמחקו ${result?.deleted ?? 0} רשומות היסטוריה`, "success");
      } catch (error) {
        setDeleteError(error.message);
      }
    });
  }

  filter();
};
