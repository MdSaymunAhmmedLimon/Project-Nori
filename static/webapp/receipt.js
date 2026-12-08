(() => {
  const ui = window.NoriUI;
  const button = document.getElementById('print-receipt');
  if (!button || button.disabled) return;
  ui.hide(button, false);
  button.addEventListener('click', () => window.print());
})();
