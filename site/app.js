/* Off-Hours Ledger page: plain JS, no build step, no API key. Reads the
   derived JSON the hourly job commits to the repo; falls back to the
   bundled sample in fixture/ only when that fetch fails. */
(function () {
  'use strict';
  var RAW = 'https://raw.githubusercontent.com/Tharun2075/off-hours-ledger/main/data/derived/';
  var REPO = 'https://github.com/Tharun2075/off-hours-ledger';
  var STALE_MIN = 45;
  var PAGE = 50;
  var SAMPLE_DETAIL = { 2: 1, 3: 1, 4: 1, 6: 1, 7: 1, 8: 1, 9: 1, 14: 1 };

  var S = { base: RAW, sample: false, fetchedAt: null, summary: null, assets: [],
            q: '', type: '', sortK: null, sortDir: 1, page: 0, cache: {}, errors: [] };
  var $ = function (id) { return document.getElementById(id); };

  // ---------- helpers ----------
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k];
      else if (k === 'cls') n.className = attrs[k];
      else n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c != null) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function icon(id) {
    var s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    s.setAttribute('class', 'ic'); s.setAttribute('aria-hidden', 'true');
    var u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    u.setAttribute('href', '#' + id); s.appendChild(u); return s;
  }
  function pct(v) { return v == null ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(2) + '%'; }
  function rate(v) { return v == null ? '—' : Math.round(v * 100) + '%'; }
  function utc(ts) {
    if (!ts) return '—';
    var d = new Date(ts);
    return d.toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
  }
  function hhmm(d) { return d.toISOString().slice(11, 16) + ' UTC'; }
  function dayLabel(f) {
    var d = new Date(f + 'T12:00:00Z');
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  }
  function thou(n) { return n == null ? '—' : Number(n).toLocaleString('en-US'); }
  // "27–30 Nov", or "30 Oct – 2 Nov" across a month end
  function span(f, m) {
    if (!m) return dayLabel(f);
    var a = dayLabel(f), b = dayLabel(m);
    // U+2060 word joiners and U+00A0 keep "27–30 Nov" on one line: browsers may break after an en dash
    return a.split(' ')[1] === b.split(' ')[1] ? a.split(' ')[0] + '\u2060–\u2060' + b.replace(' ', '\u00a0')
      : a.replace(' ', '\u00a0') + '\u00a0– ' + b.replace(' ', '\u00a0');
  }
  // A number that opens the receipt drawer. `src` is a list of receipt ids
  // or a function returning a promise of one.
  function num(text, what, src, cls) {
    var b = el('button', { type: 'button', cls: 'n' + (cls ? ' ' + cls : ''), text: text,
                           'aria-label': text + ': show the API call behind this number' });
    b.addEventListener('click', function () { openDrawer(what, src, b); });
    return b;
  }
  function status(v) {
    if (v === true) return el('span', { cls: 'st stuck' }, [icon('i-stuck'), 'stuck']);
    if (v === false) return el('span', { cls: 'st faded' }, [icon('i-faded'), 'faded']);
    return el('span', { cls: 'st none' }, [icon('i-none'), 'no data']);
  }

  function getJSON(path) {
    if (S.cache[path]) return S.cache[path];
    // the bundled sample carries hourly detail for these assets only; skip the request for the rest
    var m = S.sample && /^asset\/(\d+)\.json$/.exec(path);
    if (m && !SAMPLE_DETAIL[m[1]]) return Promise.reject(new Error('not in sample: ' + path));
    var p = fetch(S.base + path, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + path);
      return r.json();
    });
    S.cache[path] = p;
    p.catch(function () { delete S.cache[path]; });
    return p;
  }

  function load() {
    return getJSON('summary.json').catch(function () {
      S.base = 'fixture/'; S.sample = true; S.cache = {};
      return getJSON('summary.json');
    }).then(function (sum) {
      S.fetchedAt = new Date(); S.summary = sum;
      return Promise.all([
        getJSON('assets.json').catch(function (e) { S.errors.push('assets'); return []; }),
        getJSON('issuers.json').catch(function (e) { S.errors.push('issuers'); return null; })
      ]).then(function (r) { S.assets = r[0] || []; S.issuers = r[1]; });
    }).then(function () {
      // optional: the venue block shows nothing when this file is missing
      return getJSON('venues.json').then(function (v) { S.venues = v; }, function () { S.venues = null; });
    }).then(function () {
      return getJSON('wrappers.json').then(function (w) { S.wrappers = w; }, function () { S.wrappers = null; });
    });
  }

  // ---------- hero ----------
  function renderHero() {
    var s = S.summary, h = s.header || {}, o = s.overall || {};
    var head = $('headline'), sub = $('sub');
    head.textContent = ''; sub.textContent = '';
    var hdrSrc = h.receipt_id ? [h.receipt_id] : [];
    var wk = s.weekends || [];
    if (s.market_state === 'open') {
      $('state').textContent = 'US stock market open' + (s.state_since ? ' since ' + utc(s.state_since) : '') + '.';
      var last = wk[wk.length - 1] || {};
      var n = last.n_scored != null ? last.n_scored : (last.n_assets || 0);
      var k = last.n_stuck != null ? last.n_stuck : (last.stick_rate == null ? null : Math.round(last.stick_rate * n));
      head.append('Last weekend (' + span(last.friday, last.monday) + '): ',
        num(k == null ? '—' : thou(k), 'Moves that stuck last weekend', hdrSrc, 'big'),
        ' of ' + thou(n) + ' moves stuck (' + rate(last.stick_rate) + ').');
    } else {
      $('state').textContent = 'US stock market closed' + (s.next_open ? '. Opens ' + utc(s.next_open) : '') + '.';
      head.append(num(String(h.n_away_1pct), 'Securities more than 1% from Friday’s close', hdrSrc, 'big'),
        ' tokenized securities trading more than 1% away from Friday’s close');
    }
    sub.append('Over all ', num(thou(o.n_weekends), 'Weekends recorded', hdrSrc), ' recorded weekends: ',
      num(thou(o.n_asset_weekends), 'Asset-weekends recorded', hdrSrc), ' moves, ',
      num(rate(o.stick_rate), 'Share of weekend moves that stuck', hdrSrc),
      ' held into Monday’s first hour. Typical weekend move: ',
      num(o.median_abs_drift_pct == null ? '—' : o.median_abs_drift_pct.toFixed(2) + '%', 'Median absolute weekend drift', hdrSrc), '.');
    var nt = s.weeknights;
    if (nt && nt.n_scored) {
      var ntSrc = nt.receipt_id ? [nt.receipt_id] : [];
      sub.append(' Weeknights, kept separate (' + thou(nt.n_nights) + ' nights): ',
        num(thou(nt.n_stuck), 'Overnight moves that held', ntSrc),
        ' of ' + thou(nt.n_scored) + ' overnight moves held (' + rate(nt.stick_rate) + '); typical overnight move ',
        num(nt.median_abs_drift_pct == null ? '—' : nt.median_abs_drift_pct.toFixed(2) + '%', 'Median absolute overnight drift', ntSrc), '.');
    }
    renderFlags();
  }

  function renderFlags() {
    var f = $('flags'), h = (S.summary && S.summary.header) || {};
    f.textContent = '';
    if (S.fetchedAt) f.append(el('span', null, [icon('i-clock'), ' Fetched ' + hhmm(S.fetchedAt)]));
    var asOf = h.as_of || (S.summary && S.summary.generated_at);
    if (asOf) f.append(el('span', { text: 'Data as of ' + utc(asOf) }));
    var age = asOf ? (Date.now() - new Date(asOf).getTime()) / 60000 : Infinity;
    if (age > STALE_MIN) f.append(el('span', { cls: 'chip warn', title: 'Data is more than ' + STALE_MIN + ' minutes old' }, [icon('i-clock'), 'stale']));
    if (S.sample) f.append(el('span', { cls: 'chip info', title: 'Live data could not be fetched; showing the bundled sample' }, [icon('i-sample'), 'sample data']));
    var lf = h.last_fault;
    if (lf) {
      var why = { plan_locked: 'not in our plan', rate_limited: 'rate limited', daily_cap: 'daily cap reached',
        monthly_cap: 'monthly cap reached', ip_limit: 'IP limit', window_locked: 'outside the history window' }[lf.kind] || 'refused';
      var chip = el('button', { cls: 'chip warn', type: 'button', title: 'The newest CMC call at ' + utc(lf.ts) + ' was refused; numbers shown are from the last good data' },
        [icon('i-error'), 'last call refused: ' + why + ' (' + lf.error_code + '), showing last good data']);
      chip.addEventListener('click', function () { openDrawer('Refused CMC call', [lf.receipt_id], chip); });
      f.append(chip);
    }
    var ku = h.key_usage;
    if (ku && ku.month_limit) {
      var kc = el('button', { cls: 'chip info', type: 'button', title: 'From /v1/key/info at ' + utc(ku.ts) + ' (0 credits); resets ' + utc(ku.reset) },
        [icon('i-clock'), 'CMC credits this month: ' + thou(ku.month_used) + ' of ' + thou(ku.month_limit)]);
      kc.addEventListener('click', function () { openDrawer('CMC credit usage', [ku.receipt_id], kc); });
      f.append(kc);
    }
    var pl = h.plan;
    if (pl && pl.last_sample_at) {
      var planAge = (Date.now() - new Date(pl.last_sample_at).getTime()) / 60000;
      var pline = el('p', { cls: 'plan-line' + (planAge > STALE_MIN ? ' stale' : '') }, [
        'Running on the CoinMarketCap ' + pl.name + ' plan since ' + utc(pl.since).slice(0, 10) + ' \u00b7 last sample ']);
      var pt = el('button', { cls: 'linkish', type: 'button', title: 'Open the receipt of the newest sampler call' }, [hhmm(new Date(pl.last_sample_at))]);
      pt.addEventListener('click', function () { openDrawer('Newest sample', [pl.last_sample_receipt_id], pt); });
      pline.append(pt, ' \u00b7 ' + thou(pl.samples_last_24h) + ' samples in the last 24 h');
      if (planAge > STALE_MIN) pline.append(' ', el('span', { cls: 'chip warn', title: 'Newest sample is more than ' + STALE_MIN + ' minutes old' }, [icon('i-clock'), 'stale']));
      f.append(pline);
    }
    if (S.errors.length) f.append(el('span', { cls: 'chip err', title: 'Could not load: ' + S.errors.join(', ') }, [icon('i-error'), 'error loading ' + S.errors.join(', ')]));
  }

  // ---------- assets table ----------
  function assetReceipts(a) {
    return function () {
      return getJSON('asset/' + a.rwa_id + '.json').then(function (d) {
        var w = d.weekends || [];
        return (w[w.length - 1] || {}).receipt_ids || [];
      });
    };
  }
  function filtered() {
    var q = S.q.trim().toLowerCase();
    var rows = S.assets.filter(function (a) {
      if (S.type && a.asset_type !== S.type) return false;
      return !q || (a.symbol || '').toLowerCase().indexOf(q) >= 0 || (a.name || '').toLowerCase().indexOf(q) >= 0;
    });
    if (S.sortK) {
      var k = S.sortK, d = S.sortDir;
      rows = rows.slice().sort(function (x, y) {
        var a = x[k], b = y[k];
        if (a == null && b == null) return 0;
        if (a == null) return 1; if (b == null) return -1;   // missing always last
        if (typeof a === 'string') return d * a.localeCompare(b);
        return d * ((a > b) - (a < b));
      });
    }
    return rows;
  }
  function renderTable() {
    var rows = filtered(), body = $('arows');
    var pages = Math.max(1, Math.ceil(rows.length / PAGE));
    if (S.page >= pages) S.page = pages - 1;
    var start = S.page * PAGE, slice = rows.slice(start, start + PAGE);
    body.textContent = '';
    if (!slice.length) {
      body.append(el('tr', { cls: 'empty' }, [el('td', { colspan: '8', text: S.assets.length ? 'No security matches that search.' : 'No assets loaded.' })]));
    }
    slice.forEach(function (a) {
      var src = assetReceipts(a), lbl = a.symbol + ' ';
      body.append(el('tr', null, [
        el('td', null, [el('a', { href: '#/asset/' + a.rwa_id, text: a.symbol })]),
        el('td', { cls: 'c-name', text: a.name || '', title: a.name || '' }),
        el('td', { cls: 'type', text: a.asset_type === 'etf' ? 'ETF' : 'Stock' }),
        el('td', { cls: 'r' }, [num(String(a.n_weekends), lbl + 'weekends recorded', src)]),
        el('td', { cls: 'r' }, [num(rate(a.stick_rate), lbl + 'stick rate', src)]),
        el('td', { cls: 'r' }, [num(pct(a.last_drift_pct), lbl + 'last weekend drift', src)]),
        el('td', { cls: 'r' }, [num(pct(a.last_gap_pct), lbl + 'last Monday gap', src)]),
        el('td', null, [status(a.last_stuck)])
      ]));
    });
    $('pinfo').textContent = rows.length ? 'Showing ' + (start + 1) + '–' + (start + slice.length) + ' of ' + rows.length : 'Showing 0 of 0';
    $('prev').disabled = S.page === 0;
    $('next').disabled = S.page >= pages - 1;
    document.querySelectorAll('#atable th[data-k]').forEach(function (th) {
      if (th.dataset.k === S.sortK) th.setAttribute('aria-sort', S.sortDir > 0 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
  }
  function wireTable() {
    $('q').addEventListener('input', function (e) { S.q = e.target.value; S.page = 0; renderTable(); });
    document.querySelectorAll('.seg button').forEach(function (b) {
      b.addEventListener('click', function () {
        S.type = b.dataset.type; S.page = 0;
        document.querySelectorAll('.seg button').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
        renderTable();
      });
    });
    document.querySelectorAll('#atable th[data-k] button').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.parentNode.dataset.k;
        if (S.sortK === k) S.sortDir = -S.sortDir;
        else { S.sortK = k; S.sortDir = /^(symbol|name|asset_type)$/.test(k) ? 1 : -1; }
        S.page = 0; renderTable();
      });
    });
    $('prev').addEventListener('click', function () { S.page--; renderTable(); });
    $('next').addEventListener('click', function () { S.page++; renderTable(); });
  }

  // ---------- issuers ----------
  function renderIssuers() {
    var box = $('issuers-body'); box.textContent = '';
    var list = S.issuers;
    if (!list || !list.length) {
      box.append(el('p', { cls: 'msg', text: list == null && S.errors.indexOf('issuers') >= 0
        ? 'The issuer table could not be loaded.'
        : 'No issuer data yet: the sampler loads the issuer list once a day.' }));
      return;
    }
    var tb = el('tbody');
    list.forEach(function (r) {
      var d = r.detail, name = d && d.sample.length
        ? el('details', { cls: 'drill' }, [el('summary', { text: r.issuer_name }),
            el('p', { cls: 'note' }, [d.n_linked + ' linked tokens, first ' + d.sample.length + ': ' + d.sample.join(', ') + ' (receipt ',
              num(r.detail_receipt_id, r.issuer_name + ': linked tokens from the single-issuer call', [r.detail_receipt_id]), ')'])])
        : r.issuer_name;
      tb.append(el('tr', null, [
        el('td', null, [name]),
        el('td', { cls: 'r num', text: r.n_tokens == null ? '—' : String(r.n_tokens) }),
        el('td', { cls: 'r num', text: String(r.n_assets) }),
        el('td', { cls: 'r num', text: String(r.n_asset_weekends) }),
        el('td', { cls: 'r' }, [num(rate(r.stick_rate), r.issuer_name + ' stick rate (' + r.n_stuck + ' of ' + r.n_scored + ' scored)', r.receipt_ids || [])]),
        el('td', { cls: 'r num', text: r.median_abs_drift_pct == null ? '—' : r.median_abs_drift_pct.toFixed(2) + '%' })
      ]));
    });
    var head = el('tr', null, ['Issuer', 'Tokens (all)', 'Stocks tracked', 'Weekend moves', 'Stick rate', 'Typical move'].map(function (t, i) {
      return el('th', { scope: 'col', cls: i ? 'r' : '', text: t });
    }));
    box.append(el('div', { cls: 'tablewrap' }, [el('table', { cls: 'grid' }, [el('thead', null, [head]), tb])]));
  }

  // ---------- same stock, different wrapper ----------
  function renderWrappers() {
    var box = $('wrappers-body'); if (!box) return; box.textContent = '';
    var w = S.wrappers;
    if (!w || !(w.underlyings || []).length) {
      box.append(el('p', { cls: 'msg', text: 'No stock has two issuer tokens in the samples yet.' }));
      return;
    }
    if (!w.enough) box.append(el('p', { cls: 'note', text: 'Only ' + w.n_qualifying + ' stocks have two or more issuer tokens so far.' }));
    w.underlyings.forEach(function (u, k) {
      var tb = el('tbody');
      u.wrappers.forEach(function (t) {
        var src = [t.receipt_id].concat(t.weekend_receipt_ids || []);
        tb.append(el('tr', null, [
          el('td', { text: t.token_symbol || '—' }),
          el('td', { text: t.issuer_name || '—' }),
          el('td', { cls: 'r' }, [num(usd(t.price), t.token_symbol + ' latest price', src)]),
          el('td', { cls: 'r num', text: pct(t.vs_median_pct) }),
          el('td', { cls: 'r num', text: String(t.weekends_seen) }),
          el('td', { cls: 'r num', text: pct(t.mean_drift_pct) }),
          el('td', { cls: 'r num', text: rate(t.stick_rate) }),
          el('td', { cls: 'r num', text: pct(t.last_gap_pct) })
        ]));
      });
      var head = el('tr', null, ['Token', 'Issuer', 'Price', 'vs median', 'Weekends seen', 'Mean weekend drift', 'Stick rate', 'Last Monday gap'].map(function (h, i) {
        return el('th', { scope: 'col', cls: i > 1 ? 'r' : '', text: h });
      }));
      function held(h) { return h ? h.token_symbol + ' ' + h.n_stuck + '/' + h.n_scored : null; }
      var sum = el('summary', null, [
        el('span', { cls: 'wr-sym', text: u.symbol || String(u.rwa_id) }),
        el('span', { text: u.n_wrappers + ' wrappers' }),
        el('span', { cls: 'num', text: 'spread ' + pct(u.spread_min_pct) + ' to ' + pct(u.spread_max_pct) }),
        u.held_best ? el('span', { text: 'held best ' + held(u.held_best) + (u.held_worst ? ', worst ' + held(u.held_worst) : ', all equal') }) : null
      ]);
      var kids = [sum, el('div', { cls: 'tablewrap' }, [el('table', { cls: 'grid' }, [el('thead', null, [head]), tb])])];
      (u.not_compared || []).forEach(function (x) {
        kids.push(el('p', { cls: 'note wr-out' }, ['Not compared: ' + x.token_symbol + ' (' + x.issuer_name + ') at ',
          num(usd(x.price), x.token_symbol + ' latest price', [x.receipt_id]), ', ' + x.reason + '.']));
      });
      kids.push(el('p', { cls: 'note' }, [el('a', { href: '#/asset/' + u.rwa_id, text: (u.symbol || u.rwa_id) + ' weekend history' })]));
      var d = el('details', { cls: 'wr' }, kids);
      if (!k) d.open = true;
      box.append(d);
    });
    if (!w.underlyings.some(function (u) { return u.wrappers.some(function (t) { return t.weekends_seen; }); }))
      box.append(el('p', { cls: 'note', text: 'No weekend of per-token prices is recorded yet, so the weekend columns show —.' }));
  }

  // ---------- where it trades (per-venue prices; off until the plan allows market-pairs) ----------
  function usd(v) { return v == null ? '—' : '$' + v.toFixed(v < 10 ? 4 : 2); }
  function renderVenues() {
    var v = S.venues, anchor = $('issuers');
    if (!v || !anchor) return;
    if (v.status === 'plan_locked' && v.receipt_id) {
      anchor.append(el('p', { cls: 'note venue-lock' }, [
        'Per-venue prices need a higher CMC plan (' + (v.http || 403) + '/' + v.error_code + ', receipt ',
        num(v.receipt_id, 'market-pairs refused on the current plan', [v.receipt_id]), ')'].concat(v.map_receipt_id ? [
        '; the venue names they would join to are already loaded (' + v.n_exchanges + ' exchanges, receipt ',
        num(v.map_receipt_id, 'exchange names from /v1/exchange/map', [v.map_receipt_id]), ')'] : []).concat(['.'])));
      return;
    }
    if (v.status !== 'ok' || !(v.tokens || []).length) return;
    var tb = el('tbody');
    v.tokens.forEach(function (t) {
      var src = [t.receipt_id].concat(t.map_receipt_id ? [t.map_receipt_id] : []);
      var list = t.venues.slice(0, 4).map(function (x) { return x.venue + ' ' + usd(x.price); }).join(' · ')
        + (t.venues.length > 4 ? ' · +' + (t.venues.length - 4) + ' more' : '');
      tb.append(el('tr', null, [
        el('td', { text: t.symbol }),
        el('td', { cls: 'r num', text: String(t.n_venues) }),
        el('td', { cls: 'venue-list', text: list, title: list }),
        el('td', { cls: 'r' }, [t.spread_pct == null ? '—'
          : num(t.spread_pct.toFixed(2) + '%', t.symbol + ' spread across ' + t.n_venues + ' venues', src)]),
        el('td', { text: t.furthest ? t.furthest.venue + ' (' + (t.furthest.off_pct > 0 ? '+' : '')
          + t.furthest.off_pct.toFixed(2) + '%)' : '—' }),
        el('td', null, [num(t.receipt_id, t.symbol + ' market pairs', [t.receipt_id])])
      ]));
    });
    var head = el('tr', null, ['Token', 'Venues', 'Price per venue (USD)', 'Spread', 'Furthest from median', 'Receipt'].map(function (h, i) {
      return el('th', { scope: 'col', cls: i === 1 || i === 3 ? 'r' : '', text: h });
    }));
    var sec = el('section', { id: 'venues', cls: 'block', 'aria-labelledby': 'venues-h' }, [
      el('div', { cls: 'block-head' }, [el('h2', { id: 'venues-h', text: 'Where it trades' }),
        el('p', { cls: 'note', text: 'The 10 most-held tokens: the busiest USD pair on each venue. Spread is highest minus lowest price as a share of the median.' })]),
      el('div', { cls: 'tablewrap' }, [el('table', { cls: 'grid' }, [el('thead', null, [head]), tb])])]);
    anchor.after(sec);
  }

  // ---------- detail ----------
  var ro = null, swept = {};
  function renderDetail(id) {
    var sec = $('detail');
    sec.hidden = false; sec.textContent = '';
    var a = S.assets.filter(function (x) { return String(x.rwa_id) === String(id); })[0];
    sec.append(el('a', { cls: 'back', href: '#/assets', text: '← All securities' }));
    var h = el('div', { cls: 'd-head' }, [
      el('h2', { id: 'd-title', tabindex: '-1', text: a ? a.name : 'Security ' + id }),
      el('span', { cls: 'sym', text: a ? a.symbol + ' · ' + (a.asset_type === 'etf' ? 'ETF' : 'Stock') : '' })
    ]);
    sec.append(h);
    var body = el('div', null, [el('p', { cls: 'note', text: 'Loading hourly prices…' })]);
    sec.append(body);
    $('d-title').focus({ preventScroll: true });
    sec.scrollIntoView({ block: 'start' });
    getJSON('asset/' + id + '.json').then(function (d) {
      if (!a) { $('d-title').textContent = d.name; h.lastChild.textContent = d.symbol; }
      drawDetail(body, d);
    }).catch(function () {
      body.textContent = '';
      body.append(el('p', { cls: 'msg', text: S.sample
        ? 'No hourly series for this asset in the sample data. Eight assets carry one: try AAPL or another from the top of the table.'
        : 'The hourly series for this asset could not be loaded. Try again in a minute.' }));
    });
  }

  function drawDetail(body, d) {
    body.textContent = '';
    var wks = d.weekends || [];
    if (!wks.length) { body.append(el('p', { cls: 'msg', text: 'No weekends recorded for this asset yet.' })); return; }
    var cur = wks.length - 1;
    var picker = el('div', { cls: 'wk', role: 'group', 'aria-label': 'Weekend' });
    var chart = el('div', { cls: 'chart' });
    var stats = el('dl', { cls: 'stats' });
    wks.forEach(function (w, i) {
      var b = el('button', { type: 'button', 'aria-pressed': String(i === cur), text: dayLabel(w.friday) });
      b.addEventListener('click', function () {
        cur = i;
        picker.querySelectorAll('button').forEach(function (o, j) { o.setAttribute('aria-pressed', String(j === i)); });
        show();
      });
      picker.append(b);
    });
    if (d.info) {
      var bits = [d.info.industry, d.info.primary_exchange, (d.info.issuers || []).join(', ')].filter(Boolean);
      if (bits.length) body.append(el('p', { cls: 'note d-info' }, [num(bits.join(' · '), 'Reference data (info, issuers/list)', d.info.receipt_ids || [])]));
    }
    body.append(el('p', { cls: 'note', text: 'Pick the weekend (by its Friday):' }), picker, chart, stats);

    if (d.tokens && d.tokens.length) {
      var tb = el('tbody');
      d.tokens.forEach(function (t) {
        tb.append(el('tr', null, [
          el('td', { text: t.issuer_name }),
          el('td', { cls: 'num', text: t.token_symbol }),
          el('td', { cls: 'r' }, [num(t.price == null ? '—' : t.price.toFixed(2), t.token_symbol + ' latest price', t.receipt_id ? [t.receipt_id] : [])]),
          el('td', { cls: 'num', text: utc(t.last_updated) })
        ]));
      });
      var hr = el('tr', null, ['Issuer', 'Token', 'Price', 'Updated'].map(function (x, i) {
        return el('th', { scope: 'col', cls: i === 2 ? 'r' : '', text: x });
      }));
      body.append(el('div', { cls: 'd-tokens' }, [el('h3', { text: 'Tokens of this security' }),
        el('div', { cls: 'tablewrap' }, [el('table', { cls: 'grid' }, [el('thead', null, [hr]), tb])])]));
    }

    function show() {
      var w = wks[cur];
      drawChart(chart, w, d.rwa_id + '|' + w.friday);
      stats.textContent = '';
      var src = w.receipt_ids || [];
      [['Friday close', w.fri_close == null ? '—' : w.fri_close.toFixed(2), utc(w.fri_close_ts)],
       ['Before Monday open', w.pre_open == null ? '—' : w.pre_open.toFixed(2), utc(w.pre_open_ts)],
       ['Weekend drift', pct(w.drift_pct), 'pre-open vs Friday close'],
       ['Monday gap', pct(w.gap_pct), 'an hour after the open']].forEach(function (r) {
        stats.append(el('div', null, [el('dt', { text: r[0] }), el('dd', null, [num(r[1], r[0] + ' (' + r[2] + ')', src)])]));
      });
      stats.append(el('div', null, [el('dt', { text: 'Did it stick?' }), el('dd', null, [status(w.stuck)])]));
    }
    show();
    if (ro) ro.disconnect();
    if (window.ResizeObserver) {
      var lastW = chart.clientWidth;
      ro = new ResizeObserver(function () {
        if (Math.abs(chart.clientWidth - lastW) > 4) { lastW = chart.clientWidth; drawChart(chart, wks[cur], null); }
      });
      ro.observe(chart);
    }
  }

  function svgEl(tag, attrs) {
    var n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function drawChart(box, w, sweepKey) {
    box.textContent = '';
    var series = (w.series || []).map(function (p) { return [new Date(p[0]).getTime(), p[1]]; })
      .filter(function (p) { return p[1] != null && !isNaN(p[0]); });
    if (series.length < 2) { box.append(el('p', { cls: 'msg', text: 'Not enough hourly points for this weekend.' })); return; }
    var W = Math.max(300, box.clientWidth - 8), H = W < 560 ? 240 : 320;
    var m = { l: 56, r: 16, t: 28, b: 30 };
    var t0 = series[0][0], t1 = series[series.length - 1][0];
    var ys = series.map(function (p) { return p[1]; });
    [w.fri_close, w.pre_open, w.post_open].forEach(function (v) { if (v != null) ys.push(v); });
    var lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys), pad = (hi - lo) * 0.12 || hi * 0.01 || 1;
    lo -= pad; hi += pad;
    var X = function (t) { return m.l + (t - t0) / (t1 - t0) * (W - m.l - m.r); };
    var Y = function (v) { return m.t + (hi - v) / (hi - lo) * (H - m.t - m.b); };
    var svg = svgEl('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img',
      'aria-label': 'Hourly price from Friday close to Monday. Weekend drift ' + pct(w.drift_pct) + ', Monday gap ' + pct(w.gap_pct) + '.' });

    if (w.closed_band) {
      var b0 = Math.max(t0, new Date(w.closed_band.start).getTime()), b1 = Math.min(t1, new Date(w.closed_band.end).getTime());
      if (b1 > b0) {
        var band = svgEl('rect', { x: X(b0), y: m.t, width: X(b1) - X(b0), height: H - m.t - m.b, cls: 'band' });
        band.setAttribute('class', 'band' + (sweepKey && !swept[sweepKey] ? ' sweep' : ''));
        if (sweepKey) swept[sweepKey] = 1;
        svg.append(band);
        var bl = svgEl('text', { x: X(b0) + 8, y: m.t + 16, 'class': 'bandlbl' });
        bl.textContent = 'Stock market closed'; svg.append(bl);
      }
    }
    // y ticks
    for (var i = 0; i <= 3; i++) {
      var v = lo + (hi - lo) * i / 3, y = Y(v);
      svg.append(svgEl('line', { x1: m.l, x2: W - m.r, y1: y, y2: y, 'class': 'axis' }));
      var tx = svgEl('text', { x: m.l - 6, y: y + 4, 'text-anchor': 'end' });
      tx.textContent = v.toFixed(v >= 100 ? 0 : 2); svg.append(tx);
    }
    // day ticks at 00:00 UTC
    var day = new Date(t0); day.setUTCHours(24, 0, 0, 0);
    for (var t = day.getTime(); t < t1; t += 864e5) {
      var dx = svgEl('text', { x: X(t), y: H - 10, 'text-anchor': 'middle' });
      dx.textContent = new Date(t).toLocaleDateString('en-GB', { weekday: 'short', timeZone: 'UTC' });
      svg.append(dx);
    }
    svg.append(svgEl('polyline', { 'class': 'line', points: series.map(function (p) { return X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1); }).join(' ') }));

    function mark(ts, v, label, cls, anchor) {
      if (v == null || !ts) return;
      var x = X(Math.min(t1, Math.max(t0, new Date(ts).getTime()))), y = Y(v);
      svg.append(svgEl('line', { x1: x, x2: x, y1: y, y2: H - m.b, 'class': 'guide' }));
      svg.append(svgEl('circle', { cx: x, cy: y, r: 4.5, 'class': 'dot' + (cls ? ' ' + cls : '') }));
      var tl = svgEl('text', { x: x + (anchor === 'end' ? -8 : 8), y: y - 10, 'text-anchor': anchor, 'class': 'lbl' });
      tl.textContent = label; svg.append(tl);
    }
    mark(w.fri_close_ts, w.fri_close, 'Friday close', '', 'start');
    mark(w.post_open_ts, w.post_open, 'Monday open', 'mon', 'end');
    box.append(svg);
  }

  // ---------- receipt drawer ----------
  var opener = null;
  function openDrawer(what, src, from) {
    opener = from || document.activeElement;
    var body = $('dr-body');
    body.textContent = '';
    body.append(el('p', { cls: 'dr-what', text: what }));
    $('scrim').hidden = false; $('drawer').hidden = false;
    document.body.style.overflow = 'hidden';
    $('drawer').focus();
    var p = typeof src === 'function' ? src() : Promise.resolve(src || []);
    p.then(function (ids) {
      if (!ids || !ids.length) throw new Error('none');
      return Promise.all(ids.map(function (rid) {
        if (!/^[A-Za-z0-9_-]+$/.test(rid)) return { receipt_id: String(rid), _missing: true };
        return getJSON('receipts/' + rid + '.json').catch(function () { return { receipt_id: rid, _missing: true }; });
      }));
    }).then(function (rs) {
      rs.forEach(function (r) { body.append(receipt(r)); });
    }).catch(function () {
      body.append(el('p', { cls: 'msg', text: S.sample
        ? 'The sample data carries receipts for eight assets only. On live data every number links to the API call behind it.'
        : 'No receipt was recorded for this number.' }));
    });
  }
  function receipt(r) {
    if (r._missing) return el('p', { cls: 'msg', text: 'Receipt ' + r.receipt_id + ' could not be loaded.' });
    var rows = [['Endpoint', r.endpoint], ['Parameters', r.params ? JSON.stringify(r.params) : '—'],
      ['Called at', utc(r.ts)], ['HTTP', String(r.http)], ['error_code', String(r.error_code)],
      ['credit_count', String(r.credit_count)], ['Receipt', r.receipt_id]];
    var dl = el('dl', { cls: 'rc' }, rows.map(function (x) { return el('div', null, [el('dt', { text: x[0] }), el('dd', { text: x[1] == null ? '—' : x[1] })]); }));
    if (r.raw_url && r.raw_url.indexOf(RAW_OK) === 0) dl.append(el('div', null, [el('dt', { text: 'Raw response' }),
      el('dd', null, [el('a', { href: r.raw_url, target: '_blank', rel: 'noopener', text: 'Open the saved body' })])]));
    return dl;
  }
  function closeDrawer() {
    if ($('drawer').hidden) return;
    $('scrim').hidden = true; $('drawer').hidden = true;
    document.body.style.overflow = '';
    if (opener && document.contains(opener)) opener.focus();
  }
  function wireDrawer() {
    $('dr-close').addEventListener('click', closeDrawer);
    $('scrim').addEventListener('click', closeDrawer);
    document.addEventListener('keydown', function (e) {
      if ($('drawer').hidden) return;
      if (e.key === 'Escape') { e.preventDefault(); closeDrawer(); return; }
      if (e.key !== 'Tab') return;
      var f = $('drawer').querySelectorAll('button, a[href]');
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === $('drawer'))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
  }

  // ---------- theme ----------
  function wireTheme() {
    $('theme').addEventListener('click', function () {
      var root = document.documentElement;
      var cur = root.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
      var next = cur === 'dark' ? 'light' : 'dark';
      root.dataset.theme = next;
      try { localStorage.setItem('ohl-theme', next); } catch (e) {}
    });
  }

  var RAW_OK = 'https://raw.githubusercontent.com/Tharun2075/off-hours-ledger/';

  // ---------- routing ----------
  function route() {
    var h = location.hash || '#/';
    var m = h.match(/^#\/asset\/(\d+)$/);
    if (m) { renderDetail(m[1]); return; }
    $('detail').hidden = true;
    if (ro) { ro.disconnect(); ro = null; }
    var sec = { '#/assets': 'assets', '#/issuers': 'issuers', '#/wrappers': 'wrappers', '#/how': 'how', '#/feedback': 'feedback' }[h];
    if (sec) $(sec).scrollIntoView({ block: 'start' });
    else if (h === '#/') window.scrollTo(0, 0);
  }

  // ---------- boot ----------
  wireTable(); wireDrawer(); wireTheme();
  load().then(function () {
    renderHero(); renderTable(); renderIssuers(); renderVenues(); renderWrappers(); route();
    window.addEventListener('hashchange', route);
    setInterval(renderFlags, 60000);
  }).catch(function (e) {
    $('state').textContent = '';
    $('headline').textContent = 'The ledger could not be loaded.';
    $('sub').textContent = 'Neither the live data nor the bundled sample answered. Reload the page to try again.';
    S.errors.push('summary'); renderFlags();
  });
})();
