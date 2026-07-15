export const escapeHtml = (value) => String(value ?? "")
  .replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;")
  .replaceAll("'", "&#039;");

export const normalizeTimestamp = (value) => {
  if (typeof value !== "string") return value;
  const text = value.trim();
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(text)) {
    return `${text}Z`;
  }
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(text)) {
    return `${text.replace(" ", "T")}Z`;
  }
  return value;
};

export const formatDate = (value) => {
  if (!value) return "טרם נבדק";
  const date = new Date(normalizeTimestamp(value));
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("he-IL", {
    dateStyle: "short", timeStyle: "short", timeZone: "Asia/Jerusalem"
  }).format(date);
};

// The Israel-local calendar date ("YYYY-MM-DD") of a timestamp, for comparing
// against <input type="date"> values. Returns "" when the value is unparsable.
export const israelDateISO = (value) => {
  if (!value) return "";
  const date = new Date(normalizeTimestamp(value));
  if (Number.isNaN(date.getTime())) return "";
  // en-CA renders as YYYY-MM-DD, which sorts and compares lexicographically.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Jerusalem",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date);
};

export const isOpenShiftSystem = (item) =>
  item.connection_type === "OPENSHIFT_PODS";

// A pod-scoped check returns results only for the pods that were checked.
// Merge them into the full pod list by name so unchecked pods stay visible.
export const mergePodResults = (existingPods, incomingPods) => {
  const existing = Array.isArray(existingPods) ? existingPods : [];
  const incoming = Array.isArray(incomingPods) ? incomingPods : [];
  if (!existing.length) return incoming;
  const incomingByName = new Map(incoming.map((pod) => [pod.name, pod]));
  const merged = existing.map((pod) => (
    incomingByName.has(pod.name) ? { ...pod, ...incomingByName.get(pod.name) } : pod
  ));
  const knownNames = new Set(existing.map((pod) => pod.name));
  incoming.forEach((pod) => {
    if (!knownNames.has(pod.name)) merged.push(pod);
  });
  return merged;
};

export const buildVersionExportRows = (sourceRows) => sourceRows.flatMap((item) => {
  if (!isOpenShiftSystem(item)) {
    return [{
      ...item,
      pod_name: "",
      details: item.message || ""
    }];
  }
  const pods = item.visible_pod_results ?? item.pod_results ?? [];
  return pods.map((pod) => ({
    system_name: item.system_name,
    subsystem_name: item.subsystem_name,
    pod_name: pod.name,
    version: pod.version,
    status: pod.status,
    is_changed: Boolean(pod.is_changed),
    last_checked_at: pod.last_checked_at || item.last_checked_at,
    details: pod.message || ""
  }));
});

export const statusBadge = (status) => {
  const values = {
    success: ["success", "הצלחה"],
    partial: ["pending", "חלקי"],
    failed: ["failed", "נכשל"],
    error: ["failed", "שגיאה"],
    sa: ["standalone", "SA"],
    not_checked: ["pending", "לא נבדק"]
  };
  const [style, label] = values[status] || values.not_checked;
  // Safe for table templates: both the class and label come from this fixed allowlist.
  return `<span class="badge ${style}">${label}</span>`;
};

export const connectionTypeLabel = (connectionType) => ({
  SSH_COMMAND: "פקודת SSH",
  URL_VERSION: "כתובת URL",
  LOCAL_FOLDER_VERSION: "תיקייה מקומית",
  OPENSHIFT_PODS: "OpenShift Pods",
  MANUAL_VERSION: "חיבור ידני"
})[connectionType] || connectionType;
