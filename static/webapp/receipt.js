(() => {
  const ui = window.NoriUI;
  const button = document.getElementById('print-receipt');
  ui.hide(button, false);
  button.addEventListener('click', () => window.print());
})();
