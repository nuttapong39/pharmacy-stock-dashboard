// แท็บ + ตัวกรองฝั่ง browser — ไม่มี inline script (CSP script-src 'self')
(function () {
  'use strict';
  var live = document.getElementById('live');
  var filters = document.getElementById('filters');
  var q = document.getElementById('f-q');
  var selStatus = document.getElementById('f-status');
  var selType = document.getElementById('f-type');
  var count = document.getElementById('f-count');
  var STORE = 'pharmacyStockTab';

  function storeGet() { try { return sessionStorage.getItem(STORE); } catch (e) { return null; } }
  function storeSet(v) { try { sessionStorage.setItem(STORE, v); } catch (e) { /* ไม่มี storage ก็ใช้ต่อได้ */ } }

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

  function fillOptions(select, values, keep) {
    var current = keep || select.value;
    while (select.options.length > 1) select.remove(1);
    values.forEach(function (v) {
      var o = document.createElement('option');
      o.value = v; o.textContent = v;
      select.appendChild(o);
    });
    select.value = values.indexOf(current) >= 0 ? current : '';
  }

  function rebuildOptions() {
    var statuses = [], types = [];
    live.querySelectorAll('#plan-table tbody tr').forEach(function (tr) {
      var s = tr.getAttribute('data-status'), t = tr.getAttribute('data-type');
      if (s && statuses.indexOf(s) < 0) statuses.push(s);
      if (t && types.indexOf(t) < 0) types.push(t);
    });
    fillOptions(selStatus, statuses);
    fillOptions(selType, types.sort());
  }

  function applyFilters() {
    var tab = live.getAttribute('data-tab');
    if (tab === 'overview') return;
    var table = live.querySelector(tab === 'plan' ? '#plan-table' : '#stock-table');
    if (!table) return;
    var text = (q.value || '').trim().toLowerCase();
    var status = selStatus.value, type = selType.value;
    selStatus.hidden = (tab !== 'plan');          // ตารางยอดคงเหลือไม่มีคอลัมน์สถานะ
    var shown = 0, total = 0;
    table.querySelectorAll('tbody tr').forEach(function (tr) {
      total += 1;
      var ok = (!text || tr.getAttribute('data-name').indexOf(text) >= 0) &&
               (!status || tab !== 'plan' || tr.getAttribute('data-status') === status) &&
               (!type || tr.getAttribute('data-type') === type);
      tr.hidden = !ok;
      if (ok) shown += 1;
    });
    count.textContent = shown + ' / ' + total + ' รายการ';
  }

  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () { setTab(b.getAttribute('data-tab')); });
  });
  [q, selStatus, selType].forEach(function (el) {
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

  // หลัง HTMX สลับข้อมูลใหม่ ให้คงแท็บและตัวกรองเดิมไว้
  document.body.addEventListener('htmx:afterSwap', function () { rebuildOptions(); applyFilters(); });

  rebuildOptions();
  var saved = storeGet();
  setTab(saved === 'plan' || saved === 'stock' ? saved : 'overview');
})();
