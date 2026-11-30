// หน้าใหม่ (UI redesign): หน้าต่างรายละเอียดรายการ + ตารางเรียง/กรอง + พิมพ์ — ไม่มี inline script (CSP script-src 'self')
(function () {
  'use strict';

  // ── หน้าต่างรายละเอียดรายการ: กดการ์ด/แถวที่มี data-item · ดูอย่างเดียว ──
  var modal = document.getElementById('item-modal');
  var modalBody = document.getElementById('item-modal-body');
  var opener = null;
  var currentItem = null;                                         // URL ที่กำลังเปิด — คำตอบเก่าที่มาช้าจะไม่ทับ

  function trialQuery() {                                         // ค่าทดลองของหน้าต้องเบิก (ถ้ามี) ส่งต่อให้ตัวเลขตรงกัน
    var form = document.getElementById('plan-params');
    if (!form) return '';
    var qs = new URLSearchParams(), changed = false;
    form.querySelectorAll('input[name]').forEach(function (i) {
      qs.set(i.name, i.value);
      if (i.value !== i.getAttribute('data-default')) changed = true;
    });
    return changed ? '?' + qs.toString() : '';
  }

  function modalMessage(text) {
    modalBody.innerHTML = '';
    var close = document.createElement('button');
    close.type = 'button'; close.className = 'modal-close'; close.textContent = '✕';
    close.setAttribute('data-close-modal', ''); close.setAttribute('aria-label', 'ปิด');
    var p = document.createElement('p');
    p.className = 'modal-msg'; p.textContent = text;
    modalBody.appendChild(close); modalBody.appendChild(p);
  }

  function countUp(el) {                                          // ตัวเลขควรเบิกนับขึ้นจาก 0 (~0.6 วินาที)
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
      if (modal.open) return;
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
    document.body.addEventListener('htmx:afterSwap', function (e) {
      if (e.detail && e.detail.target === modalBody) {
        modalBody.removeAttribute('aria-busy');
        countUp(modalBody.querySelector('[data-countup]'));
        var btn = modalBody.querySelector('.modal-close');
        if (btn) btn.focus();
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

  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-print]')) window.print();
  });
})();
