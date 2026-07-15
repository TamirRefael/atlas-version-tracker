import { api } from "./api.js";
import { $, $$, ClientTable } from "./dom.js";
import {
  connectionTypeLabel,
  escapeHtml,
  formatDate,
} from "./formatters.js";
import { createPageState } from "./state.js";
import {
  confirmAction,
  setAdminAuthenticated,
  toast,
} from "./ui.js";

export const initAdmin = async () => {
  let systems = [];
  // Only non-sensitive UI state (search text, table page/sort) is persisted —
  // never passwords or form contents.
  const pageState = createPageState("admin");
  const dialog = $("#system-dialog");
  const form = $("#system-form");
  const manualVersionDialog = $("#manual-version-dialog");
  const manualVersionForm = $("#manual-version-form");
  const table = new ClientTable("#admin-table", (item) => `
    <tr>
      <td><strong>${escapeHtml(item.system_name)}</strong></td>
      <td>${escapeHtml(item.subsystem_name || "—")}</td>
      <td><span class="tag">${escapeHtml(connectionTypeLabel(item.connection_type))}</span></td>
      <td>${escapeHtml(item.host || item.url || "—")}</td>
      <td>${escapeHtml(item.manual_version || item.command || item.local_path || "—")}</td>
      <td>${escapeHtml(formatDate(item.last_checked_at))}</td>
      <td>${item.is_active ? '<span class="badge success">פעיל</span>' : '<span class="badge neutral">לא פעיל</span>'}</td>
      <td><div class="row-actions">${item.connection_type === "MANUAL_VERSION" ? `<button class="icon-action edit-manual-version" data-id="${escapeHtml(item.id)}" title="עדכון גרסה ידנית" aria-label="עדכון גרסה ידנית ל${escapeHtml(item.system_name)}">V</button>` : ""}<button class="icon-action edit-system" data-id="${escapeHtml(item.id)}" title="עריכה" aria-label="עריכת ${escapeHtml(item.system_name)}">✎</button><button class="icon-action danger delete-system" data-id="${escapeHtml(item.id)}" title="מחיקה" aria-label="מחיקת ${escapeHtml(item.system_name)}">🗑</button></div></td>
    </tr>`);
  const setPasswordVisibility = (toggle, passwordInput, show, noun) => {
    passwordInput.type = show ? "text" : "password";
    const label = show ? `הסתר ${noun}` : `הצג ${noun}`;
    toggle.classList.toggle("is-visible", show);
    toggle.setAttribute("aria-label", label);
    toggle.setAttribute("title", label);
    toggle.setAttribute("aria-pressed", String(show));
  };
  const initPasswordToggle = (toggle, passwordInput, noun = "סיסמה") => {
    toggle.addEventListener("click", () => setPasswordVisibility(toggle, passwordInput, passwordInput.type === "password", noun));
    return () => setPasswordVisibility(toggle, passwordInput, false, noun);
  };
  initPasswordToggle($("#toggle-admin-password"), $("#admin-password"));
  const resetSystemPasswordToggle = initPasswordToggle($("#toggle-system-password"), $("#system-password"));
  const resetTokenToggle = initPasswordToggle($("#toggle-token"), $("#system-token"), "טוקן");
  const filter = () => {
    const query = $("#admin-search").value.trim().toLowerCase();
    const filtered = systems
      .filter((item) => `${item.system_name} ${item.subsystem_name} ${item.connection_type} ${item.host}`.toLowerCase().includes(query))
      // Derived keys let the sortable "כתובת / URL" and "פקודה / נתיב"
      // columns sort by the same value their cells render.
      .map((item) => ({
        ...item,
        address: item.host || item.url || "",
        detail: item.manual_version || item.command || item.local_path || "",
      }));
    table.setRows(filtered);
    $("#admin-count").textContent = `${filtered.length} מערכות`;
  };
  const load = async () => {
    systems = await api("/api/systems");
    filter();
  };
  const updateConnectionFields = () => {
    const connectionType = form.elements.connection_type.value;
    $$("[data-connections]", form).forEach((container) => {
      const visible = container.dataset.connections.split(" ").includes(connectionType);
      container.hidden = !visible;
      $$("input, select, textarea", container).forEach((input) => {
        input.disabled = !visible;
      });
    });
    form.elements.manual_version.required = connectionType === "MANUAL_VERSION";
  };
  const showAdmin = async () => {
    $("#admin-login").hidden = true;
    $("#admin-content").hidden = false;
    await load();
  };
  const openForm = (system = null) => {
    form.reset();
    resetSystemPasswordToggle();
    resetTokenToggle();
    $("#system-id").value = system?.id || "";
    $("#system-dialog-title").textContent = system ? "עריכת מערכת" : "הוספת מערכת";
    if (system) {
      [...form.elements].forEach((element) => {
        if (!element.name || !(element.name in system)) return;
        if (element.type === "checkbox") element.checked = Boolean(system[element.name]);
        else element.value = system[element.name] ?? "";
      });
    }
    updateConnectionFields();
    dialog.showModal();
  };
  const openManualVersionForm = (system) => {
    manualVersionForm.reset();
    $("#manual-version-system-id").value = system.id;
    $("#manual-current-version").value = system.manual_version || system.latest_version || "";
    manualVersionDialog.showModal();
    $("#manual-new-version").focus();
  };

  $("#login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/admin/login", { method: "POST", body: { password: $("#admin-password").value } });
      setAdminAuthenticated(true);
      await showAdmin();
      toast("הכניסה הצליחה", "success");
    } catch (error) { toast(error.message, "error"); }
  });
  $("#logout").addEventListener("click", async () => {
    try {
      await api("/api/admin/logout", { method: "POST" });
    } catch (error) {
      toast(error.message, "error");
      return;
    }
    pageState.clear();
    location.reload();
  });
  $("#add-system").addEventListener("click", () => openForm());
  form.elements.connection_type.addEventListener("change", updateConnectionFields);
  $("#admin-search").addEventListener("input", () => {
    pageState.set("search", $("#admin-search").value);
    filter();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = Number($("#system-id").value);
    const payload = Object.fromEntries(new FormData(form).entries());
    payload.is_active = form.elements.is_active.checked;
    // ssl_verify is hidden+disabled for connection types that don't use it;
    // a disabled field must not leak its stale value into the payload.
    if (!form.elements.ssl_verify.disabled) {
      payload.ssl_verify = form.elements.ssl_verify.checked;
    }
    try {
      await api(id ? `/api/systems/${id}` : "/api/systems", { method: id ? "PUT" : "POST", body: payload });
      dialog.close();
      await load();
      toast("המערכת נשמרה בהצלחה", "success");
    } catch (error) { toast(error.message, "error"); }
  });
  manualVersionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = Number($("#manual-version-system-id").value);
    const payload = Object.fromEntries(
      new FormData(manualVersionForm).entries()
    );
    try {
      await api(`/api/systems/${id}/manual-version`, {
        method: "PUT",
        body: payload
      });
      manualVersionDialog.close();
      await load();
      toast("הגרסה הידנית עודכנה בהצלחה", "success");
    } catch (error) { toast(error.message, "error"); }
  });
  $("#admin-table").addEventListener("click", async (event) => {
    const action = event.target.closest("button");
    if (!action) return;
    const id = Number(action.dataset.id);
    const system = systems.find((item) => item.id === id);
    if (action.classList.contains("edit-system")) openForm(system);
    if (action.classList.contains("edit-manual-version")) {
      openManualVersionForm(system);
    }
    if (action.classList.contains("delete-system") && await confirmAction(`למחוק את המערכת "${system.system_name}"? היסטוריית הבדיקות שלה תישמר בעמוד ההיסטוריה, אך היא לא תופיע עוד בהשוואות ובבדיקות.`)) {
      try { await api(`/api/systems/${id}`, { method: "DELETE" }); await load(); toast("המערכת נמחקה", "success"); }
      catch (error) { toast(error.message, "error"); }
    }
  });
  const savedSearch = pageState.get("search");
  if (typeof savedSearch === "string") $("#admin-search").value = savedSearch;
  table.restoreState(pageState.get("table"));
  table.onStateChange = () => pageState.set("table", table.getState());
  if (!$("#admin-content").hidden) await load();
};
