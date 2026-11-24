// แท็บ + ตัวกรอง + เรียงตามหัวคอลัมน์ + ค่าทดลอง (ฝั่ง browser) — ไม่มี inline script (CSP script-src 'self')
(function () {
  'use strict';
  var live = document.getElementById('live');
  var filters = document.getElementById('filters');
  var q = document.getElementById('f-q');
  var selStatus = document.getElementById('f-status');
  var selType = document.getElementById('f-type');
  var selAbc = document.getElementById('f-abc');
  var count = document.getElementById('f-count');
  var form = document.getElementById('plan-params');
  var exportLink = document.getElementById('export-link');
  var STORE = 'pharmacyStockTab';
  var sorts = {};                                   // id ตาราง → { col, dir }

  function storeGet() { try { return sessionStorage.getItem(STORE); } catch (e) { return null; } }
  function storeSet(v) { try { sessionStorage.setItem(STORE, v); } catch (e) { /* ไม่มี storage ก็ใช้ต่อได้ */ } }

  // ── แท็บ ──
  function setTab(name) {
    live.setAttribute('data-tab', name);
    document.querySelectorAll('.tab').forEach(function (b) {
      var on = b.getAttribute('data-tab') === name;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    filters.hidden = (name === 'overview');
    storeSet(name);
    applyFilters();
  }

  // ── ตัวกรอง ──
  function fillOptions(select, values) {
    var current = select.value;
    while (select.options.length > 1) select.remove(1);
    values.forEach(function (v) {
      var o = document.createElement('option');
      o.value = v; o.textContent = v;
      select.appendChild(o);
    });
    select.value = values.indexOf(current) >= 0 ? current : '';
  }

  function rebuildOptions() {
    var statuses = [], types = [], abcs = [];
    live.querySelectorAll('#plan-table tbody tr').forEach(function (tr) {
      var s = tr.getAttribute('data-status'), t = tr.getAttribute('data-type'), a = tr.getAttribute('data-abc');
      if (s && statuses.indexOf(s) < 0) statuses.push(s);
      if (t && types.indexOf(t) < 0) types.push(t);
      if (a && abcs.indexOf(a) < 0) abcs.push(a);
    });
    fillOptions(selStatus, statuses);
    fillOptions(selType, types.sort());
    fillOptions(selAbc, abcs.sort());
  }

  function applyFilters() {
    var tab = live.getAttribute('data-tab');
    if (tab === 'overview') return;
    var table = live.querySelector(tab === 'plan' ? '#plan-table' : '#stock-table');
    if (!table) return;
    var text = (q.value || '').trim().toLowerCase();
    var status = selStatus.value, type = selType.value, abc = selAbc.value;
    selStatus.hidden = selAbc.hidden = (tab !== 'plan');      // ตารางยอดคงเหลือไม่มีคอลัมน์สถานะ/ABC
    var shown = 0, total = 0;
    table.querySelectorAll('tbody tr').forEach(function (tr) {
      total += 1;
      var ok = (!text || tr.getAttribute('data-name').indexOf(text) >= 0) &&
               (!status || tab !== 'plan' || tr.getAttribute('data-status') === status) &&
               (!abc || tab !== 'plan' || tr.getAttribute('data-abc') === abc) &&
               (!type || tr.getAttribute('data-type') === type);
      tr.hidden = !ok;
      if (ok) shown += 1;
    });
    count.textContent = shown + ' / ' + total + ' รายการ';
  }

  // ── เรียงตามหัวคอลัมน์ (คลิกครั้งแรกน้อย→มาก, ครั้งถัดไปสลับ) ──
  function cellValue(tr, col) {
    var c = tr.cells[col];
    return c ? c.getAttribute('data-v') : '';
  }

  function sortTable(table, col, type, dir) {
    var tbody = table.tBodies[0];
    var rows = Array.prototype.slice.call(tbody.rows);
    var sign = dir === 'asc' ? 1 : -1;
    rows.sort(function (a, b) {
      var x = cellValue(a, col) || '', y = cellValue(b, col) || '';
      if (type === 'text') return sign * x.localeCompare(y, 'th');
      var nx = x === '' ? NaN : parseFloat(x), ny = y === '' ? NaN : parseFloat(y);
      if (isNaN(nx) && isNaN(ny)) return 0;
      if (isNaN(nx)) return 1;                       // ค่าว่างอยู่ท้ายเสมอ
      if (isNaN(ny)) return -1;
      return sign * (nx - ny);
    });
    rows.forEach(function (r) { tbody.appendChild(r); });
    table.querySelectorAll('thead th').forEach(function (th, i) {
      th.classList.toggle('sort-asc', i === col && dir === 'asc');
      th.classList.toggle('sort-desc', i === col && dir === 'desc');
    });
  }

  function reapplySorts() {
    Object.keys(sorts).forEach(function (id) {
      var table = document.getElementById(id);
      var s = sorts[id];
      if (table && s) sortTable(table, s.col, s.type, s.dir);
    });
  }

  live.addEventListener('click', function (e) {
    var th = e.target.closest('th[data-sort]');
    if (!th) return;
    var table = th.closest('table');
    var col = Array.prototype.indexOf.call(th.parentNode.children, th);
    var prev = sorts[table.id];
    var dir = prev && prev.col === col && prev.dir === 'asc' ? 'desc' : 'asc';
    var type = th.getAttribute('data-sort');
    sorts[table.id] = { col: col, dir: dir, type: type };
    sortTable(table, col, type, dir);
  });

  // ── ค่าทดลอง: เก็บไว้ใน URL (รีเฟรช/แชร์ลิงก์ได้ค่าเดิม) และใส่ในลิงก์ส่งออก Excel ──
  function paramInputs() { return form ? form.querySelectorAll('input[name]') : []; }

  function isDefault() {
    return Array.prototype.every.call(paramInputs(), function (i) {
      return i.value === i.getAttribute('data-default');
    });
  }

  function syncLinks() {
    if (!form) return;
    var qs = new URLSearchParams();
    paramInputs().forEach(function (i) { qs.set(i.name, i.value); });
    var tail = isDefault() ? '' : '?' + qs.toString();
    if (exportLink) exportLink.setAttribute('href', form.getAttribute('data-export') + tail);
    try { history.replaceState(null, '', location.pathname + tail); } catch (e) { /* ไม่เปลี่ยน URL ก็ใช้ต่อได้ */ }
  }

  if (form) {
    form.addEventListener('input', syncLinks);
    document.addEventListener('click', function (e) {
      if (!e.target.closest('[data-reset-params]')) return;
      paramInputs().forEach(function (i) { i.value = i.getAttribute('data-default'); });
      syncLinks();
      if (window.htmx) window.htmx.trigger(form, 'input');
    });
  }

  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () { setTab(b.getAttribute('data-tab')); });
  });
  [q, selStatus, selType, selAbc].forEach(function (el) {
    el.addEventListener(el === q ? 'input' : 'change', applyFilters);
  });

  // คลิกการ์ดสถานะ → ไปแท็บวางแผนเบิกพร้อมกรองสถานะนั้น
  live.addEventListener('click', function (e) {
    var go = e.target.closest('[data-goto-tab]');
    if (go) { setTab(go.getAttribute('data-goto-tab')); window.scrollTo(0, 0); return; }
    var card = e.target.closest('[data-filter-status]');
    if (!card) return;
    setTab('plan');
    selStatus.value = card.getAttribute('data-filter-status');
    applyFilters();
  });

  // หลัง HTMX สลับข้อมูลใหม่ ให้คงแท็บ ตัวกรอง และการเรียงเดิมไว้
  document.body.addEventListener('htmx:afterSwap', function () { rebuildOptions(); reapplySorts(); applyFilters(); });

  rebuildOptions();
  syncLinks();
  var saved = storeGet();
  setTab(saved === 'plan' || saved === 'stock' ? saved : 'overview');
})();
