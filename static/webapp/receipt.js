(() => {
  const ui = window.NoriUI;
  const button = document.getElementById('print-receipt');
  if (!button || button.disabled) return;
  ui.hide(button, false);
  button.addEventListener('click', () => window.print());
  const checkout = document.querySelector('.invoice-checkout');
  if (!checkout) return;
  const invoice = document.querySelector('.receipt-document');
  const method = checkout.elements.method;
  const submit = checkout.querySelector('[type="submit"]');
  const preferred = new URLSearchParams(location.search).get('method');
  if (Array.from(method.options).some(option => option.value === preferred)) method.value = preferred;
  function updateCheckout() {
    const wallet = method.value === 'WALLET';
    const simulated = method.value === 'SSL_DEMO';
    checkout.querySelector('[data-offer-channel]').hidden = !simulated;
    invoice.querySelector('[data-invoice-method]').textContent = method.selectedOptions[0].text;
    const balance = Number(invoice.dataset.walletBalance);
    const remaining = balance - Number(invoice.dataset.total);
    submit.disabled = wallet && (invoice.dataset.walletCurrency !== checkout.dataset.currency || remaining < 0);
    checkout.querySelector('[data-balance]').textContent = wallet
      ? 'Available wallet balance: ' + invoice.dataset.walletCurrency + ' ' + balance.toFixed(2) +
        (submit.disabled ? ' · Insufficient eligible balance' : ' · After payment: ' + remaining.toFixed(2))
      : simulated ? 'Demo checkout uses simulated funds.' : 'Pay your rider after the trip.';
    submit.textContent = wallet ? 'Confirm wallet payment and booking' :
      simulated ? 'Confirm simulated payment and booking' : 'Confirm booking with cash';
  }
  method.addEventListener('change', updateCheckout);
  updateCheckout();
})();
