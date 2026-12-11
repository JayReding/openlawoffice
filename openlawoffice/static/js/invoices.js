(() => {
  const clientSelect = document.querySelector("[data-client-select]");
  const matterSelect = document.querySelector("[data-matter-select]");
  if (!clientSelect || !matterSelect) {
    return;
  }

  const applyFilter = () => {
    const rawClientId = clientSelect.value;
    const clientId = !rawClientId || rawClientId === "0" ? "" : rawClientId;
    let firstMatch = null;

    Array.from(matterSelect.options).forEach((option) => {
      if (!option.dataset.clientId) {
        return; // Placeholder option.
      }
      const show = !clientId || option.dataset.clientId === clientId;
      option.hidden = !show;
      option.disabled = !show;
      if (show && !firstMatch) {
        firstMatch = option;
      }
    });

    const selected = matterSelect.selectedOptions[0];
    if (selected && selected.hidden) {
      matterSelect.value = firstMatch ? firstMatch.value : "0";
    }
  };

  clientSelect.addEventListener("change", applyFilter);
  applyFilter();
})();