(() => {
  const ui = window.NoriUI;
  const button = document.getElementById('print-receipt');
  if (!button || button.disabled) return;
  ui.hide(button, false);
  button.addEventListener('click', () => window.print());
  if (new URLSearchParams(location.search).get('print') === '1') {
    window.addEventListener('load', () => window.print(), {once: true});
  }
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
    invoice.querySelector('[data-invoice-method]').textContent = method.selectedOptions[0].text;
    const balance = Number(invoice.dataset.walletBalance);
    const remaining = balance - Number(invoice.dataset.total);
    submit.disabled = wallet && (invoice.dataset.walletCurrency !== checkout.dataset.currency || remaining < 0);
    checkout.querySelector('[data-balance]').textContent = wallet
      ? 'Available wallet balance: ' + invoice.dataset.walletCurrency + ' ' + balance.toFixed(2) +
        (submit.disabled ? ' · Insufficient eligible balance' : ' · After payment: ' + remaining.toFixed(2))
      : simulated ? 'Demo checkout uses simulated funds.' : 'Pay your rider after the trip.';
    submit.textContent = wallet ? 'Confirm wallet payment and booking' :
      simulated ? 'Continue to payment' : method.value === 'CARD' ? 'Book with card payment after trip' : 'Confirm booking with cash';
  }
  method.addEventListener('change', updateCheckout);
  updateCheckout();
  if (!checkout.dataset.quote) return;
  let draft;
  try { draft = JSON.parse(sessionStorage.getItem('nori-invoice-booking')); } catch (_) { return; }
  if (draft?.quote_id !== checkout.dataset.quote || draft.promo_code !== (new URLSearchParams(location.search).get('coupon') || '')) return;
  checkout.hidden = false;
  const error = checkout.querySelector('[data-payment-error]');
  checkout.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    method.disabled = true;
    error.textContent = '';
    const paymentMethod = method.value;
    const reserve = Boolean(draft.scheduled_for);
    const book = async demo => {
      const response = await fetch(reserve ? '/api/rides/schedule/' : '/api/rides/', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': checkout.elements.csrfmiddlewaretoken.value},
        body: JSON.stringify({...draft, payment_method: paymentMethod, ...demo})
      });
      const result = await response.json();
      if (!response.ok || !result.id) throw new Error(result.detail || Object.values(result).flat().join(' ') || 'Booking could not be confirmed.');
      location.assign(['WALLET', 'SSL_DEMO'].includes(paymentMethod) ? '/app/quotes/' + draft.quote_id + '/confirmation/' : reserve ? '/app/#history' : '/app/?ride=' + encodeURIComponent(result.id));
      sessionStorage.removeItem('nori-invoice-booking');
    };
    try {
      if (['WALLET', 'SSL_DEMO'].includes(paymentMethod)) {
        await window.NoriDemoCheckout({method: paymentMethod, reference: draft.quote_id, wallet: {balance: invoice.dataset.walletBalance, currency: invoice.dataset.walletCurrency}, amount: invoice.dataset.total, currency: checkout.dataset.currency,
          rows: [['Pickup', checkout.dataset.pickup], ['Destination', checkout.dataset.destination]],
          purpose: reserve ? 'Prepay your Nori reservation' : 'Prepay your Nori ride'}, book);
      } else {
        await book({});
      }
    } catch (failure) { error.textContent = failure.message; }
    finally { method.disabled = false; updateCheckout(); }
  });
})();
