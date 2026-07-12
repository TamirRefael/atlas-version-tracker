import { initAdmin } from "./admin.js";
import { initVersionComparison } from "./comparison.js";
import { initHistory } from "./history.js";
import { initProcesses } from "./processes.js";
import { initRunTracker } from "./run-tracker.js";
import { initShell } from "./shell.js";
import { toast } from "./ui.js";
import { initVersions } from "./versions.js";


export const startApplication = async () => {
  const page = document.body.dataset.page;
  initShell();
  try {
    if (page === "versions") await initVersions();
    if (page === "processes") await initProcesses();
    if (page === "version_comparison") await initVersionComparison();
    if (page === "history") await initHistory();
    if (page === "admin") await initAdmin();
  } catch (error) {
    toast(error.message || "אירעה שגיאה בטעינת הנתונים", "error");
  } finally {
    // Resumes tracking of a background check run (if one is active in this
    // tab) after the page had a chance to register its own progress UI.
    initRunTracker();
  }
};
