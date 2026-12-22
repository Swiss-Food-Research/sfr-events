/* Pop-up in Radicle's Funding Finder: someone who is signed in but is not a member buys access to the funding schemes
   with TWINT. Loaded only when config/funding_list.json says published. Radicle's reader (app.js) asks who may read
   what (check) and opens the pop-up (open). Access opens on our server when Payrexx reports the payment; this script
   only asks until it has. */
(function () {
  'use strict';
  var FN = window.SFR_EVENTS.supabaseUrl + '/functions/v1/funding-list?path=';
  var result = new URLSearchParams(location.search).get('payment');

  // Payrexx sends the buyer back here. Inside the pop-up's own frame, tell the page around it and stop.
  if (result && window.parent !== window) {
    window.parent.postMessage({ sfrPayment: result }, location.origin);
    document.body.textContent = '';
    window.SFRUnlock = { framed: true };
    return;
  }
  if (result) history.replaceState(null, '', location.pathname + '#/funding-finder');

  var $ = function (id) { return document.getElementById(id); };
  var dialog = $('fl'), form = $('fl-form'), message = $('fl-message'), pay = $('fl-pay');
  var frame = $('fl-frame'), waiting = $('fl-wait');
  var offer = null, session = null, opened = null, timer = null, polls = 0;

  var ERRORS = {
    name: 'Please enter your name.',
    company: 'Please enter your company.',
    terms: 'Please accept the terms.',
    closed: 'The funding schemes are not on sale at the moment.',
    busy: 'Too many orders in a short time. Please try again in an hour.',
    price: 'The price has changed. Please check it and order again.',
    sign_in: 'Your sign-in has expired. Please sign in again.',
    other: 'The payment page could not be opened. Nothing was charged. Please try again later.'
  };
  function say(text, error) { message.textContent = text || ''; message.classList.toggle('error', !!error); }
  function call(path, body) {
    var h = session ? { Authorization: 'Bearer ' + session.access_token } : {};
    if (body) h['Content-Type'] = 'application/json';
    return fetch(FN + path, { method: body ? 'POST' : 'GET', headers: h, body: body ? JSON.stringify(body) : undefined })
      .then(function (r) { return r.json(); });
  }

  /** The offer and, for a session, its access: 'member', 'buyer' or 'none'. */
  function check(s) {
    session = s;
    return call('/offer').then(function (o) {
      if (typeof o.price !== 'string') throw new Error('offer');
      offer = o;
      return o;
    });
  }

  function step(name) {       // 'form', 'frame' (the payment page) or 'wait'
    form.hidden = name !== 'form';
    frame.hidden = name !== 'frame';
    waiting.hidden = name !== 'wait';
    if (name !== 'frame') frame.replaceChildren();
    dialog.classList.toggle('is-paying', name === 'frame');
  }
  function stop() { clearTimeout(timer); timer = null; }

  // Ask every 1.5 seconds whether the payment has been reported.
  function poll() {
    stop();
    check(session).then(function (o) { return o.access; }, function () { return 'none'; }).then(function (access) {
      if (!dialog.open) return;
      if (access === 'buyer' || access === 'member') { stop(); dialog.close(); opened(true); return; }
      if (--polls > 0) { timer = setTimeout(poll, 1500); return; }
      if (!waiting.hidden) waiting.textContent = 'TWINT has not confirmed the payment yet. We will email you as soon as it does. You can close this window.';
    });
  }
  function wait() {
    waiting.textContent = 'Payment received. Opening the funding schemes ...';
    step('wait'); polls = 60; poll();
  }
  function back(outcome) {
    if (outcome === 'done') { wait(); return; }
    stop(); pay.disabled = false; step('form');
    say(outcome === 'cancelled' ? 'You cancelled the payment. Nothing was charged.'
      : 'The payment did not go through. Nothing was charged. Please try again.', true);
  }

  function draw() {
    $('fl-count').textContent = offer.programmes;
    $('fl-price').textContent = offer.price;
    $('fl-terms-price').textContent = offer.price + ', including ' + offer.vat_percent + '% VAT';
    $('fl-months').textContent = $('fl-terms-months').textContent = offer.months + (offer.months === 1 ? ' month' : ' months');
    $('fl-email').textContent = session.user.email;
    pay.textContent = 'Pay ' + offer.price + ' with TWINT';
  }

  /** Shows the pop-up. onOpened runs once the access is open. */
  function open(s, onOpened) {
    session = s; opened = onOpened;
    draw(); say(''); pay.disabled = false; step('form');
    if (!dialog.open) dialog.showModal();
    if (result) { var r = result; result = null; back(r); }        // back from the payment page on a phone
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var e = form.elements, phone = window.matchMedia('(pointer: coarse)').matches;
    pay.disabled = true;
    say('Opening TWINT ...');
    call('/order', { name: e.name.value, company: e.company.value, terms: e.terms.checked, price_rappen: offer.price_rappen })
      .then(function (b) {
        if (/^https:\/\//.test(b.link || '')) {
          // a phone needs the whole window, so that the payment page can switch to the TWINT app
          if (phone) { location.href = b.link; return; }
          var f = document.createElement('iframe');
          f.src = b.link; f.title = 'Payment with TWINT'; f.allow = 'payment *';
          step('frame'); frame.appendChild(f);
          polls = 2400; poll();                                    // as long as the payment page is valid: one hour
          return;
        }
        pay.disabled = false;
        if (b.detail === 'open') { wait(); return; }
        say(ERRORS[b.field || b.detail] || ERRORS.other, true);
        if (b.field && e[b.field]) e[b.field].focus();
        if (b.detail === 'price') check(session).then(draw);
      }).catch(function () { pay.disabled = false; say(ERRORS.other, true); });
  });
  window.addEventListener('message', function (ev) {
    var f = frame.querySelector('iframe');
    if (ev.origin !== location.origin || !f || ev.source !== f.contentWindow || !ev.data) return;
    if (ev.data.sfrPayment) back(ev.data.sfrPayment);
  });
  // the Back button of a phone returns to a page kept in memory
  window.addEventListener('pageshow', function (ev) { if (ev.persisted) { pay.disabled = false; say(''); } });
  dialog.addEventListener('close', function () { stop(); step('form'); });

  window.SFRUnlock = { check: check, open: open, returned: !!result,
    update: function (s) { session = s; if (!s && dialog.open) dialog.close(); } };
})();
