import { api, downloadExport } from "./api.js";
import { $, $$, ClientTable } from "./dom.js";
import { escapeHtml, formatDate, isOpenShiftSystem } from "./formatters.js";
import {
  ensureIdle,
  registerRunPage,
  startTrackedRun,
} from "./run-tracker.js";
import { createPageState } from "./state.js";
import { toast } from "./ui.js";

export const initVersionComparison = async () => {
  let systems = [];
  let processes = [];
  let systemRows = [];
  let processRows = [];
  let comparisonRows = [];
  const expandedRows = new Set();
  const selectedSystemIds = new Set();
  const selectedPodsBySystem = new Map();
  const selectedProcessIds = new Set();
  const pageState = createPageState("version-comparison");
  const saveSelection = () => pageState.set("selection", {
    systemIds: [...selectedSystemIds],
    podsBySystem: Object.fromEntries(
      [...selectedPodsBySystem].map(([systemId, names]) => [String(systemId), [...names]])
    ),
    processIds: [...selectedProcessIds],
  });
  const saveExpanded = () => pageState.set("expandedPods", [...expandedRows]);
  const mode = () => $("#comparison-mode").value;
  const selectedDate = () => $("#comparison-date").value;
  const getSystem = (systemId) => systems.find((item) => item.id === Number(systemId));
  const isPodSelected = (systemId, name) => (selectedPodsBySystem.get(Number(systemId)) || new Set()).has(name);
  const podNamesForSystem = (system) => (system.pod_results || []).map((pod) => pod.name);
  const comparisonChangeLabel = (change) => ({
    no_change: "ללא שינוי",
    changed: "השתנה",
    missing_historical: "חסרה בדיקה היסטורית",
    missing_current: "חסרה גרסה נוכחית"
  })[change] || change || "";
  const syncSystemSelection = () => {
    $$(".comparison-system-checkbox").forEach((input) => {
      input.checked = selectedSystemIds.has(Number(input.dataset.systemId));
      input.indeterminate = false;
    });
    $$(".comparison-parent-checkbox").forEach((input) => {
      const system = getSystem(input.dataset.systemId);
      const total = podNamesForSystem(system || {}).length;
      const checked = (selectedPodsBySystem.get(Number(input.dataset.systemId)) || new Set()).size;
      input.checked = total > 0 && checked === total;
      input.indeterminate = checked > 0 && checked < total;
    });
    $$(".comparison-pod-checkbox").forEach((input) => {
      input.checked = isPodSelected(input.dataset.systemId, input.value);
    });
  };
  const syncProcessSelection = () => {
    $$(".comparison-process-checkbox").forEach((input) => {
      input.checked = selectedProcessIds.has(Number(input.value));
    });
    const visibleIds = processRows.map((item) => item.id);
    const checked = visibleIds.filter((id) => selectedProcessIds.has(id)).length;
    const all = $("#comparison-select-visible-processes");
    all.checked = visibleIds.length > 0 && checked === visibleIds.length;
    all.indeterminate = checked > 0 && checked < visibleIds.length;
  };
  const updateSummary = () => {
    saveSelection();
    if (mode() === "processes") {
      $("#comparison-selection-summary").textContent = selectedProcessIds.size
        ? `${selectedProcessIds.size} תהליכים נבחרו`
        : "לא נבחרו תהליכים";
      return;
    }
    const podCount = [...selectedPodsBySystem.values()].reduce((total, names) => total + names.size, 0);
    const parts = [];
    if (selectedSystemIds.size) parts.push(`${selectedSystemIds.size} מערכות`);
    if (podCount) parts.push(`${podCount} פודים`);
    $("#comparison-selection-summary").textContent = parts.length
      ? `${parts.join(" + ")} נבחרו`
      : "לא נבחרו מערכות או פודים";
  };
  const systemsTable = new ClientTable("#comparison-systems-table", (item) => {
    const pods = isOpenShiftSystem(item) ? (item.visible_pod_results ?? item.pod_results ?? []) : [];
    const hasPods = pods.length > 0;
    const expanded = hasPods && expandedRows.has(item.id);
    const podRows = pods.map((pod) => `
      <tr>
        <td><input class="comparison-pod-checkbox atlas-checkbox" type="checkbox" data-system-id="${escapeHtml(item.id)}" value="${escapeHtml(pod.name)}" aria-label="בחר Pod ${escapeHtml(pod.name)}" ${isPodSelected(item.id, pod.name) ? "checked" : ""}></td>
        <td><strong>${escapeHtml(pod.name)}</strong></td>
        <td><span class="tag">pod</span></td>
      </tr>`).join("");
    return `
    <tr>
      <td><input class="${hasPods ? "comparison-parent-checkbox" : "comparison-system-checkbox"} atlas-checkbox" type="checkbox" data-system-id="${escapeHtml(item.id)}" aria-label="בחר ${escapeHtml(item.system_name)}"></td>
      <td class="system-cell">
        <div class="system-name-line">
          <strong>${escapeHtml(item.system_name)}</strong>
          ${hasPods ? `
            <button
              class="pod-toggle pod-parent-toggle tag comparison-pod-toggle"
              type="button"
              data-id="${escapeHtml(item.id)}"
              aria-expanded="${expanded}"
              aria-label="${expanded ? "הסתרת" : "הצגת"} ${pods.length} פודים"
              title="${expanded ? "הסתרת פודים" : "הצגת פודים"}"
            >
              <span>${pods.length} פודים</span>
              <span class="pod-toggle-icon" aria-hidden="true">${expanded ? "▴" : "▾"}</span>
            </button>` : ""}
        </div>
      </td>
      <td>${escapeHtml(item.subsystem_name || "—")}</td>
    </tr>
    ${hasPods ? `
      <tr class="pod-details-row" ${expanded ? "" : "hidden"}>
        <td colspan="3">
          <section class="pod-results" aria-label="פודים של ${escapeHtml(item.system_name)}">
            <div class="table-wrap pod-results-scroll">
              <table class="pod-results-table">
                <thead><tr><th>בחר</th><th>שם Pod</th><th>סוג</th></tr></thead>
                <tbody>${podRows}</tbody>
              </table>
            </div>
          </section>
        </td>
      </tr>` : ""}`;
  }, 8, () => syncSystemSelection());
  const processesTable = new ClientTable("#comparison-processes-table", (item) => `
    <tr>
      <td><input class="comparison-process-checkbox atlas-checkbox" type="checkbox" value="${escapeHtml(item.id)}" aria-label="בחר תהליך ${escapeHtml(item.process_name)}"></td>
      <td><strong>${escapeHtml(item.process_name)}</strong></td>
      <td><div class="tags">${(item.linked_system_labels || item.systems.map((system) => system.system_name)).slice(0, 6).map((label) => `<span class="tag">${escapeHtml(label)}</span>`).join("")}</div></td>
    </tr>`, 8, () => syncProcessSelection());
  const resultsTable = new ClientTable("#comparison-results-table", (item) => `
    <tr>
      <td><strong>${escapeHtml(item.system_name)}</strong></td>
      <td>${escapeHtml(item.subsystem_name || "—")}</td>
      <td>${escapeHtml(item.pod_name || "—")}</td>
      <td><strong>${escapeHtml(item.current_version || "—")}</strong></td>
      <td class="comparison-datetime-column">${escapeHtml(formatDate(item.current_checked_at))}</td>
      <td><strong>${escapeHtml(item.historical_version || "—")}</strong></td>
      <td class="comparison-datetime-column">${escapeHtml(formatDate(item.historical_checked_at))}</td>
      <td class="comparison-date-column">${escapeHtml(item.selected_date || "")}</td>
      <td>${escapeHtml(comparisonChangeLabel(item.change))}</td>
      <td class="comparison-details-column">${escapeHtml(item.details || "")}</td>
    </tr>`, 10);
  const updateFallbackNotice = () => {
    const notice = $("#comparison-fallback-notice");
    if (!notice) return;
    const rowsWithFallback = comparisonRows.filter((item) =>
      ["previous", "none"].includes(item.historical_match)
    );
    if (!comparisonRows.length || !rowsWithFallback.length) {
      notice.hidden = true;
      notice.textContent = "";
      return;
    }
    notice.hidden = false;
    notice.textContent = rowsWithFallback.length === comparisonRows.length
      ? "לא נמצאו בדיקות בתאריך שנבחר. מוצגות הבדיקות האחרונות הקרובות ביותר לפני התאריך שנבחר, אם קיימות."
      : "חלק מהמערכות לא נבדקו בתאריך שנבחר. מוצגת עבורן הבדיקה האחרונה הקרובה ביותר לפני התאריך שנבחר.";
  };
  const applyFilter = () => {
    const query = $("#comparison-search").value.trim().toLowerCase();
    systemRows = systems.filter((item) => {
      const pods = item.pod_results || [];
      const direct = `${item.system_name} ${item.subsystem_name} ${item.latest_version || ""}`.toLowerCase().includes(query);
      const matchingPods = pods.filter((pod) => `${pod.name} ${pod.version || ""}`.toLowerCase().includes(query));
      item.visible_pod_results = query && !direct ? matchingPods : pods;
      return !query || direct || matchingPods.length;
    });
    processRows = processes.filter((item) =>
      `${item.process_name} ${(item.linked_system_labels || []).join(" ")}`.toLowerCase().includes(query)
    );
    systemsTable.setRows(systemRows);
    processesTable.setRows(processRows);
    $("#comparison-systems-count").textContent = `${systemRows.length} מערכות`;
    $("#comparison-processes-count").textContent = `${processRows.length} תהליכים`;
    updateSummary();
  };
  const payload = () => {
    if (mode() === "processes") {
      return {
        mode: "processes",
        selectedDate: selectedDate(),
        processIds: [...selectedProcessIds]
      };
    }
    const podSelections = {};
    selectedPodsBySystem.forEach((names, systemId) => {
      if (names.size) podSelections[String(systemId)] = [...names];
    });
    return {
      mode: "systems",
      selectedDate: selectedDate(),
      system_ids: [...selectedSystemIds, ...selectedPodsBySystem.keys()]
        .filter((value, index, values) => values.indexOf(value) === index),
      ...(Object.keys(podSelections).length ? { pod_selections: podSelections } : {})
    };
  };
  const setMode = () => {
    const processMode = mode() === "processes";
    $("#comparison-systems-panel").hidden = processMode;
    $("#comparison-processes-panel").hidden = !processMode;
    updateSummary();
  };
  const showComparisonRows = (rows) => {
    comparisonRows = rows;
    pageState.set("comparisonRows", comparisonRows);
    resultsTable.setRows(comparisonRows);
    updateFallbackNotice();
    $("#comparison-result-count").textContent = `${comparisonRows.length} תוצאות`;
  };
  const setComparisonProgress = (completed, total, currentSystem = "", percent = null) => {
    // The tracker passes a pod-weighted percent; fall back to the plain
    // system ratio when it is absent (e.g. state saved by an older run).
    if (percent === null || percent === undefined) {
      percent = total ? Math.round((completed / total) * 100) : 0;
    }
    $("#comparison-progress-count").textContent = `${completed} / ${total}`;
    $("#comparison-progress-percent").textContent = `${percent}%`;
    $("#comparison-progress-bar").style.width = `${percent}%`;
    $("#comparison-progress .progress-track")
      .setAttribute("aria-valuenow", String(percent));
    $("#comparison-progress-status-text").textContent = currentSystem
      ? `בודק כעת: ${currentSystem}`
      : "מכין את ההשוואה…";
  };
  const setComparisonBusy = (busy) => {
    $("#run-comparison").disabled = busy;
    $("#import-comparison-excel").disabled = busy;
  };
  registerRunPage(["comparison", "comparison_import"], {
    onAttach: (state) => {
      $("#comparison-progress").hidden = false;
      setComparisonProgress(
        state.completed || 0,
        state.total || 0,
        state.statusText || "",
        state.percent || 0
      );
      setComparisonBusy(true);
    },
    onProgress: (completed, total, label, percent) =>
      setComparisonProgress(completed, total, label, percent),
    onRows: (rows) => showComparisonRows(rows),
    onFinish: () => {
      $("#comparison-progress").hidden = true;
      setComparisonBusy(false);
    },
  });

  [systems, processes] = await Promise.all([api("/api/systems"), api("/api/processes")]);

  // Restore saved UI state, dropping references to systems/pods/processes
  // that no longer exist. Restoring only re-renders locally — it never calls
  // the comparison API.
  const savedSearch = pageState.get("search");
  if (typeof savedSearch === "string") $("#comparison-search").value = savedSearch;
  const savedDate = pageState.get("date");
  if (typeof savedDate === "string") $("#comparison-date").value = savedDate;
  const savedMode = pageState.get("mode");
  if (["systems", "processes"].includes(savedMode)) $("#comparison-mode").value = savedMode;
  const savedSelection = pageState.get("selection");
  if (savedSelection) {
    (savedSelection.systemIds || []).forEach((systemId) => {
      const system = getSystem(systemId);
      if (system && !isOpenShiftSystem(system)) selectedSystemIds.add(system.id);
    });
    Object.entries(savedSelection.podsBySystem || {}).forEach(([systemId, names]) => {
      const system = getSystem(systemId);
      if (!system || !Array.isArray(names)) return;
      const existingPods = new Set(podNamesForSystem(system));
      const validNames = names.filter((name) => existingPods.has(name));
      if (validNames.length) selectedPodsBySystem.set(system.id, new Set(validNames));
    });
    (savedSelection.processIds || []).forEach((processId) => {
      if (processes.some((item) => item.id === processId)) selectedProcessIds.add(processId);
    });
  }
  const savedExpanded = pageState.get("expandedPods");
  if (Array.isArray(savedExpanded)) {
    savedExpanded.forEach((systemId) => {
      if (getSystem(systemId)) expandedRows.add(systemId);
    });
  }
  systemsTable.restoreState(pageState.get("systemsTable"));
  systemsTable.onStateChange = () => pageState.set("systemsTable", systemsTable.getState());
  processesTable.restoreState(pageState.get("processesTable"));
  processesTable.onStateChange = () => pageState.set("processesTable", processesTable.getState());
  resultsTable.restoreState(pageState.get("resultsTable"));
  resultsTable.onStateChange = () => pageState.set("resultsTable", resultsTable.getState());

  applyFilter();
  setMode();
  const savedRows = pageState.get("comparisonRows");
  if (Array.isArray(savedRows) && savedRows.length) showComparisonRows(savedRows);

  $("#comparison-mode").addEventListener("change", () => {
    pageState.set("mode", mode());
    setMode();
  });
  $("#comparison-date").addEventListener("change", () => {
    pageState.set("date", selectedDate());
  });
  $("#comparison-search").addEventListener("input", () => {
    pageState.set("search", $("#comparison-search").value);
    applyFilter();
  });
  $("#comparison-select-all").addEventListener("click", () => {
    if (mode() === "processes") {
      processRows.forEach((item) => selectedProcessIds.add(item.id));
      syncProcessSelection();
    } else {
      systemRows.forEach((system) => {
        if (isOpenShiftSystem(system)) selectedPodsBySystem.set(system.id, new Set(podNamesForSystem(system)));
        else selectedSystemIds.add(system.id);
      });
      syncSystemSelection();
    }
    updateSummary();
  });
  $("#comparison-clear-selection").addEventListener("click", () => {
    selectedSystemIds.clear();
    selectedPodsBySystem.clear();
    selectedProcessIds.clear();
    syncSystemSelection();
    syncProcessSelection();
    updateSummary();
  });
  $("#comparison-select-visible-processes").addEventListener("change", (event) => {
    processRows.forEach((process) => {
      if (event.target.checked) selectedProcessIds.add(process.id);
      else selectedProcessIds.delete(process.id);
    });
    syncProcessSelection();
    updateSummary();
  });
  $("#comparison-systems-table").addEventListener("change", (event) => {
    const systemCheckbox = event.target.closest(".comparison-system-checkbox");
    if (systemCheckbox) {
      const id = Number(systemCheckbox.dataset.systemId);
      if (systemCheckbox.checked) selectedSystemIds.add(id);
      else selectedSystemIds.delete(id);
    }
    const parentCheckbox = event.target.closest(".comparison-parent-checkbox");
    if (parentCheckbox) {
      const system = getSystem(parentCheckbox.dataset.systemId);
      if (parentCheckbox.checked && system) selectedPodsBySystem.set(system.id, new Set(podNamesForSystem(system)));
      else selectedPodsBySystem.delete(Number(parentCheckbox.dataset.systemId));
    }
    const podCheckbox = event.target.closest(".comparison-pod-checkbox");
    if (podCheckbox) {
      const id = Number(podCheckbox.dataset.systemId);
      const names = new Set(selectedPodsBySystem.get(id) || []);
      if (podCheckbox.checked) names.add(podCheckbox.value);
      else names.delete(podCheckbox.value);
      if (names.size) selectedPodsBySystem.set(id, names);
      else selectedPodsBySystem.delete(id);
    }
    syncSystemSelection();
    updateSummary();
  });
  $("#comparison-systems-table").addEventListener("click", (event) => {
    const toggle = event.target.closest(".comparison-pod-toggle");
    if (!toggle) return;
    const id = Number(toggle.dataset.id);
    if (expandedRows.has(id)) expandedRows.delete(id);
    else expandedRows.add(id);
    saveExpanded();
    systemsTable.draw();
  });
  $("#comparison-processes-table").addEventListener("change", (event) => {
    const checkbox = event.target.closest(".comparison-process-checkbox");
    if (!checkbox) return;
    const id = Number(checkbox.value);
    if (checkbox.checked) selectedProcessIds.add(id);
    else selectedProcessIds.delete(id);
    syncProcessSelection();
    updateSummary();
  });
  $("#run-comparison").addEventListener("click", async () => {
    if (!selectedDate()) {
      toast("יש לבחור תאריך להשוואה", "error");
      return;
    }
    if (!ensureIdle()) return;
    setComparisonBusy(true);
    let started = null;
    try {
      started = await api("/api/version-comparison/runs", {
        method: "POST",
        body: payload()
      });
      toast("הבדיקה התחילה", "success");
      // The shared tracker replaces the old full-page spinner: it drives the
      // checks one by one, shows a real progress bar and keeps going after
      // navigation or refresh.
      startTrackedRun({
        runId: started.run_id,
        kind: "comparison",
        total: started.total,
        systems: started.systems,
        sourcePage: "version_comparison",
        sourcePath: "/version-comparison",
      });
    } catch (error) {
      toast(error.message, "error");
    } finally {
      if (!started) setComparisonBusy(false);
    }
  });
  const excelInput = $("#comparison-excel-file");
  $("#import-comparison-excel").addEventListener("click", () => {
    excelInput.value = "";
    excelInput.click();
  });
  excelInput.addEventListener("change", async () => {
    const file = excelInput.files[0];
    if (!file) return;
    if (!ensureIdle()) return;
    const formData = new FormData();
    formData.append("file", file);
    setComparisonBusy(true);
    let started = null;
    try {
      const response = await fetch("/api/version-comparison/import/runs", {
        method: "POST",
        body: formData
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "ייבוא קובץ ה-Excel נכשל");
      }
      const data = await response.json();
      if (!data.run_id) {
        // No imported row matches a checkable system — the comparison was
        // computed immediately and no check run was started.
        showComparisonRows(data.rows || []);
        toast("קובץ הגרסאות יובא וההשוואה הושלמה", "success");
        return;
      }
      started = data;
      toast("הבדיקה התחילה", "success");
      startTrackedRun({
        runId: started.run_id,
        kind: "comparison_import",
        total: started.total,
        systems: started.systems,
        sourcePage: "version_comparison",
        sourcePath: "/version-comparison",
      });
    } catch (error) {
      toast(error.message, "error");
    } finally {
      if (!started) setComparisonBusy(false);
    }
  });
  $("#export-comparison-excel").addEventListener("click", () =>
    downloadExport("/api/export/comparison/excel", comparisonRows, "atlas_version_comparison.xlsx")
      .catch((error) => toast(error.message, "error"))
  );
  $("#export-comparison-pdf").addEventListener("click", () =>
    downloadExport("/api/export/comparison/pdf", comparisonRows, "atlas_version_comparison.pdf")
      .catch((error) => toast(error.message, "error"))
  );
};
