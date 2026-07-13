import { api, downloadExport } from "./api.js";
import { $, $$, ClientTable } from "./dom.js";
import {
  buildVersionExportRows,
  escapeHtml,
  formatDate,
  isOpenShiftSystem,
  mergePodResults,
  statusBadge,
} from "./formatters.js";
import {
  createPodSelection,
  podDetailsRow,
  podToggleButton,
} from "./pod-selection.js";
import {
  ensureIdle,
  registerRunPage,
  startTrackedRun,
} from "./run-tracker.js";
import { PENDING_VERSION_CHECK_KEY, createPageState } from "./state.js";
import { toast } from "./ui.js";

export const initVersions = async () => {
  let systems = [];
  let processes = [];
  let rows = [];
  let checkInProgress = false;
  const expandedPodRows = new Set();
  const autoExpandedPodRows = new Set();
  const getSystem = (systemId) => systems.find((item) => item.id === Number(systemId));
  const selection = createPodSelection({ classPrefix: "version", getSystem });
  const selectedSystemIds = selection.systemIds;
  const selectedPodsBySystem = selection.podsBySystem;
  const pageState = createPageState("versions");
  const saveSelection = () => pageState.set("selection", selection.serialize());
  const saveExpanded = () => pageState.set("expandedPods", [...expandedPodRows]);
  const table = new ClientTable("#versions-table", (item) => {
    const podResults = isOpenShiftSystem(item)
      && Array.isArray(item.visible_pod_results ?? item.pod_results)
      ? (item.visible_pod_results ?? item.pod_results)
      : [];
    const hasPods = podResults.length > 0;
    const expanded = hasPods && (
      expandedPodRows.has(item.id)
      || autoExpandedPodRows.has(item.id)
    );
    const podRows = podResults.map((pod) => `
      <tr>
        <td><input class="version-pod-checkbox" type="checkbox" data-system-id="${escapeHtml(item.id)}" value="${escapeHtml(pod.name)}" aria-label="בחר Pod ${escapeHtml(pod.name)}" ${selection.isPodSelected(item.id, pod.name) ? "checked" : ""}></td>
        <td><strong>${escapeHtml(pod.name)}</strong></td>
        <td><span class="tag">pod</span></td>
        <td><strong>${escapeHtml(pod.version || "אין גרסה")}</strong></td>
        <td>${statusBadge(pod.status)}</td>
        <td class="pod-message">${escapeHtml(pod.message || "—")}</td>
      </tr>`).join("");
    return `
    <tr>
      <td>
        <input class="${hasPods ? "version-parent-checkbox" : "version-system-checkbox"}" type="checkbox" data-system-id="${escapeHtml(item.id)}" aria-label="בחר ${escapeHtml(item.system_name)}" ${selection.isSystemRowChecked(item) ? "checked" : ""}>
      </td>
      <td class="system-cell">
        <div class="system-name-line">
          <strong>${escapeHtml(item.system_name)}</strong>
          ${hasPods ? podToggleButton({
            classPrefix: "version",
            systemId: item.id,
            expanded,
            count: podResults.length,
          }) : ""}
        </div>
      </td>
      <td>${escapeHtml(item.subsystem_name || "—")}</td>
      <td><strong>${isOpenShiftSystem(item) ? "-" : escapeHtml(item.version || item.latest_version || "—")}</strong></td>
      <td>${statusBadge(item.status || item.last_status)}</td>
      <td>${item.is_changed ? '<span class="change changed">↕ השתנה</span>' : '<span class="change unchanged">ללא שינוי</span>'}</td>
      <td>${escapeHtml(formatDate(item.last_checked_at))}</td>
      <td><button class="button secondary small check-system-version" data-id="${escapeHtml(item.id)}" title="בדיקת גרסה למערכת זו">▷ בדיקת גרסה</button></td>
    </tr>
    ${hasPods ? podDetailsRow({
      colspan: 8,
      systemName: item.system_name,
      expanded,
      title: `פודים (${podResults.length})`,
      tableHead: `<tr>
        <th>בחר</th>
        <th>שם Pod</th>
        <th>סוג</th>
        <th>גרסה</th>
        <th>סטטוס</th>
        <th>פרטים / שגיאה</th>
      </tr>`,
      tableBody: podRows,
    }) : ""}`;
  }, 20, () => syncRenderedSelection());

  const selectedProcessId = () => Number($("#process-filter").value);
  const podNamesForSystem = selection.podNamesForSystem;
  const syncRenderedSelection = () => selection.syncRendered();
  const applySelectionPayload = (payload) => {
    selection.clear();
    (payload.system_ids || []).forEach((systemId) => {
      const system = getSystem(systemId);
      if (!system) return;
      if (!isOpenShiftSystem(system)) selectedSystemIds.add(system.id);
    });
    Object.entries(payload.pod_selections || {}).forEach(([systemId, names]) => {
      if (Array.isArray(names) && names.length) {
        selectedPodsBySystem.set(Number(systemId), new Set(names));
      }
    });
    updateSelection();
    applyFilters();
  };
  const currentScopePayload = () => {
    const processId = selectedProcessId();
    const podSelections = selection.podSelectionsPayload();
    return {
      ...(processId ? { process_id: processId } : {}),
      system_ids: selection.selectedIds(),
      ...(Object.keys(podSelections).length ? { pod_selections: podSelections } : {})
    };
  };
  const exportRows = () => {
    const hasSelection = (
      selectedSystemIds.size > 0
      || selectedPodsBySystem.size > 0
    );
    if (!hasSelection) return buildVersionExportRows(rows);
    const selectedRows = systems.flatMap((system) => {
      if (selectedSystemIds.has(system.id)) return [system];
      const selectedPods = selectedPodsBySystem.get(system.id);
      if (!selectedPods?.size) return [];
      return [{
        ...system,
        visible_pod_results: (system.pod_results || []).filter((pod) =>
          selectedPods.has(pod.name)
        )
      }];
    });
    return buildVersionExportRows(selectedRows);
  };
  const updateSelection = () => {
    const regularCount = selectedSystemIds.size;
    const podCount = selection.podCount();
    const parts = [];
    if (regularCount) parts.push(`${regularCount} מערכות`);
    if (podCount) parts.push(`${podCount} פודים`);
    $("#selection-summary").textContent = parts.length
      ? `${parts.join(" + ")} נבחרו לבדיקה`
      : "לא נבחרו מערכות או פודים";
    saveSelection();
  };
  const applyFilters = ({ resetPage = true } = {}) => {
    const query = $("#system-search").value.trim().toLowerCase();
    const process = processes.find((item) => item.id === selectedProcessId());
    const processSystemIds = new Set(process?.system_ids || []);
    const hasProcessScope = processSystemIds.size > 0;
    autoExpandedPodRows.clear();
    rows = systems.flatMap((item) => {
      const matchesProcess = !hasProcessScope || processSystemIds.has(item.id);
      const directText = `${item.system_name} ${item.subsystem_name} ${item.latest_version || ""}`
        .toLowerCase();
      const directMatch = !query || directText.includes(query);
      const allPods = item.pod_results || [];
      const matchingPods = allPods.filter((pod) =>
        `${pod.name} ${pod.version || ""} ${pod.status} ${pod.message || ""}`
          .toLowerCase()
          .includes(query)
      );
      const matchesSearch = directMatch || matchingPods.length > 0;
      const shouldShow = () => {
        return matchesProcess && matchesSearch;
      };
      if (!shouldShow()) return [];
      if (query && !directMatch && matchingPods.length) {
        autoExpandedPodRows.add(item.id);
      }
      return [{
        ...item,
        // The version column renders this value; sorting must use it too,
        // not the possibly-stale latest_version.
        display_version: item.version || item.latest_version || "",
        visible_pod_results: (
          query && !directMatch ? matchingPods : allPods
        )
      }];
    });
    table.setRows(rows, { resetPage });
    updateSelection();
  };
  const updateSystems = (results, podScope = null) => {
    const resultMap = new Map(results.map((item) => [item.id, item]));
    systems = systems.map((item) => {
      const incoming = resultMap.get(item.id);
      if (!incoming) return item;
      const scopedNames = podScope?.[String(item.id)];
      if (Array.isArray(scopedNames) && scopedNames.length) {
        // Pod-scoped check: the response holds only the checked pods — merge
        // into the full list. An unscoped check returns the complete fresh
        // list and may replace it outright.
        return {
          ...item,
          ...incoming,
          pod_results: mergePodResults(item.pod_results, incoming.pod_results),
        };
      }
      return { ...item, ...incoming };
    });
    // Keep the user's current page and sort while results stream in mid-run.
    applyFilters({ resetPage: false });
    const dates = systems.map((item) => item.last_checked_at).filter(Boolean).sort();
    $("#last-check").textContent = `בדיקה אחרונה: ${dates.length ? formatDate(dates.at(-1)) : "טרם בוצעה"}`;
  };
  const subsetPayload = (payload, systemIds) => ({
    ...(payload.process_id ? { process_id: payload.process_id } : {}),
    ...(payload.notes ? { notes: payload.notes } : {}),
    system_ids: systemIds,
    ...(payload.pod_selections ? {
      pod_selections: Object.fromEntries(
        Object.entries(payload.pod_selections)
          .filter(([systemId]) => systemIds.includes(Number(systemId)))
      )
    } : {})
  });
  const chooseCacheBehavior = (mode) => new Promise((resolve) => {
    const dialog = $("#cache-choice-dialog");
    const cachedButton = $("#use-cached-results");
    const freshButton = $("#run-fresh-check");
    const message = $("#cache-choice-message");
    let choice = null;
    if (mode === "partial") {
      message.textContent = "חלק מהמערכות נבדקו לאחרונה. האם להשתמש בתוצאות האחרונות עבורן ולבדוק רק את המערכות שלא נבדקו?";
      cachedButton.textContent = "השתמש בתוצאות אחרונות ובדוק רק חדשות";
      freshButton.textContent = "הרץ בדיקה חדשה לכולן";
    } else {
      message.textContent = "המערכות נבדקו לאחרונה. האם להשתמש בתוצאות האחרונות או להריץ בדיקה חדשה?";
      cachedButton.textContent = "השתמש בתוצאות האחרונות";
      freshButton.textContent = "הרץ בדיקה חדשה";
    }
    const cleanup = () => {
      cachedButton.removeEventListener("click", useCached);
      freshButton.removeEventListener("click", runFresh);
      dialog.removeEventListener("click", closeOnBackdrop);
      dialog.removeEventListener("cancel", cancelChoice);
    };
    const useCached = () => {
      choice = "cache";
      dialog.close();
    };
    const runFresh = () => {
      choice = "fresh";
      dialog.close();
    };
    const closeOnBackdrop = (event) => {
      if (event.target === dialog) dialog.close();
    };
    const cancelChoice = () => {
      choice = null;
    };
    dialog.addEventListener("close", () => {
      cleanup();
      resolve(choice);
    }, { once: true });
    cachedButton.addEventListener("click", useCached);
    freshButton.addEventListener("click", runFresh);
    dialog.addEventListener("click", closeOnBackdrop);
    dialog.addEventListener("cancel", cancelChoice);
    dialog.showModal();
  });
  const setProgress = (completed, total, currentSystem = "", percent = null) => {
    // The tracker passes a pod-weighted percent; fall back to the plain
    // system ratio when it is absent (e.g. state saved by an older run).
    if (percent === null || percent === undefined) {
      percent = total ? Math.round((completed / total) * 100) : 0;
    }
    $("#check-progress-count").textContent = `${completed} / ${total}`;
    $("#check-progress-percent").textContent = `${percent}%`;
    $("#check-progress-bar").style.width = `${percent}%`;
    $("#check-progress .progress-track")
      .setAttribute("aria-valuenow", String(percent));
    $("#check-current-system").textContent = currentSystem
      ? `בודק כעת: ${currentSystem}`
      : "מכין את הבדיקה…";
  };
  // Clears the check selection once a run is confirmed. Search, filters,
  // pagination, sort and expanded rows are intentionally left untouched.
  const resetSelectionAfterRunStart = (payload) => {
    selection.clear();
    updateSelection();
    syncRenderedSelection();
    if (payload.source_process_ids?.length) {
      // The run was launched from the Processes page — clear its saved
      // selection too, so it does not come back when navigating there.
      createPageState("processes").set("selection", []);
    }
  };
  const run = async (payload, { clearSelection = false } = {}) => {
    if (checkInProgress) {
      toast("בדיקת גרסאות כבר מתבצעת", "error");
      return;
    }
    if (!ensureIdle()) return;
    checkInProgress = true;
    $("#run-checks").disabled = true;
    $("#refresh-all").disabled = true;
    let started = null;
    try {
      const preview = await api("/api/checks/preview", {
        method: "POST", body: payload
      });
      let decision = "fresh";
      if (preview.recent_count === preview.total) {
        decision = await chooseCacheBehavior("all");
      } else if (preview.recent_count > 0) {
        decision = await chooseCacheBehavior("partial");
      }
      if (decision === null) return;

      let checkPayload = payload;
      if (decision === "cache") {
        const cachedPayload = subsetPayload(
          payload, preview.recent_system_ids
        );
        const cachedResults = await api("/api/checks/cached", {
          method: "POST", body: cachedPayload
        });
        updateSystems(cachedResults, cachedPayload.pod_selections);
        if (preview.uncached_count === 0) {
          // The whole request was answered from recent results — the check is
          // effectively done, so the selection reset applies here as well.
          if (clearSelection) resetSelectionAfterRunStart(payload);
          toast(
            "נעשה שימוש בתוצאות האחרונות. לא בוצעה בדיקה חדשה.",
            "success"
          );
          return;
        }
        toast(
          "נעשה שימוש בתוצאות האחרונות עבור חלק מהמערכות.",
          "success"
        );
        checkPayload = subsetPayload(
          payload, preview.uncached_system_ids
        );
      }
      if (!checkPayload.system_ids?.length) {
        toast(
          "לא נבחרו מערכות או פודים לבדיקה",
          "error"
        );
        return;
      }
      started = await api("/api/checks/runs", {
        method: "POST", body: checkPayload
      });
      // The server confirmed the run started — only now reset the selection.
      if (clearSelection) resetSelectionAfterRunStart(payload);
      toast("הבדיקה התחילה", "success");
      // The shared tracker drives the run from here on, so it keeps running
      // (and showing progress) even after navigating to another page.
      startTrackedRun({
        runId: started.run_id,
        kind: "versions",
        total: started.total,
        systems: started.systems,
        sourcePage: "versions",
        sourcePath: "/versions",
        podScope: checkPayload.pod_selections || null,
      });
    } finally {
      checkInProgress = false;
      if (!started) {
        $("#run-checks").disabled = false;
        $("#refresh-all").disabled = false;
      }
    }
  };
  registerRunPage(["versions"], {
    onAttach: (state) => {
      $("#check-progress").hidden = false;
      setProgress(
        state.completed || 0,
        state.total || 0,
        state.statusText || "",
        state.percent || 0
      );
      $("#run-checks").disabled = true;
      $("#refresh-all").disabled = true;
    },
    onProgress: (completed, total, label, percent) =>
      setProgress(completed, total, label, percent),
    onResult: (result, podScope) => updateSystems([result], podScope),
    onFinish: () => {
      $("#check-progress").hidden = true;
      $("#run-checks").disabled = false;
      $("#refresh-all").disabled = false;
    },
  });

  [systems, processes] = await Promise.all([api("/api/systems"), api("/api/processes")]);
  const processFilter = $("#process-filter");
  processes.forEach((item) => {
    const option = document.createElement("option");
    option.value = String(item.id);
    option.textContent = item.process_name;
    processFilter.append(option);
  });
  $("#availability-text").textContent = `${systems.filter((item) => item.is_active).length} מערכות פעילות`;

  // Restore saved UI state, dropping references to systems/pods that no
  // longer exist. Restoring only touches local state — it never runs checks.
  const savedSearch = pageState.get("search");
  if (typeof savedSearch === "string") $("#system-search").value = savedSearch;
  const savedProcess = pageState.get("processFilter");
  if (savedProcess && processes.some((item) => String(item.id) === savedProcess)) {
    $("#process-filter").value = savedProcess;
  }
  selection.restore(pageState.get("selection"));
  const savedExpanded = pageState.get("expandedPods");
  if (Array.isArray(savedExpanded)) {
    savedExpanded.forEach((systemId) => {
      if (getSystem(systemId)) expandedPodRows.add(systemId);
    });
  }
  table.restoreState(pageState.get("table"));
  table.onStateChange = () => pageState.set("table", table.getState());
  updateSystems([]);

  $("#system-search").addEventListener("input", () => {
    pageState.set("search", $("#system-search").value);
    applyFilters();
  });
  $("#select-all").addEventListener("click", () => {
    rows.forEach(selection.selectRow);
    updateSelection();
    syncRenderedSelection();
  });
  $("#clear-selection").addEventListener("click", () => {
    selection.clear();
    updateSelection();
    syncRenderedSelection();
  });
  $("#process-filter").addEventListener("change", () => {
    pageState.set("processFilter", $("#process-filter").value);
    const process = processes.find((item) => item.id === Number($("#process-filter").value));
    selection.clear();
    if (process) {
      const podSelections = process.pod_selections || {};
      (process.systems || []).forEach((system) => {
        if (isOpenShiftSystem(system)) {
          const selectedPods = podSelections[String(system.id)];
          const liveSystem = getSystem(system.id) || system;
          selectedPodsBySystem.set(
            system.id,
            new Set(selectedPods || podNamesForSystem(liveSystem))
          );
        } else {
          selectedSystemIds.add(system.id);
        }
      });
    }
    updateSelection();
    applyFilters();
  });
  $("#run-checks").addEventListener("click", () => {
    const payload = currentScopePayload();
    if (!payload.system_ids.length) return toast("יש לבחור לפחות מערכת או Pod אחד", "error");
    run(payload, { clearSelection: true }).catch((error) => toast(error.message, "error"));
  });
  $("#refresh-all").addEventListener("click", () => {
    const payload = currentScopePayload();
    if (!payload.system_ids.length) {
      // Nothing selected: refresh the filtered process's systems, or all
      // active systems when no process filter is chosen.
      const process = processes.find((item) => item.id === selectedProcessId());
      payload.system_ids = process
        ? (process.system_ids || [])
        : systems.filter((item) => item.is_active).map((item) => item.id);
    }
    if (!payload.system_ids.length) {
      return toast("אין מערכות לרענון", "error");
    }
    run(payload, { clearSelection: true }).catch((error) => toast(error.message, "error"));
  });
  $("#versions-table").addEventListener("change", (event) => {
    if (selection.handleTableChange(event)) {
      updateSelection();
      syncRenderedSelection();
    }
  });
  $("#versions-table").addEventListener("click", (event) => {
    const toggle = event.target.closest(".pod-toggle");
    if (toggle) {
      const id = Number(toggle.dataset.id);
      if (expandedPodRows.has(id)) expandedPodRows.delete(id);
      else expandedPodRows.add(id);
      saveExpanded();
      table.draw();
      return;
    }
    const button = event.target.closest(".check-system-version");
    if (button) run({ system_ids: [Number(button.dataset.id)] }).catch((error) => toast(error.message, "error"));
  });

  $("#export-excel").addEventListener("click", () =>
    downloadExport(
      "/api/export/excel",
      exportRows(),
      "atlas_versions.xlsx"
    )
      .catch((error) => toast(error.message, "error"))
  );
  $("#export-pdf").addEventListener("click", () =>
    downloadExport(
      "/api/export/pdf",
      exportRows(),
      "atlas_versions.pdf"
    )
      .catch((error) => toast(error.message, "error"))
  );

  const params = new URLSearchParams(location.search);
  if (params.has("autocheck")) {
    // Strip the consumed parameter so a bookmarked/shared URL stays clean;
    // the one-shot sessionStorage token already guards against re-runs.
    params.delete("autocheck");
    const query = params.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}`);
    const pending = sessionStorage.getItem(PENDING_VERSION_CHECK_KEY);
    if (pending) {
      sessionStorage.removeItem(PENDING_VERSION_CHECK_KEY);
      try {
        const payload = JSON.parse(pending);
        applySelectionPayload(payload);
        if (payload.system_ids?.length) {
          run(payload, { clearSelection: true }).catch((error) => toast(error.message, "error"));
        }
      } catch (_error) {
        toast("בחירת התהליכים לבדיקה אינה תקינה", "error");
      }
    }
  }
};
