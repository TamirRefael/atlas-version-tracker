const KEY_PREFIX = "atlas-page-state:";

// Cross-page handoff: the processes page stores a pending check payload
// under this key and the versions page consumes it (see ?autocheck=1).
export const PENDING_VERSION_CHECK_KEY = "atlas-pending-version-check";

const readState = (storageKey) => {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(storageKey));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch (_error) {
    return {};
  }
};

// Per-page UI state persisted in sessionStorage: survives in-tab navigation
// and refresh, isolated per tab, and cleared when the tab closes. Never store
// credentials or other sensitive data here.
export const createPageState = (pageKey) => {
  const storageKey = `${KEY_PREFIX}${pageKey}`;
  const state = readState(storageKey);
  const save = () => {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(state));
    } catch (_error) {
      // Storage may be full or blocked — persistence is best-effort only.
    }
  };
  return {
    get: (key, fallback = null) => (key in state ? state[key] : fallback),
    set: (key, value) => {
      state[key] = value;
      save();
    },
    remove: (key) => {
      delete state[key];
      save();
    },
    clear: () => {
      Object.keys(state).forEach((key) => delete state[key]);
      try {
        sessionStorage.removeItem(storageKey);
      } catch (_error) {
        // Ignore — nothing to clean if storage is unavailable.
      }
    },
  };
};
