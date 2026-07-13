import { api } from "./api.js";
import { $ } from "./dom.js";
import {
  buildRunWeights,
  completedRunUnits,
  createPodProgressSimulator,
  progressPercent,
  totalRunUnits,
  weightFor,
} from "./progress.js";
import { createPageState } from "./state.js";
import { toast } from "./ui.js";

// Shared tracker for background check runs. One run per tab is tracked in
// sessionStorage (run_id and display info only — the backend is the source
// of truth for progress). Every page resumes tracking on load: the page the
// run started from shows its own progress bar through registered handlers,
// and every other page shows the small global pill instead.
const STORAGE_KEY = "atlas-active-run";

const KIND_LABELS = {
  versions: "בדיקת גרסאות",
  comparison: "השוואת גרסאות",
  comparison_import: "השוואת גרסאות מקובץ",
};

const FINISH_PATHS = {
  versions: (runId) => `/api/checks/runs/${runId}/finish`,
  comparison: (runId) => `/api/version-comparison/runs/${runId}/finish`,
  comparison_import: (runId) =>
    `/api/version-comparison/import/runs/${runId}/finish`,
};

const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

const readRun = () => {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY));
    return parsed && typeof parsed === "object" && parsed.runId ? parsed : null;
  } catch (_error) {
    return null;
  }
};

const writeRun = (state) => {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch (_error) {
    // Storage may be full or blocked — tracking is then best-effort only.
  }
};

const patchRun = (patch) => {
  const stored = readRun();
  if (!stored) return null;
  const next = { ...stored, ...patch };
  writeRun(next);
  return next;
};

const clearRun = () => {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch (_error) {
    // Nothing to clean if storage is unavailable.
  }
};

let pageHandlers = null;
let handledKinds = new Set();

// Estimated progress for the pod system currently being checked. Systems are
// driven one request at a time, so a single simulator is enough; stopping the
// previous one before starting a new one prevents duplicate timers.
let podSimulator = null;
const stopPodSimulation = () => {
  podSimulator?.stop();
  podSimulator = null;
};

const handlersFor = (kind) => (
  handledKinds.has(kind) ? pageHandlers : null
);

// The page a run started from registers handlers so the run keeps updating
// the page's own progress bar instead of the global pill.
export const registerRunPage = (kinds, handlers) => {
  handledKinds = new Set(kinds);
  pageHandlers = handlers;
};

export const hasActiveTrackedRun = () => readRun() !== null;

// Blocks starting a second background run in the same tab.
export const ensureIdle = () => {
  if (!hasActiveTrackedRun()) return true;
  toast("בדיקה אחרת כבר רצה ברקע — יש להמתין לסיומה", "error");
  return false;
};

const updatePill = () => {
  const pill = $("#global-run-pill");
  if (!pill) return;
  const stored = readRun();
  if (!stored || handlersFor(stored.kind)) {
    pill.hidden = true;
    return;
  }
  pill.hidden = false;
  $("#global-run-title").textContent = KIND_LABELS[stored.kind] || "פעולה ברקע";
  const percent = stored.percent || 0;
  $("#global-run-percent").textContent = `${percent}%`;
  $("#global-run-bar").style.width = `${percent}%`;
  $(".global-run-track").setAttribute("aria-valuenow", String(percent));
  $("#global-run-status").textContent = stored.statusText
    ? `בודק כעת: ${stored.statusText}`
    : `${stored.completed || 0} / ${stored.total || 0}`;
};

// Progress is measured in pod-weighted units (see progress.js): a completed
// system contributes its full weight, and the system currently being checked
// may add simulated units while its request is still running.
const applyProgress = (completed, total, statusText = "", simulatedUnits = 0) => {
  const current = readRun();
  if (!current) return;
  const totalUnits = current.totalUnits || total || 0;
  const unitsDone = (
    typeof current.unitsDone === "number" ? current.unitsDone : completed
  );
  const percent = progressPercent(
    unitsDone + simulatedUnits,
    totalUnits,
    current.percent || 0
  );
  const stored = patchRun({ completed, total, percent, statusText });
  if (!stored) return;
  const handlers = handlersFor(stored.kind);
  if (handlers) handlers.onProgress?.(completed, total, statusText, percent);
  else updatePill();
};

// Counts a system's full pod-weighted share once its check finished (whether
// it succeeded or failed), so the bar keeps moving toward 100%.
const addCompletedUnits = (systemId) => {
  const stored = readRun();
  if (!stored) return;
  patchRun({
    unitsDone: (stored.unitsDone || 0) + weightFor(stored.weights, systemId),
  });
};

// Re-derives completed units from the authoritative server status. Locally
// failed systems never complete server-side, so the local counter is kept
// when it is ahead (the percent is an estimate and must not move backwards).
const syncUnitsFromStatus = (status) => {
  const stored = readRun();
  if (!stored || !Array.isArray(status.completed_ids)) return;
  const recomputed = completedRunUnits(stored.weights, status.completed_ids);
  patchRun({ unitsDone: Math.max(stored.unitsDone || 0, recomputed) });
};

const finishHandlers = () => {
  const stored = readRun();
  const handlers = stored ? handlersFor(stored.kind) : pageHandlers;
  handlers?.onFinish?.();
};

// Marks the run as notified before showing the toast, so a completion
// message is never shown twice for the same run.
const completeRun = (notify) => {
  stopPodSimulation();
  const stored = readRun();
  const shouldNotify = stored ? !stored.doneNotified : false;
  if (stored) patchRun({ doneNotified: true });
  if (shouldNotify && notify) notify();
  finishHandlers();
  clearRun();
  updatePill();
};

const deliverComparisonRows = (rows) => {
  const stored = readRun();
  const handlers = stored ? handlersFor(stored.kind) : null;
  if (handlers?.onRows) {
    handlers.onRows(rows);
    return;
  }
  // The comparison page is not open — persist the rows so the results table
  // is shown when the user returns to it.
  createPageState("version-comparison").set("comparisonRows", rows);
};

const notifyRunStatus = (status) => {
  if (status === "success") toast("הבדיקה הסתיימה", "success");
  else if (status === "failed") toast("הבדיקה נכשלה", "error");
  else toast("הבדיקה נכשלה עבור חלק מהמערכות", "error");
};

const notifyComparisonRows = (rows) => {
  const failedRows = rows.filter((row) =>
    ["failed", "error", "missing", "not_checked"].includes(
      String(row.current_status || "").toLowerCase()
    )
  );
  if (!failedRows.length) toast("הבדיקה הסתיימה", "success");
  else if (failedRows.length < rows.length) {
    toast("הבדיקה נכשלה עבור חלק מהמערכות", "error");
  } else toast("הבדיקה נכשלה", "error");
};

const handleStale = () => {
  completeRun(() =>
    toast("הרצת הבדיקה אינה פעילה עוד — יש להריץ בדיקה מחדש", "error")
  );
};

const finalize = async () => {
  const stored = readRun();
  if (!stored) return;
  const finishPath = FINISH_PATHS[stored.kind];
  try {
    const finished = await api(finishPath(stored.runId), { method: "POST" });
    if (stored.kind === "versions") {
      completeRun(() => notifyRunStatus(finished.status));
      return;
    }
    const rows = finished.rows || [];
    deliverComparisonRows(rows);
    if (stored.kind === "comparison_import") {
      completeRun(() =>
        toast("קובץ הגרסאות יובא וההשוואה הושלמה", "success")
      );
      return;
    }
    completeRun(() => notifyComparisonRows(rows));
  } catch (error) {
    if (error.status === 404) {
      handleStale();
      return;
    }
    completeRun(() => toast(error.message, "error"));
  }
};

const getStatus = async (runId) => {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      return await api(`/api/checks/runs/${runId}`);
    } catch (error) {
      if (error.status === 404) return { notFound: true };
      // Temporary polling failure — retry instead of resetting progress.
      await sleep(2000);
    }
  }
  return null;
};

const handleInactive = (status) => {
  if (status.finished) {
    const stored = readRun();
    completeRun(() => {
      if (!stored) return;
      // The finalize response (and its comparison rows) was lost with the
      // previous page — report the outcome once so it is not silently
      // dropped.
      notifyRunStatus(status.status);
    });
    return;
  }
  // The server no longer tracks the run (restart / timeout) — clean up.
  handleStale();
};

const driveSystems = async (runId, systems, failedLocally) => {
  const stored = readRun();
  if (!stored) return "stopped";
  const total = stored.total || systems.length;
  let completed = stored.completed || 0;
  for (const system of systems) {
    if (!readRun()) {
      stopPodSimulation();
      return "stopped";
    }
    const displayName = system.subsystem_name
      ? `${system.system_name} — ${system.subsystem_name}`
      : system.system_name;
    applyProgress(completed, total, displayName);
    stopPodSimulation();
    const weight = weightFor(readRun()?.weights, system.id);
    if (weight > 1) {
      // A pod system finishes all its pods inside this single request —
      // advance estimated progress while it runs. Snapshot the counters so
      // the ticks render against the state this request started from.
      const tickCompleted = completed;
      podSimulator = createPodProgressSimulator({
        weight,
        onTick: (units) =>
          applyProgress(tickCompleted, total, displayName, units),
      });
      podSimulator.start();
    }
    try {
      const response = await api(
        `/api/checks/runs/${runId}/systems/${system.id}`,
        { method: "POST", body: {} }
      );
      stopPodSimulation();
      addCompletedUnits(system.id);
      completed = response.progress?.completed ?? completed + 1;
      const current = readRun();
      const handlers = current ? handlersFor(current.kind) : null;
      if (handlers?.onResult && response.result) {
        handlers.onResult(response.result, current?.podScope || null);
      }
      applyProgress(
        completed,
        response.progress?.total ?? total,
        displayName
      );
    } catch (error) {
      stopPodSimulation();
      if (error.status === 404) {
        // The run itself expired (server restart / timeout). Stop here
        // instead of falsely painting the remaining systems as failed.
        handleStale();
        return "stale";
      }
      if (error.status === 409) {
        // Another driver (previous page's request) already claimed this
        // system — its completion is picked up on the next status poll.
        continue;
      }
      failedLocally.add(system.id);
      // The failed check still ended — count its share so the bar is not
      // left stuck short of completion.
      addCompletedUnits(system.id);
      const current = readRun();
      const handlers = current ? handlersFor(current.kind) : null;
      handlers?.onResult?.({
        ...system,
        status: "failed",
        last_status: "failed",
        message: error.message,
        is_changed: false,
        cached: false,
      }, current?.podScope || null);
      applyProgress(completed, total, displayName);
    }
  }
  return "done";
};

// Only one driver loop may run per page load: startTrackedRun and
// initRunTracker are both called during startup, and a second loop would
// double-poll and double-drive the same run.
let loopActive = false;

const runLoop = async (initialSystems = null) => {
  if (loopActive) return;
  loopActive = true;
  try {
    await runLoopBody(initialSystems);
  } finally {
    loopActive = false;
  }
};

const runLoopBody = async (initialSystems = null) => {
  const failedLocally = new Set();
  let remaining = initialSystems;
  let statusFailures = 0;
  while (true) {
    const stored = readRun();
    if (!stored) return;
    if (remaining === null) {
      const status = await getStatus(stored.runId);
      if (status === null) {
        statusFailures += 1;
        // Backend unreachable — keep the saved state so tracking resumes on
        // the next page load, but stop hammering the server from this page.
        if (statusFailures >= 3) return;
        await sleep(5000);
        continue;
      }
      statusFailures = 0;
      if (status.notFound) {
        completeRun(() =>
          toast("לא ניתן להמשיך לעקוב אחר הבדיקה — ההרצה אינה קיימת עוד", "error")
        );
        return;
      }
      if (!status.active) {
        handleInactive(status);
        return;
      }
      syncUnitsFromStatus(status);
      applyProgress(status.completed, status.total, stored.statusText || "");
      remaining = (status.remaining_systems || []).filter(
        (system) => !failedLocally.has(system.id)
      );
      if (!remaining.length && status.in_progress > 0) {
        // A previous page's request is still being processed server-side —
        // wait for it to complete instead of restarting anything.
        remaining = null;
        await sleep(2000);
        continue;
      }
      if (!remaining.length) {
        await finalize();
        return;
      }
    }
    const outcome = await driveSystems(stored.runId, remaining, failedLocally);
    if (outcome !== "done") return;
    remaining = null;
  }
};

// Starts tracking (and driving) a run that the caller just created on the
// server. Progress and completion keep working across page navigation and
// refresh because the state is keyed by run_id in sessionStorage.
export const startTrackedRun = ({
  runId,
  kind,
  total,
  systems,
  sourcePage,
  sourcePath,
  podScope = null,
}) => {
  stopPodSimulation();
  // Pod-weighted progress: each system advances the bar by its expected pod
  // count (from the start-run response), so pod-heavy systems are not
  // treated as a single equal unit.
  const weights = buildRunWeights(systems);
  writeRun({
    runId,
    kind,
    total,
    completed: 0,
    percent: 0,
    statusText: "",
    weights,
    totalUnits: totalRunUnits(weights) || total || 0,
    unitsDone: 0,
    sourcePage,
    sourcePath,
    podScope,
    doneNotified: false,
  });
  const handlers = handlersFor(kind);
  if (handlers) handlers.onAttach?.(readRun());
  updatePill();
  runLoop(systems).catch(() => null);
};

// Called on every page load (after the page registered its handlers):
// resumes tracking the active run, or does nothing when there is none.
export const initRunTracker = () => {
  const pill = $("#global-run-pill");
  if (pill) {
    pill.querySelector(".global-run-pill-button").addEventListener("click", () => {
      const stored = readRun();
      if (stored?.sourcePath) window.location.href = stored.sourcePath;
    });
  }
  const stored = readRun();
  if (!stored) return;
  const handlers = handlersFor(stored.kind);
  if (handlers) handlers.onAttach?.(stored);
  updatePill();
  runLoop(null).catch(() => null);
};
