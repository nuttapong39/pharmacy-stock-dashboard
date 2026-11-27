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
    filters.hidden = !(name === 'need' || name === 'all' || name === 'stock');   // ต้องเบิก: ค้นหาชื่ออย่างเดียว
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

  // การ์ดต้องเบิก: ซ่อนการ์ดที่ชื่อไม่ตรง + หัวกลุ่มสถานะที่ไม่เหลือการ์ด
  function filterCards(text) {
    var box = live.querySelector('#need-cards');
    if (!box) { count.textContent = ''; return; }
    box.classList.toggle('is-searching', !!text);
    var shown = 0, total = 0;
    box.querySelectorAll('.card-grid').forEach(function (grid) {
      var any = false;
      grid.querySelectorAll('.need-card').forEach(function (c) {
        total += 1;
        var ok = !text || c.getAttribute('data-name').indexOf(text) >= 0;
        c.hidden = !ok;
        if (ok) { any = true; shown += 1; }
      });
      grid.hidden = !any;
      var head = grid.previousElementSibling;
      if (head && head.classList.contains('card-group')) head.hidden = !any;
    });
    count.textContent = !text ? '' : shown ? 'พบ ' + shown + ' / ' + total + ' รายการ' : 'ไม่พบยาชื่อนี้ในรายการที่ต้องเบิก';
  }

  function applyFilters() {
    paintChips();
    var tab = live.getAttribute('data-tab');
    if (tab === 'need') { selType.hidden = selAbc.hidden = true; filterCards((q.value || '').trim().toLowerCase()); return; }
    if (tab !== 'all' && tab !== 'stock') return;
    var table = live.querySelector(tab === 'all' ? '#plan-table' : '#stock-table');
    if (!table) return;
    var text = (q.value || '').trim().toLowerCase();
    var type = selType.value, abc = selAbc.value, plan = (tab === 'all');
    selAbc.hidden = !plan;                                           // ตารางยอดคงเหลือไม่มี ABC
    selType.hidden = false;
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

  // ── รายละเอียดรายการ (modal) — กดการ์ด/แถวที่มี data-item · ดูอย่างเดียว ──
  var modal = document.getElementById('item-modal');
  var modalBody = document.getElementById('item-modal-body');
  var opener = null;
  var currentItem = null;                                         // URL ที่กำลังเปิด — คำตอบเก่าที่มาช้าจะไม่ทับ

  function trialQuery() {                                         // ค่าทดลองเดียวกับบนจอ (ค่ามาตรฐาน → ไม่ต้องส่ง)
    if (!form || isDefault()) return '';
    var qs = new URLSearchParams();
    paramInputs().forEach(function (i) { qs.set(i.name, i.value); });
    return '?' + qs.toString();
  }

  function modalMessage(text) {
    modalBody.innerHTML = '';
    var p = document.createElement('p');
    p.className = 'modal-msg';
    p.textContent = text;
    var close = document.createElement('button');
    close.type = 'button'; close.className = 'modal-close'; close.textContent = '✕';
    close.setAttribute('data-close-modal', ''); close.setAttribute('aria-label', 'ปิด');
    modalBody.appendChild(close);
    modalBody.appendChild(p);
  }

  // ตัวเลขควรเบิกนับขึ้นจาก 0 (~0.6 วินาที) — เซิร์ฟเวอร์ส่งค่าจริงมาแล้ว ถ้าไม่มี JS/ลดการเคลื่อนไหว ก็เห็นค่าจริงทันที
  function countUp(el) {
    if (!el || !window.requestAnimationFrame) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var target = parseInt(el.getAttribute('data-countup'), 10);
    if (!(target > 0)) return;
    var final = el.textContent, start = null, ms = 600;
    function step(now) {
      if (start === null) start = now;
      var p = Math.min(1, (now - start) / ms), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = p < 1 ? Math.round(target * eased).toLocaleString('en-US') : final;
      if (p < 1) window.requestAnimationFrame(step);
    }
    el.textContent = '0';
    window.requestAnimationFrame(step);
  }

  function openItem(el) {
    if (!modal || !window.htmx || typeof modal.showModal !== 'function') return;
    opener = el;
    currentItem = el.getAttribute('data-item') + trialQuery();
    modalMessage('กำลังโหลด…');
    modalBody.setAttribute('aria-busy', 'true');
    if (!modal.open) modal.showModal();
    window.htmx.ajax('GET', currentItem, { target: '#item-modal-body', swap: 'innerHTML' });
  }

  if (modal) {
    modal.addEventListener('click', function (e) {
      if (e.target === modal || e.target.closest('[data-close-modal]')) modal.close();   // คลิกพื้นหลัง หรือปุ่ม ✕
    });
    modal.addEventListener('close', function () {
      if (modal.open) return;                // event close มาช้า (async) — ถูกเปิดรายการใหม่ไปแล้ว อย่าล้าง
      modalBody.innerHTML = '';
      modalBody.removeAttribute('aria-busy');
      if (opener && document.body.contains(opener)) opener.focus();
      opener = null;
      currentItem = null;
    });
    document.body.addEventListener('htmx:responseError', function (e) {
      if (e.detail && e.detail.target === modalBody) {
        modalMessage(e.detail.xhr && e.detail.xhr.status === 404
          ? 'ไม่พบรายการนี้แล้ว (ข้อมูลอาจรีเฟรชไปแล้ว) — ปิดแล้วลองใหม่'
          : 'โหลดรายละเอียดไม่สำเร็จ — ลองใหม่อีกครั้ง');
      }
    });
    document.body.addEventListener('htmx:beforeSwap', function (e) {
      if (e.detail && e.detail.target === modalBody) {               // ปิดไปแล้ว หรือเปิดรายการอื่นแล้ว → ทิ้งคำตอบนี้
        var path = e.detail.requestConfig && e.detail.requestConfig.path;
        if (!modal.open || path !== currentItem) e.detail.shouldSwap = false;
      }
    });
    document.body.addEventListener('htmx:afterSwap', function (e) {
      if (e.detail && e.detail.target === modalBody) {
        modalBody.removeAttribute('aria-busy');
        countUp(modalBody.querySelector('[data-countup]'));
        var btn = modalBody.querySelector('.modal-close');
        if (btn) btn.focus();
      }
    });
    live.addEventListener('click', function (e) {
      var el = e.target.closest('[data-item]');
      if (el && !e.target.closest('a, button, input, select')) openItem(el);
    });
    live.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      var el = e.target.closest('[data-item]');
      if (el && el === e.target) { e.preventDefault(); openItem(el); }
    });
  }

  // หลัง HTMX สลับข้อมูลใหม่ ให้คงแท็บ ตัวกรอง การเรียง และลิงก์ส่งออกเดิมไว้
  function afterRefresh(e) {
    if (modal && e && e.detail && e.detail.target && modal.contains(e.detail.target)) return;   // swap ใน modal ไม่เกี่ยวกับตาราง
    rebuildOptions(); reapplySorts(); applyFilters(); syncLinks();
  }
  document.body.addEventListener('htmx:afterSwap', afterRefresh);
  document.body.addEventListener('htmx:afterSettle', syncLinks);

  rebuildOptions();
  syncLinks();
  var saved = storeGet();
  setTab(TABS.indexOf(saved) >= 0 ? saved : 'need');
})();
