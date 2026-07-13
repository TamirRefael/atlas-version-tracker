export const api = async (url, options = {}) => {
  const settings = { ...options, headers: { ...(options.headers || {}) } };
  if (settings.body && typeof settings.body !== "string") {
    settings.headers["Content-Type"] = "application/json";
    settings.body = JSON.stringify(settings.body);
  }
  const response = await fetch(url, settings);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const error = new Error(payload.error || `שגיאת שרת (${response.status})`);
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  // A successful response with an empty or non-JSON body must not surface a
  // raw SyntaxError to the caller's toast.
  return response.json().catch(() => null);
};

export const downloadExport = async (url, rows, filename) => {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rows })
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.error || "הייצוא נכשל");
  }
  const blob = await response.blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
};
