import { api, downloadExport } from "./api.js";
import { $, $$, ClientTable } from "./dom.js";
import { escapeHtml, isOpenShiftSystem } from "./formatters.js";
import { ensureIdle } from "./run-tracker.js";
import { PENDING_VERSION_CHECK_KEY, createPageState } from "./state.js";
import { authState, confirmAction, toast } from "./ui.js";

export const initProcesses = async () => {
  let processes = [];
  let systems = [];
  let filteredProcesses = [];
  const selectedProcessIds = new Set();
  const pageState = createPageState("processes");
  const dialog = $("#process-dialog");
  const table = new ClientTable("#processes-table", (item) => `
    <tr>
      <td><input class="process-row-checkbox atlas-checkbox" type="checkbox" value="${escapeHtml(item.id)}" aria-label="בחר תהליך ${escapeHtml(item.process_name)}" ${selectedProcessIds.has(item.id) ? "checked" : ""}></td>
      <td><strong>${escapeHtml(item.process_name)}</strong></td>
      <td><div class="tags">${(item.linked_system_labels || item.systems.map((system) => system.system_name)).slice(0, 5).map((label) => `<span class="tag">${escapeHtml(label)}</span>`).join("")}${(item.linked_system_labels || item.systems).length > 5 ? `<span class="tag">+${(item.linked_system_labels || item.systems).length - 5}</span>` : ""}</div></td>
      <td><div class="row-actions"><button class="button secondary small check-process" data-id="${escapeHtml(item.id)}" title="בדיקת גרסאות לתהליך זה">▷ בדיקת גרסה</button>${authState.isAdmin ? `<button class="icon-action edit-process" data-id="${escapeHtml(item.id)}" title="עריכה" aria-label="עריכת ${escapeHtml(item.process_name)}">✎</button><button class="icon-action duplicate-process" data-id="${escapeHtml(item.id)}" title="שכפול" aria-label="שכפול ${escapeHtml(item.process_name)}">⧉</button><button class="icon-action danger delete-process" data-id="${escapeHtml(item.id)}" title="מחיקה" aria-label="מחיקת ${escapeHtml(item.process_name)}">🗑</button>` : ""}</div></td>
    </tr>`, 20, () => syncProcessSelection());
  const syncProcessSelection = () => {
    $$(".process-row-checkbox").forEach((input) => {
      input.checked = selectedProcessIds.has(Number(input.value));
    });
    $("#process-selection-summary").textContent = selectedProcessIds.size
      ? `${selectedProcessIds.size} תהליכים נבחרו`
      : "לא נבחרו תהליכים";
    pageState.set("selection", [...selectedProcessIds]);
  };
  const processFormError = () => $("#process-form-error");
  const setProcessFormError = (message = "") => {
    const element = processFormError();
    element.textContent = message;
    element.hidden = !message;
  };
  const aggregateProcessPayload = (processIds) => {
    const systemIds = new Set();
    const podSelections = new Map();
    processIds.forEach((processId) => {
      const process = processes.find((item) => item.id === processId);
      if (!process) return;
      const processPods = process.pod_selections || {};
      (process.systems || []).forEach((system) => {
        const liveSystem = systems.find((item) => item.id === system.id) || system;
        systemIds.add(system.id);
        if (!isOpenShiftSystem(liveSystem)) return;
        const names = processPods[String(system.id)]
          || (liveSystem.pod_results || []).map((pod) => pod.name);
        const merged = podSelections.get(system.id) || new Set();
        names.forEach((name) => merged.add(name));
        podSelections.set(system.id, merged);
      });
    });
    const podPayload = {};
    podSelections.forEach((names, systemId) => {
      if (names.size) podPayload[String(systemId)] = [...names];
    });
    return {
      system_ids: [...systemIds],
      ...(Object.keys(podPayload).length ? { pod_selections: podPayload } : {})
    };
  };
  const aggregateSelectedProcessPayload = () => ({
    ...aggregateProcessPayload([...selectedProcessIds]),
    source_process_ids: [...selectedProcessIds]
  });
  // Executes the payload through the existing versions-page check flow (the
  // same mechanism the "בדוק גרסאות" button uses): the versions page picks up
  // the pending payload, runs the check and shows the shared progress bar.
  const startVersionCheck = (payload) => {
    sessionStorage.setItem(PENDING_VERSION_CHECK_KEY, JSON.stringify(payload));
    window.location.href = "/versions?autocheck=1";
  };
  const filter = () => {
    const query = $("#process-search").value.trim().toLowerCase();
    filteredProcesses = processes.filter((item) => item.process_name.toLowerCase().includes(query));
    table.setRows(filteredProcesses);
    $("#process-count").textContent = `${filteredProcesses.length} תהליכים`;
    syncProcessSelection();
  };
  const load = async () => {
    [processes, systems] = await Promise.all([api("/api/processes"), api("/api/systems")]);
    // Drop selected processes that no longer exist (deleted, or restored from
    // a stale saved state).
    [...selectedProcessIds].forEach((processId) => {
      if (!processes.some((item) => item.id === processId)) selectedProcessIds.delete(processId);
    });
    filter();
  };
  const exportRows = () => (
    selectedProcessIds.size
      ? processes.filter((process) => selectedProcessIds.has(process.id))
      : filteredProcesses
  );
  const applyProcessOptionFilter = () => {
    const query = $("#process-system-search").value.trim().toLowerCase();
    $$(".process-system-group", $("#process-system-options")).forEach((group) => {
      const directMatch = !query || group.dataset.systemSearch.includes(query);
      const podOptions = $$(".process-pod-option", group);
      const matchingPods = podOptions.filter((option) =>
        option.dataset.podSearch.includes(query)
      );
      group.hidden = !directMatch && !matchingPods.length;
      podOptions.forEach((option) => {
        option.hidden = Boolean(query) && !directMatch
          && !option.dataset.podSearch.includes(query);
      });
    });
  };
  const syncProcessParent = (group) => {
    const parent = $(".process-system-parent", group);
    const children = $$(".process-pod-checkbox", group);
    if (!children.length) return;
    const checked = children.filter((input) => input.checked).length;
    parent.checked = checked > 0;
    parent.indeterminate = checked > 0 && checked < children.length;
  };
  const renderSystemOptions = (selected = [], podSelections = {}) => {
    const selectedSet = new Set(selected);
    // This existing template is needed for the nested controls; backend strings are escaped.
    $("#process-system-options").innerHTML = systems
      .filter((system) => system.is_active)
      .map((system) => {
        const pods = isOpenShiftSystem(system)
          ? (system.pod_results || [])
          : [];
        const explicit = podSelections[String(system.id)];
        const systemSelected = selectedSet.has(system.id);
        const selectedPods = new Set(
          explicit || (systemSelected ? pods.map((pod) => pod.name) : [])
        );
        return `
          <div class="process-system-group" data-system-id="${escapeHtml(system.id)}" data-system-search="${escapeHtml(`${system.system_name} ${system.subsystem_name}`.toLowerCase())}">
            <label class="check-option process-system-option">
              <input class="process-system-parent" type="checkbox" value="${escapeHtml(system.id)}" ${systemSelected ? "checked" : ""}>
              <span><strong>${escapeHtml(system.system_name)}</strong> ${escapeHtml(system.subsystem_name || "")}${pods.length ? " — בחירת כל הפודים" : ""}</span>
            </label>
            ${pods.length ? `<div class="process-pod-options">${pods.map((pod) => `
              <label class="check-option process-pod-option" data-pod-search="${escapeHtml(pod.name.toLowerCase())}">
                <input class="process-pod-checkbox" type="checkbox" value="${escapeHtml(pod.name)}" ${selectedPods.has(pod.name) ? "checked" : ""}>
                <span>${escapeHtml(pod.name)}</span>
              </label>`).join("")}</div>` : ""}
          </div>`;
      }).join("");
    $$(".process-system-group", $("#process-system-options"))
      .forEach(syncProcessParent);
    applyProcessOptionFilter();
  };
  const openForm = (process = null) => {
    if (!authState.isAdmin) return;
    $("#process-form").reset();
    setProcessFormError();
    $("#process-id").value = process?.id || "";
    $("#process-name").value = process?.process_name || "";
    $("#process-dialog-title").textContent = process ? "עריכת תהליך" : "הוספת תהליך";
    renderSystemOptions(
      process?.system_ids || [],
      process?.pod_selections || {}
    );
    dialog.showModal();
  };

  const savedSearch = pageState.get("search");
  if (typeof savedSearch === "string") $("#process-search").value = savedSearch;
  const savedSelection = pageState.get("selection");
  if (Array.isArray(savedSelection)) {
    savedSelection.forEach((processId) => {
      if (Number.isInteger(processId)) selectedProcessIds.add(processId);
    });
  }
  table.restoreState(pageState.get("table"));
  table.onStateChange = () => pageState.set("table", table.getState());

  await load();
  $("#process-search").addEventListener("input", () => {
    pageState.set("search", $("#process-search").value);
    filter();
  });
  $("#add-process")?.addEventListener("click", () => openForm());
  $("#process-select-all").addEventListener("click", () => {
    filteredProcesses.forEach((process) => selectedProcessIds.add(process.id));
    syncProcessSelection();
  });
  $("#process-clear-selection").addEventListener("click", () => {
    selectedProcessIds.clear();
    syncProcessSelection();
  });
  $("#run-selected-processes").addEventListener("click", async () => {
    const processIds = [...selectedProcessIds];
    if (!processIds.length) return toast("יש לבחור לפחות תהליך אחד", "error");
    const payload = aggregateSelectedProcessPayload();
    if (!payload.system_ids.length) return toast("לתהליכים שנבחרו אין מערכות פעילות לבדיקה", "error");
    startVersionCheck(payload);
  });
  $("#export-processes-excel").addEventListener("click", () =>
    downloadExport(
      "/api/export/processes/excel",
      exportRows(),
      "atlas_processes.xlsx"
    ).catch((error) => toast(error.message, "error"))
  );
  $("#export-processes-pdf").addEventListener("click", () =>
    downloadExport(
      "/api/export/processes/pdf",
      exportRows(),
      "atlas_processes.pdf"
    ).catch((error) => toast(error.message, "error"))
  );
  $("#process-system-search").addEventListener(
    "input",
    applyProcessOptionFilter
  );
  $("#process-system-options").addEventListener("change", (event) => {
    const group = event.target.closest(".process-system-group");
    if (!group) return;
    if (event.target.classList.contains("process-system-parent")) {
      $$(".process-pod-checkbox", group).forEach((input) => {
        input.checked = event.target.checked;
      });
    }
    syncProcessParent(group);
  });
  $("#process-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = Number($("#process-id").value);
    const systemIds = [];
    const podSelections = {};
    $$(".process-system-group", $("#process-system-options")).forEach((group) => {
      const parent = $(".process-system-parent", group);
      const children = $$(".process-pod-checkbox", group);
      const systemId = Number(group.dataset.systemId);
      if (!children.length) {
        if (parent.checked) systemIds.push(systemId);
        return;
      }
      const selectedPods = children
        .filter((input) => input.checked)
        .map((input) => input.value);
      if (!selectedPods.length) return;
      systemIds.push(systemId);
      podSelections[String(systemId)] = selectedPods;
    });
    const payload = {
      process_name: $("#process-name").value,
      system_ids: systemIds,
      pod_selections: podSelections
    };
    try {
      setProcessFormError();
      await api(id ? `/api/processes/${id}` : "/api/processes", { method: id ? "PUT" : "POST", body: payload });
      dialog.close();
      await load();
      toast("התהליך נשמר בהצלחה", "success");
    } catch (error) { setProcessFormError(error.message); }
  });
  $("#processes-table").addEventListener("click", async (event) => {
    const action = event.target.closest("button");
    if (!action) return;
    const id = Number(action.dataset.id);
    const process = processes.find((item) => item.id === id);
    if (action.classList.contains("check-process")) {
      // A second click while a run is active (or while navigating to the
      // versions page) must not start the process twice.
      if (!process || !ensureIdle()) return;
      const payload = aggregateProcessPayload([id]);
      if (!payload.system_ids.length) {
        return toast("לתהליך אין מערכות פעילות לבדיקה", "error");
      }
      action.disabled = true;
      startVersionCheck(payload);
      return;
    }
    if (action.classList.contains("edit-process")) openForm(process);
    if (action.classList.contains("duplicate-process")) {
      try { await api(`/api/processes/${id}/duplicate`, { method: "POST" }); await load(); toast("התהליך שוכפל", "success"); }
      catch (error) { toast(error.message, "error"); }
    }
    if (action.classList.contains("delete-process") && await confirmAction(`למחוק את התהליך "${process.process_name}"?`)) {
      try { await api(`/api/processes/${id}`, { method: "DELETE" }); await load(); toast("התהליך נמחק", "success"); }
      catch (error) { toast(error.message, "error"); }
    }
  });
  $("#processes-table").addEventListener("change", (event) => {
    const checkbox = event.target.closest(".process-row-checkbox");
    if (!checkbox) return;
    const id = Number(checkbox.value);
    if (checkbox.checked) selectedProcessIds.add(id);
    else selectedProcessIds.delete(id);
    syncProcessSelection();
  });
};
