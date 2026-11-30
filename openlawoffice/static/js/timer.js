(() => {
  const dialog = document.getElementById("timer-dialog");
  if (!dialog) {
    return;
  }

  const clamp = (value) => Math.max(0, Math.floor(value));

  const formatElapsed = (startedAt) => {
    const started = new Date(startedAt);
    if (Number.isNaN(started.getTime())) {
      return "00:00:00";
    }
    const seconds = clamp((Date.now() - started.getTime()) / 1000);
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const remaining = seconds % 60;
    return [hours, minutes, remaining]
      .map((part) => String(part).padStart(2, "0"))
      .join(":");
  };

  const clocks = Array.from(document.querySelectorAll("[data-timer-start]"));
  const tick = () => {
    clocks.forEach((clock) => {
      clock.textContent = formatElapsed(clock.dataset.timerStart);
    });
  };
  tick();
  window.setInterval(tick, 1000);

  if (dialog.open) {
    dialog.close();
  }
  if (dialog.dataset.openOnLoad === "true") {
    dialog.showModal();
  }

  document.querySelectorAll("[data-timer-open]").forEach((trigger) => {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      if (!dialog.open) {
        dialog.showModal();
      }
    });
  });

  document.querySelectorAll("[data-timer-close]").forEach((trigger) => {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      if (dialog.open) {
        dialog.close();
      }
    });
  });
})();
