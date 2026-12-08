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
    controls.forEach(control => { control.disabled = true; });
    ui.text($('#demo-checkout-status'), 'Processing demo payment…');
    try {
      await checkoutTask({demo_channel:channel, demo_outcome:outcome});
      const resolve = checkoutResolve; checkoutResolve = null;
      checkoutDialog.close(); resolve?.(true);
    } catch (error) {
      ui.text($('#demo-checkout-status'), error.message || 'Unable to finish demo payment. Please try again.');
    } finally {
      checkoutBusy = false; controls.forEach(control => { control.disabled = false; });
    }
  });
  window.NoriDemoCheckout = demoCheckout;
  for (const form of document.querySelectorAll('form[data-offer-payment]')) {
    form.addEventListener('submit', async event => {
      if (form.elements.method.value !== 'SSL_DEMO') return;
      event.preventDefault();
      const details = {amount: form.dataset.offerPayment, currency: form.dataset.currency, purpose: 'Prepay your offered ride'};
      const fields = new FormData(form);
      await demoCheckout(details, async payment => {
        fields.set('channel', payment.demo_channel);
        fields.set('demo_outcome', payment.demo_outcome);
        const response = await fetch(form.action, {method: 'POST', body: fields, headers: {Accept: 'application/json'}});
        const result = await response.json();
        if (!response.ok || !result.id) throw new Error(result.detail || 'Unable to confirm this booking.');
        location.assign('/app/?ride=' + encodeURIComponent(result.id));
      });
    });
  }
})();
