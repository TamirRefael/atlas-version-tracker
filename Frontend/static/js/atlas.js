(() => {
  "use strict";

  const start = async () => {
    const { startApplication } = await import("./application.js");
    await startApplication();
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }
})();
