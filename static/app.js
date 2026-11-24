// แท็บ + ตัวกรอง + เรียงตามหัวคอลัมน์ + ค่าทดลอง (ฝั่ง browser) — ไม่มี inline script (CSP script-src 'self')
(function () {
  'use strict';
  var live = document.getElementById('live');
  var filters = document.getElementById('filters');
  var q = document.getElementById('f-q');
  var selType = document.getElementById('f-type');
  var selAbc = document.getElementById('f-abc');
  var count = document.getElementById('f-count');
  var toggleCols = document.getElementById('toggle-cols');
  var form = document.getElementById('plan-params');
  var paramsBox = document.getElementById('params-box');
  var paramsSummary = document.getElementById('params-summary');
  var STORE = 'pharmacyStockTab';
  var TABS = ['need', 'all', 'stock', 'summary'];
  var sorts = {};                                   // id ตาราง → { col, dir, type }
  var statusFilter = '';                            // ชิปสถานะของตาราง "ทุกรายการ"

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
    filters.hidden = !(name === 'all' || name === 'stock');          // ค้นหา/กรองใช้กับตารางเต็มเท่านั้น
    toggleCols.hidden = (name !== 'all');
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
    var types = [], abcs = [];
    live.querySelectorAll('#plan-table tbody tr').forEach(function (tr) {
      var t = tr.getAttribute('data-type'), a = tr.getAttribute('data-abc');
      if (t && types.indexOf(t) < 0) types.push(t);
      if (a && abcs.indexOf(a) < 0) abcs.push(a);
    });
    fillOptions(selType, types.sort());
    fillOptions(selAbc, abcs.sort());
  }

  function paintChips() {
    live.querySelectorAll('.chip').forEach(function (c) {
      c.classList.toggle('is-active', c.getAttribute('data-filter-status') === statusFilter);
    });
  }

  function applyFilters() {
    paintChips();
    var tab = live.getAttribute('data-tab');
    if (tab !== 'all' && tab !== 'stock') return;
    var table = live.querySelector(tab === 'all' ? '#plan-table' : '#stock-table');
    if (!table) return;
    var text = (q.value || '').trim().toLowerCase();
    var type = selType.value, abc = selAbc.value, plan = (tab === 'all');
    selAbc.hidden = !plan;                                           // ตารางยอดคงเหลือไม่มี ABC
    var shown = 0, total = 0;
    table.querySelectorAll('tbody tr').forEach(function (tr) {
      total += 1;
      var ok = (!text || tr.getAttribute('data-name').indexOf(text) >= 0) &&
               (!statusFilter || !plan || tr.getAttribute('data-status') === statusFilter) &&
               (!abc || !plan || tr.getAttribute('data-abc') === abc) &&
               (!type || tr.getAttribute('data-type') === type);
      tr.hidden = !ok;
      if (ok) shown += 1;
    });
    count.textContent = shown ? shown + ' / ' + total + ' รายการ' : 'ไม่พบรายการที่ตรงกับตัวกรอง';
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

  // ── ค่าทดลอง: เก็บไว้ใน URL (รีเฟรช/แชร์ลิงก์ได้ค่าเดิม) และใส่ในลิงก์ส่งออก Excel ──
  function paramInputs() { return form ? form.querySelectorAll('input[name]') : []; }

  function isDefault() {
    return Array.prototype.every.call(paramInputs(), function (i) {
      return i.value === i.getAttribute('data-default');
    });
  }

  function val(name) {
    var i = form.querySelector('input[name="' + name + '"]');
    return i ? i.value : '';
  }

  function syncLinks() {
    if (!form) return;
    var qs = new URLSearchParams();
    paramInputs().forEach(function (i) { qs.set(i.name, i.value); });
    var tail = isDefault() ? '' : '?' + qs.toString();
    var exportLink = document.getElementById('export-link');      // อยู่ในบล็อกเด่นที่ถูกสลับใหม่ทุกครั้ง จึงค้นใหม่
    if (exportLink) exportLink.setAttribute('href', form.getAttribute('data-export') + tail);
    try { history.replaceState(null, '', location.pathname + tail); } catch (e) { /* ไม่เปลี่ยน URL ก็ใช้ต่อได้ */ }
    if (paramsSummary) {
      paramsSummary.textContent = 'เบิกทุก ' + val('cycle') + ' สัปดาห์ · สำรอง ' + val('reserve') +
        ' สัปดาห์ · เกินคลังเมื่อพอใช้เกิน ' + val('overstock') + ' สัปดาห์' + (isDefault() ? '' : ' (ค่าทดลอง)');
    }
    if (paramsBox) paramsBox.classList.toggle('is-trial', !isDefault());
  }

  if (form) {
    form.addEventListener('input', syncLinks);
    document.addEventListener('click', function (e) {
      if (!e.target.closest('[data-reset-params]')) return;
      e.preventDefault();                                           // ปุ่มอยู่ใน <summary> — ไม่ให้สลับเปิด/ปิดกล่อง
      paramInputs().forEach(function (i) { i.value = i.getAttribute('data-default'); });
      syncLinks();
      if (window.htmx) window.htmx.trigger(form, 'input');
    });
  }

  // ── ปุ่มต่าง ๆ ──
  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () { setTab(b.getAttribute('data-tab')); });
  });
  [q, selType, selAbc].forEach(function (el) {
    el.addEventListener(el === q ? 'input' : 'change', applyFilters);
  });

  function swapLabel(btn, open) {
    btn.textContent = btn.getAttribute(open ? 'data-label-close' : 'data-label-open');
  }

  document.addEventListener('click', function (e) {
    // ชิปสถานะ → กรองตารางทุกรายการ
    var chip = e.target.closest('.chip[data-filter-status]');
    if (chip) { statusFilter = chip.getAttribute('data-filter-status'); applyFilters(); return; }
    // เรียงตามหัวคอลัมน์
    var th = e.target.closest('#live th[data-sort]');
    if (th) {
      var table = th.closest('table');
      var col = Array.prototype.indexOf.call(th.parentNode.children, th);
      var prev = sorts[table.id];
      var dir = prev && prev.col === col && prev.dir === 'asc' ? 'desc' : 'asc';
      var type = th.getAttribute('data-sort');
      sorts[table.id] = { col: col, dir: dir, type: type };
      sortTable(table, col, type, dir);
      return;
    }
    // แสดง/ซ่อนคอลัมน์เพิ่มของตารางทุกรายการ
    var tc = e.target.closest('[data-toggle-cols]');
    if (tc) {
      var t = document.querySelector(tc.getAttribute('data-toggle-cols'));
      if (t) { var on = t.classList.toggle('show-extra'); swapLabel(tc, on); }
      return;
    }
    // แสดงทั้งหมด/เฉพาะ 10 อันดับแรก ของรายการต้องเบิก
    var sa = e.target.closest('[data-show-all]');
    if (sa) {
      var nt = document.querySelector(sa.getAttribute('data-show-all'));
      if (nt) { var open = nt.classList.toggle('is-open'); swapLabel(sa, open); }
      return;
    }
    if (e.target.closest('[data-print]')) { window.print(); return; }
    var go = e.target.closest('[data-goto-tab]');
    if (go) { setTab(go.getAttribute('data-goto-tab')); window.scrollTo(0, 0); }
  });

  // หลัง HTMX สลับข้อมูลใหม่ ให้คงแท็บ ตัวกรอง การเรียง และลิงก์ส่งออกเดิมไว้
  function afterRefresh() { rebuildOptions(); reapplySorts(); applyFilters(); syncLinks(); }
  document.body.addEventListener('htmx:afterSwap', afterRefresh);
  document.body.addEventListener('htmx:afterSettle', syncLinks);

  rebuildOptions();
  syncLinks();
  var saved = storeGet();
  setTab(TABS.indexOf(saved) >= 0 ? saved : 'need');
})();
