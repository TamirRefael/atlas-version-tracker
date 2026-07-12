// Pure helpers for pod-weighted check-run progress. A system counts as one
// progress unit per expected pod (minimum one unit), so a run over a
// pod-heavy system advances the bar proportionally instead of jumping from
// 0% to 100% in a single step. Kept free of DOM/session dependencies so the
// calculations are directly testable.

export const SIMULATION_CAP_RATIO = 0.95;
export const SIMULATION_TICK_MS = 1000;
export const ESTIMATED_MS_PER_POD = 4000;

export const buildRunWeights = (systems = []) => {
  const weights = {};
  (Array.isArray(systems) ? systems : []).forEach((system) => {
    if (!system || system.id === undefined || system.id === null) return;
    const podCount = Number(system.pod_count);
    weights[String(system.id)] = (
      Number.isFinite(podCount) && podCount > 1 ? podCount : 1
    );
  });
  return weights;
};

export const weightFor = (weights, systemId) => {
  const weight = Number(weights?.[String(systemId)]);
  return Number.isFinite(weight) && weight > 1 ? weight : 1;
};

export const totalRunUnits = (weights) => Object.keys(weights || {})
  .reduce((sum, systemId) => sum + weightFor(weights, systemId), 0);

export const completedRunUnits = (weights, completedIds = []) =>
  (Array.isArray(completedIds) ? completedIds : [])
    .reduce((sum, systemId) => sum + weightFor(weights, systemId), 0);

// The rendered percent never moves backwards and never exceeds 100.
export const progressPercent = (unitsDone, totalUnits, previousPercent = 0) => {
  const floor = Math.max(0, Math.min(100, Math.round(previousPercent || 0)));
  if (!Number.isFinite(totalUnits) || totalUnits <= 0) return floor;
  const percent = Math.round((unitsDone / totalUnits) * 100);
  return Math.max(floor, Math.min(100, percent));
};

// Estimated in-flight progress for a single system's pods: the backend
// reports a pod system only after all of its pods were checked in one long
// request, so while that request runs the bar advances by estimated pod
// completions. The simulated share is capped below the system's full weight
// (~95%) until the server confirms completion, and the interval is cleaned
// up on stop, on completion and before any restart (no duplicate timers).
export const createPodProgressSimulator = ({
  weight,
  onTick,
  tickMs = SIMULATION_TICK_MS,
  estimatedMsPerPod = ESTIMATED_MS_PER_POD,
  capRatio = SIMULATION_CAP_RATIO,
  setIntervalFn,
  clearIntervalFn,
} = {}) => {
  const setTimer = setIntervalFn || ((fn, ms) => globalThis.setInterval(fn, ms));
  const clearTimer = clearIntervalFn || ((id) => globalThis.clearInterval(id));
  const cap = Math.max(0, (Number(weight) || 0) * capRatio);
  let timerId = null;
  let elapsed = 0;
  let units = 0;
  const stop = () => {
    if (timerId === null) return;
    clearTimer(timerId);
    timerId = null;
  };
  const tick = () => {
    elapsed += tickMs;
    units = Math.min(cap, elapsed / estimatedMsPerPod);
    if (units >= cap) stop();
    onTick?.(units);
  };
  const start = () => {
    stop();
    if (cap <= 0) return;
    timerId = setTimer(tick, tickMs);
  };
  return {
    start,
    stop,
    isRunning: () => timerId !== null,
    units: () => units,
  };
};
