(() => {
  const $ = selector => document.querySelector(selector);
  if (!$('#demo-checkout')) return;
  const ui = window.NoriUI;
  let checkoutTask, checkoutResolve, checkoutBusy = false;
  function demoCheckout(details, task) {
    const dialog = $('#demo-checkout');
    if (dialog.open) return Promise.reject(new Error('Finish the open demo checkout first.'));
    checkoutTask = task;
    $('#demo-checkout-form').reset();
    ui.text($('#demo-checkout-purpose'), details.purpose);
    ui.text($('#demo-checkout-amount'), `${details.currency} ${Number(details.amount).toFixed(2)}`);
    ui.text($('#demo-checkout-status'), '');
    const wallet = details.method === 'WALLET';
    const money = value => details.currency + ' ' + Number(value).toFixed(2);
    const summary = $('#checkout-details');
    summary.replaceChildren();
    function row(label, value) {
      if (value == null || value === '') return;
      const group = document.createElement('div');
      const term = document.createElement('dt');
      const description = document.createElement('dd');
      term.textContent = label;
      description.textContent = value;
      group.append(term, description);
      summary.append(group);
    }
    row('Payment method', wallet ? 'Nori Wallet' : 'SSLCommerz demo');
    row('Booking reference', details.reference);
    for (const [label, value] of details.rows || []) row(label, value);
    let insufficient = false;
    if (wallet) {
      const balance = details.wallet;
      insufficient = balance.currency !== details.currency || Number(balance.balance) < Number(details.amount);
      row('Available balance', balance.currency + ' ' + balance.balance);
      if (!insufficient) row('After payment', money(Number(balance.balance) - Number(details.amount)));
      if (insufficient) ui.text($('#demo-checkout-status'), 'Balance unavailable for this fare. Close checkout to top up or choose another method.');
    }
    dialog.dataset.method = wallet ? 'wallet' : 'gateway';
    dialog.querySelector('.checkout-progress').hidden = !details.reference;
    dialog.querySelector('.gateway-options').hidden = wallet;
    dialog.querySelector('.demo-test-actions').hidden = wallet;
    const confirm = dialog.querySelector('[data-outcome="SUCCESS"]');
    confirm.disabled = insufficient;
    confirm.textContent = wallet ? 'Pay with Nori Wallet' : 'Confirm demo payment';
    dialog.showModal();
    return new Promise(resolve => { checkoutResolve = resolve; });
  }
  const checkoutDialog = $('#demo-checkout');
  $('#close-demo-checkout').addEventListener('click', () => { if (!checkoutBusy) checkoutDialog.close(); });
  checkoutDialog.addEventListener('cancel', event => { if (checkoutBusy) event.preventDefault(); });
  checkoutDialog.addEventListener('close', () => {
    checkoutResolve?.(false); checkoutResolve = null; checkoutTask = null;
  });
  $('#demo-checkout-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (checkoutBusy || !checkoutTask) return;
    checkoutBusy = true;
    const channel = new FormData(event.currentTarget).get('channel');
    const outcome = event.submitter?.dataset.outcome || 'SUCCESS';
    const controls = checkoutDialog.querySelectorAll('button, input');
    checkoutDialog.setAttribute('aria-busy', 'true');
    controls.forEach(control => { control.disabled = true; });
    ui.text($('#demo-checkout-status'), 'Processing demo payment…');
    try {
      await checkoutTask(checkoutDialog.dataset.method === 'wallet' ? {} : {demo_channel:channel, demo_outcome:outcome});
      const resolve = checkoutResolve; checkoutResolve = null;
      checkoutDialog.close(); resolve?.(true);
    } catch (error) {
      ui.text($('#demo-checkout-status'), error.message || 'Unable to finish demo payment. Please try again.');
    } finally {
      checkoutBusy = false;
      checkoutDialog.removeAttribute('aria-busy');
      controls.forEach(control => { control.disabled = false; });
    }
  });
  window.NoriDemoCheckout = demoCheckout;
  for (const form of document.querySelectorAll('form[data-offer-payment]')) {
    form.addEventListener('submit', async event => {
      const method = form.elements.method.value;
      if (!['WALLET', 'SSL_DEMO'].includes(method)) return;
      event.preventDefault();
      const details = {amount: form.dataset.offerPayment, currency: form.dataset.currency, purpose: 'Prepay your offered ride'};
      const fields = new FormData(form);
      details.reference = form.elements.confirm_offer.value;
      details.rows = [['Pickup', form.dataset.pickup], ['Destination', form.dataset.destination]];
      details.method = method;
      try {
        if (method === 'WALLET') {
          const response = await fetch('/api/payments/wallet/');
          if (!response.ok) throw new Error('Unable to load wallet balance.');
          details.wallet = await response.json();
        }
        await demoCheckout(details, async payment => {
          if (payment.demo_channel) fields.set('channel', payment.demo_channel);
          if (payment.demo_outcome) fields.set('demo_outcome', payment.demo_outcome);
          const response = await fetch(form.action, {method: 'POST', body: fields, headers: {Accept: 'application/json'}});
          const result = await response.json();
          if (!response.ok || !result.id) throw new Error(result.detail || 'Unable to confirm this booking.');
          location.assign('/app/quotes/' + encodeURIComponent(result.quote_id) + '/confirmation/');
        });
      } catch (error) { form.querySelector('[data-payment-error]').textContent = error.message; }
    });
  }
})();
