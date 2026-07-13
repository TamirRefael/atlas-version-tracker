import { $$ } from "./dom.js";
import { escapeHtml, isOpenShiftSystem } from "./formatters.js";

// Shared selection model for pages that let the user pick systems and
// individual pods (versions + comparison). Owns the tri-state parent/pod
// checkbox logic, payload building, persistence and change handling, so the
// two pages cannot drift apart.
export const createPodSelection = ({ classPrefix, getSystem }) => {
  const systemSelector = `.${classPrefix}-system-checkbox`;
  const parentSelector = `.${classPrefix}-parent-checkbox`;
  const podSelector = `.${classPrefix}-pod-checkbox`;
  const systemIds = new Set();
  const podsBySystem = new Map();

  const podNamesForSystem = (system) => (
    ((system && system.pod_results) || []).map((pod) => pod.name)
  );
  const podSet = (systemId) => podsBySystem.get(Number(systemId)) || new Set();
  const isPodSelected = (systemId, podName) => podSet(systemId).has(podName);
  const podCount = () => [...podsBySystem.values()]
    .reduce((total, names) => total + names.size, 0);
  const selectedIds = () => [...new Set([...systemIds, ...podsBySystem.keys()])];
  const podSelectionsPayload = () => {
    const payload = {};
    podsBySystem.forEach((names, systemId) => {
      if (names.size) payload[String(systemId)] = [...names];
    });
    return payload;
  };
  const isSystemRowChecked = (system) => (
    isOpenShiftSystem(system)
      ? podNamesForSystem(system).length > 0
        && podSet(system.id).size === podNamesForSystem(system).length
      : systemIds.has(system.id)
  );
  const selectRow = (system) => {
    if (isOpenShiftSystem(system)) {
      podsBySystem.set(system.id, new Set(podNamesForSystem(system)));
    } else {
      systemIds.add(system.id);
    }
  };
  const clear = () => {
    systemIds.clear();
    podsBySystem.clear();
  };
  const serialize = () => ({
    systemIds: [...systemIds],
    podsBySystem: Object.fromEntries(
      [...podsBySystem].map(([systemId, names]) => [String(systemId), [...names]])
    ),
  });
  // Restores a saved selection, dropping systems/pods that no longer exist.
  const restore = (saved) => {
    (saved?.systemIds || []).forEach((systemId) => {
      const system = getSystem(systemId);
      if (system && !isOpenShiftSystem(system)) systemIds.add(system.id);
    });
    Object.entries(saved?.podsBySystem || {}).forEach(([systemId, names]) => {
      const system = getSystem(systemId);
      if (!system || !Array.isArray(names)) return;
      const existing = new Set(podNamesForSystem(system));
      const valid = names.filter((name) => existing.has(name));
      if (valid.length) podsBySystem.set(system.id, new Set(valid));
    });
  };
  // Tri-state sync of every rendered checkbox against the model.
  const syncRendered = () => {
    $$(systemSelector).forEach((input) => {
      input.checked = systemIds.has(Number(input.dataset.systemId));
      input.indeterminate = false;
    });
    $$(parentSelector).forEach((input) => {
      const total = podNamesForSystem(getSystem(input.dataset.systemId)).length;
      const checked = podSet(input.dataset.systemId).size;
      input.checked = total > 0 && checked === total;
      input.indeterminate = checked > 0 && checked < total;
    });
    $$(podSelector).forEach((input) => {
      input.checked = isPodSelected(input.dataset.systemId, input.value);
    });
  };
  // Applies a checkbox change event to the model; returns true when the
  // event belonged to this selection (callers then refresh their summary).
  const handleTableChange = (event) => {
    const systemCheckbox = event.target.closest(systemSelector);
    if (systemCheckbox) {
      const systemId = Number(systemCheckbox.dataset.systemId);
      if (systemCheckbox.checked) systemIds.add(systemId);
      else systemIds.delete(systemId);
      return true;
    }
    const parentCheckbox = event.target.closest(parentSelector);
    if (parentCheckbox) {
      const system = getSystem(parentCheckbox.dataset.systemId);
      if (parentCheckbox.checked && system) {
        podsBySystem.set(system.id, new Set(podNamesForSystem(system)));
      } else {
        podsBySystem.delete(Number(parentCheckbox.dataset.systemId));
      }
      return true;
    }
    const podCheckbox = event.target.closest(podSelector);
    if (podCheckbox) {
      const systemId = Number(podCheckbox.dataset.systemId);
      const names = new Set(podSet(systemId));
      if (podCheckbox.checked) names.add(podCheckbox.value);
      else names.delete(podCheckbox.value);
      if (names.size) podsBySystem.set(systemId, names);
      else podsBySystem.delete(systemId);
      return true;
    }
    return false;
  };

  return {
    systemIds,
    podsBySystem,
    podNamesForSystem,
    podSet,
    isPodSelected,
    isSystemRowChecked,
    podCount,
    selectedIds,
    podSelectionsPayload,
    selectRow,
    clear,
    serialize,
    restore,
    syncRendered,
    handleTableChange,
  };
};

// The "N pods" expand/collapse button shown next to an OpenShift system name.
export const podToggleButton = ({ classPrefix, systemId, expanded, count }) => `
  <button
    class="pod-toggle pod-parent-toggle tag ${classPrefix}-pod-toggle"
    type="button"
    data-id="${escapeHtml(systemId)}"
    aria-expanded="${expanded}"
    aria-label="${expanded ? "הסתרת" : "הצגת"} ${count} פודים"
    title="${expanded ? "הסתרת פודים" : "הצגת פודים"}"
  >
    <span>${count} פודים</span>
    <span class="pod-toggle-icon" aria-hidden="true">${expanded ? "▴" : "▾"}</span>
  </button>`;

// The hidden-by-default details row that hosts a system's pod table.
export const podDetailsRow = ({
  colspan,
  systemName,
  expanded,
  title = "",
  tableHead,
  tableBody,
}) => `
  <tr class="pod-details-row" ${expanded ? "" : "hidden"}>
    <td colspan="${colspan}">
      <section class="pod-results" aria-label="פודים של ${escapeHtml(systemName)}">
        ${title ? `<div class="pod-results-title">${title}</div>` : ""}
        <div class="table-wrap pod-results-scroll">
          <table class="pod-results-table">
            <thead>${tableHead}</thead>
            <tbody>${tableBody}</tbody>
          </table>
        </div>
      </section>
    </td>
  </tr>`;
