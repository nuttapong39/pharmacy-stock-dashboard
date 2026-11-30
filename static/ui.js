// หน้าใหม่ (UI redesign) — ไม่มี inline script (CSP script-src 'self')
// หน้าต่างรายละเอียดรายการ · ค่าทดลองหน้าต้องเบิก · ค้นหา/กรอง/เรียงตาราง · ตัวอย่างการคำนวณหน้าตั้งค่า · พิมพ์
(function () {
  'use strict';

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  // ── ค่าทดลองของหน้าต้องเบิก (#plan-params): ไม่บันทึก · ส่งต่อให้ Excel / URL / หน้าต่างรายละเอียด ──
  var form = document.getElementById('plan-params');

  function paramInputs() { return form ? $$('input[name]', form) : []; }
  function isDefault() {
    return paramInputs().every(function (i) { return i.value === i.getAttribute('data-default'); });
  }
  function trialQuery() {
    if (!form || isDefault()) return '';
    var qs = new URLSearchParams();
    paramInputs().forEach(function (i) { qs.set(i.name, i.value); });
    return '?' + qs.toString();
  }
  function syncTrial() {
    if (!form) return;
    var tail = trialQuery();
    var link = document.getElementById('export-link');
    if (link) link.setAttribute('href', form.getAttribute('data-export') + tail);
    try { history.replaceState(null, '', location.pathname + tail + location.hash); } catch (e) { /* ใช้ต่อได้ */ }
    var panel = document.getElementById('params-panel');
    if (panel) panel.classList.toggle('is-trial', !!tail);
    var btn = $('[data-toggle="#params-panel"]');
    if (btn) btn.classList.toggle('is-on', !!tail);
  }
  if (form) {
    form.addEventListener('input', syncTrial);
    document.addEventListener('click', function (e) {
      if (!e.target.closest('[data-reset-params]')) return;
      paramInputs().forEach(function (i) { i.value = i.getAttribute('data-default'); });
      syncTrial();
      if (window.htmx) window.htmx.trigger(form, 'input');
    });
  }

  // ── เปิด/ปิดกล่อง (ปุ่ม "ปรับรอบเบิก") ──
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-toggle]');
    if (!btn) return;
    var box = $(btn.getAttribute('data-toggle'));
    if (!box) return;
    box.hidden = !box.hidden;
    btn.setAttribute('aria-expanded', box.hidden ? 'false' : 'true');
    if (!box.hidden) { var first = $('input', box); if (first) first.focus(); }
  });

  // ── ค้นหาชื่อในหน้าต้องเบิก: ซ่อนแถวที่ไม่ตรง และกลุ่มที่ไม่เหลือแถว ──
  function filterNeed() {
    var input = $('[data-filter-rows]');
    if (!input) return;
    var box = $(input.getAttribute('data-filter-rows'));
    var out = $('[data-filter-count]');
    if (!box) return;
    var text = (input.value || '').trim().toLowerCase(), shown = 0, total = 0;
    $$('tbody tr', box).forEach(function (tr) {
      total += 1;
      var ok = !text || (tr.getAttribute('data-name') || '').indexOf(text) >= 0;
      tr.hidden = !ok;
      if (ok) shown += 1;
    });
    $$('.need-group', box).forEach(function (g) { g.hidden = !$('tbody tr:not([hidden])', g); });
    if (out) out.textContent = !text ? '' : shown ? 'พบ ' + shown + ' / ' + total + ' รายการ' : 'ไม่พบชื่อนี้ในรายการที่ต้องเบิก';
  }
  document.addEventListener('input', function (e) { if (e.target.matches('[data-filter-rows]')) filterNeed(); });

  // ── หน้ารายการทั้งหมด: กรองชื่อ/ชนิด/ABC/สถานะ · สลับชุดคอลัมน์ · เรียงตาราง ──
  var itemsBody = document.getElementById('items-body');
  var q = document.getElementById('f-q'), selType = document.getElementById('f-type'), selAbc = document.getElementById('f-abc');
  var count = document.getElementById('f-count');
  var statusFilter = '', sorts = {};

  function view() { return itemsBody ? itemsBody.getAttribute('data-view') : ''; }
  function fillOptions(select, values) {
    var current = select.value;
    while (select.options.length > 1) select.remove(1);
    values.forEach(function (v) { var o = document.createElement('option'); o.value = v; o.textContent = v; select.appendChild(o); });
    select.value = values.indexOf(current) >= 0 ? current : '';
  }
  function rebuildOptions() {
    var types = [], abcs = [];
    $$('#plan-table tbody tr, #stock-table tbody tr', itemsBody).forEach(function (tr) {
      var t = tr.getAttribute('data-type'), a = tr.getAttribute('data-abc');
      if (t && types.indexOf(t) < 0) types.push(t);
      if (a && abcs.indexOf(a) < 0) abcs.push(a);
    });
    fillOptions(selType, types.sort());
    fillOptions(selAbc, abcs.sort());
  }
  function filterItems() {
    if (!itemsBody) return;
    var plan = view() === 'plan';
    var table = $(plan ? '#plan-table' : '#stock-table', itemsBody);
    $$('.chip[data-filter-status]', itemsBody).forEach(function (c) {
      c.classList.toggle('is-active', c.getAttribute('data-filter-status') === statusFilter);
    });
    selAbc.hidden = !plan;
    if (!table) { count.textContent = ''; return; }
    var text = (q.value || '').trim().toLowerCase(), type = selType.value, abc = selAbc.value, shown = 0, total = 0;
    $$('tbody tr', table).forEach(function (tr) {
      total += 1;
      var ok = (!text || (tr.getAttribute('data-name') || '').indexOf(text) >= 0) &&
               (!type || tr.getAttribute('data-type') === type) &&
               (!plan || !statusFilter || tr.getAttribute('data-status') === statusFilter) &&
               (!plan || !abc || tr.getAttribute('data-abc') === abc);
      tr.hidden = !ok;
      if (ok) shown += 1;
    });
    count.textContent = shown ? shown + ' / ' + total + ' รายการ' : 'ไม่พบรายการที่ตรงกับตัวกรอง';
  }
  function sortTable(table, col, type, dir) {
    var tbody = table.tBodies[0], sign = dir === 'asc' ? 1 : -1;
    var rows = Array.prototype.slice.call(tbody.rows);
    rows.sort(function (a, b) {
      var x = (a.cells[col] && a.cells[col].getAttribute('data-v')) || '', y = (b.cells[col] && b.cells[col].getAttribute('data-v')) || '';
      if (type === 'text') return sign * x.localeCompare(y, 'th');
      var nx = x === '' ? NaN : parseFloat(x), ny = y === '' ? NaN : parseFloat(y);
      if (isNaN(nx) && isNaN(ny)) return 0;
      if (isNaN(nx)) return 1;                                     // ค่าว่างอยู่ท้ายเสมอ
      if (isNaN(ny)) return -1;
      return sign * (nx - ny);
    });
    rows.forEach(function (r) { tbody.appendChild(r); });
    $$('thead th', table).forEach(function (th, i) {
      th.classList.toggle('sort-asc', i === col && dir === 'asc');
      th.classList.toggle('sort-desc', i === col && dir === 'desc');
    });
  }
  function reapplySorts() {
    Object.keys(sorts).forEach(function (id) {
      var t = document.getElementById(id), s = sorts[id];
      if (t) sortTable(t, s.col, s.type, s.dir);
    });
  }
  if (itemsBody) {
    q.addEventListener('input', filterItems);
    selType.addEventListener('change', filterItems);
    selAbc.addEventListener('change', filterItems);
    document.addEventListener('click', function (e) {
      var seg = e.target.closest('.seg-btn[data-view]');
      if (seg) {
        itemsBody.setAttribute('data-view', seg.getAttribute('data-view'));
        $$('.seg-btn[data-view]').forEach(function (b) {
          var on = b === seg;
          b.classList.toggle('is-active', on);
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        filterItems();
        return;
      }
      var chip = e.target.closest('.chip[data-filter-status]');
      if (chip) { statusFilter = chip.getAttribute('data-filter-status'); filterItems(); return; }
      var th = e.target.closest('#items-body th[data-sort]');
      if (th) {
        var table = th.closest('table'), col = Array.prototype.indexOf.call(th.parentNode.children, th);
        var prev = sorts[table.id], dir = prev && prev.col === col && prev.dir === 'asc' ? 'desc' : 'asc';
        sorts[table.id] = { col: col, dir: dir, type: th.getAttribute('data-sort') };
        sortTable(table, col, sorts[table.id].type, dir);
      }
    });
    rebuildOptions();
    filterItems();
  }

  // ── หน้าตั้งค่า: ตัวอย่างการคำนวณเปลี่ยนตามค่าที่กรอก ──
  var settingsForm = document.getElementById('settings-form');
  function fmt(n) { return Math.round(n).toLocaleString('en-US'); }
  function updateExample() {
    var get = function (name) { var i = $('input[name="' + name + '"]', settingsForm); return i ? parseFloat(i.value) : NaN; };
    var cycle = get('cycle'), reserve = get('reserve'), over = get('overstock');
    if (isNaN(cycle) || isNaN(reserve) || isNaN(over)) return;
    var target = 100 * (cycle + reserve);
    var set = function (key, text) { $$('[data-ex="' + key + '"]').forEach(function (el) { el.textContent = text; }); };
    set('cycle', String(cycle)); set('reserve', String(reserve)); set('target', fmt(target)); set('target2', fmt(target));
    set('need', fmt(Math.max(target - 80, 0))); set('over', fmt(100 * over)); set('overw', String(over));
  }
  if (settingsForm) settingsForm.addEventListener('input', updateExample);
  // ค่าที่แก้แล้วยังไม่บันทึก → แถบบันทึกขึ้นเตือน (แก้กลับเป็นค่าเดิมก็หายเตือน)
  if (settingsForm) {
    var initial = new URLSearchParams(new FormData(settingsForm)).toString();
    var markDirty = function () {
      var dirty = new URLSearchParams(new FormData(settingsForm)).toString() !== initial;
      var bar = document.getElementById('save-bar'), note = document.getElementById('dirty-note');
      if (bar) bar.classList.toggle('is-dirty', dirty);
      if (note) note.hidden = !dirty;
    };
    settingsForm.addEventListener('input', markDirty);
    settingsForm.addEventListener('change', markDirty);
  }
  // เลือกฟอนต์: แสดงตัวอย่างทั้งหน้าทันที (ยังไม่บันทึก) — ไฟล์ฟอนต์ทุกตัวโหลดไว้แล้วในหน้าตั้งค่า
  if (settingsForm) settingsForm.addEventListener('change', function (e) {
    if (e.target.name !== 'ui_font') return;
    Array.prototype.slice.call(document.body.classList).forEach(function (c) { if (c.indexOf('font-') === 0) document.body.classList.remove(c); });
    if (e.target.value !== 'system') document.body.classList.add('font-' + e.target.value);
  });

  // ── หน้าต่างรายละเอียดรายการ: กดการ์ด/แถวที่มี data-item · ดูอย่างเดียว ──
  var modal = document.getElementById('item-modal');
  var modalBody = document.getElementById('item-modal-body');
  var opener = null, currentItem = null;                           // URL ที่กำลังเปิด — คำตอบเก่าที่มาช้าจะไม่ทับ

  function modalMessage(text) {
    modalBody.innerHTML = '';
    var close = document.createElement('button');
    close.type = 'button'; close.className = 'modal-close'; close.textContent = '✕';
    close.setAttribute('data-close-modal', ''); close.setAttribute('aria-label', 'ปิด');
    var p = document.createElement('p');
    p.className = 'modal-msg'; p.textContent = text;
    modalBody.appendChild(close); modalBody.appendChild(p);
  }
  function countUp(el) {                                           // ตัวเลขควรเบิกนับขึ้นจาก 0 (~0.6 วินาที)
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
      if (e.target === modal || e.target.closest('[data-close-modal]')) modal.close();
    });
    modal.addEventListener('close', function () {
      if (modal.open) return;                // event close มาช้า — ถูกเปิดรายการใหม่ไปแล้ว อย่าล้าง
      modalBody.innerHTML = '';
      modalBody.removeAttribute('aria-busy');
      if (opener && document.body.contains(opener)) opener.focus();
      opener = null; currentItem = null;
    });
    document.body.addEventListener('htmx:responseError', function (e) {
      if (e.detail && e.detail.target === modalBody) {
        modalMessage(e.detail.xhr && e.detail.xhr.status === 404
          ? 'ไม่พบรายการนี้แล้ว (ข้อมูลอาจรีเฟรชไปแล้ว) — ปิดแล้วลองใหม่'
          : 'โหลดรายละเอียดไม่สำเร็จ — ลองใหม่อีกครั้ง');
      }
    });
    document.body.addEventListener('htmx:beforeSwap', function (e) {
      if (e.detail && e.detail.target === modalBody) {
        var path = e.detail.requestConfig && e.detail.requestConfig.path;
        if (!modal.open || path !== currentItem) e.detail.shouldSwap = false;
      }
    });
    document.addEventListener('click', function (e) {
      if (modal.contains(e.target)) return;
      var el = e.target.closest('[data-item]');
      if (el && !e.target.closest('a, button, input, select, summary')) openItem(el);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      var el = e.target.closest && e.target.closest('[data-item]');
      if (el && el === e.target) { e.preventDefault(); openItem(el); }
    });
  }

  // ── หลังรีเฟรชข้อมูล (htmx): ใส่ตัวกรอง/การเรียงเดิมกลับ · หน้าต่างรายละเอียดจัดการแยก ──
  document.body.addEventListener('htmx:afterSwap', function (e) {
    var target = e.detail && e.detail.target;
    if (modal && target === modalBody) {
      modalBody.removeAttribute('aria-busy');
      countUp(modalBody.querySelector('[data-countup]'));
      var btn = modalBody.querySelector('.modal-close');
      if (btn) btn.focus();
      return;
    }
    if (modal && target && modal.contains(target)) return;
    filterNeed();
    if (itemsBody) { rebuildOptions(); reapplySorts(); filterItems(); }
    syncTrial();
  });

  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-print]')) window.print();
  });
  syncTrial();
})();
