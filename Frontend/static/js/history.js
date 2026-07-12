import { api, downloadExport } from "./api.js";
import { $, ClientTable } from "./dom.js";
import { escapeHtml, formatDate, statusBadge } from "./formatters.js";
import { createPageState } from "./state.js";
import { toast } from "./ui.js";

export const initHistory = async () => {
  const history = await api("/api/history");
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
    filteredHistory = history.filter((item) =>
      `${item.system_name} ${item.subsystem_name} ${item.pod_name || ""} ${item.process_name} ${item.previous_version} ${item.new_version}`.toLowerCase().includes(query)
      && (!status || item.status === status)
      && (!change || String(item.is_changed) === change)
    );
    table.setRows(filteredHistory);
  };
  const pageState = createPageState("history");
  const saveFilters = () => pageState.set("filters", {
    search: $("#history-search").value,
    status: $("#history-status").value,
    change: $("#history-change").value,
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
  }
  table.restoreState(pageState.get("table"));
  table.onStateChange = () => pageState.set("table", table.getState());
  ["#history-search", "#history-status", "#history-change"].forEach((selector) => $(selector).addEventListener("input", () => {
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
  filter();
};
