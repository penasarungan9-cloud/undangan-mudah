/* =====================================================================
   UndanganKita — invite.js  (vanilla, tanpa dependensi)
   Menangani: buka undangan, countdown, lightbox galeri, salin rekening,
   RSVP + ucapan, musik. Semua dikaitkan lewat atribut data-*, jadi
   template cukup menaruh markup; logika tidak perlu diubah per template.

   Kontrak data untuk backend (Bima):
   - Tanggal acara     : <div data-countdown data-date="2026-12-12T09:00:00+07:00">
   - Google Maps       : <a data-maps data-lat="-6.2" data-lng="106.8">
   - RSVP             : <form data-rsvp data-endpoint="/api/u/SLUG/rsvp">
                        kalau data-endpoint tidak ada -> simpan lokal (demo)
   - Rekening         : <button data-copy="1234567890">
   - Musik            : <audio data-audio src="..."> + tombol [data-music-toggle]
   ===================================================================== */
(function () {
  'use strict';

  var $  = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------------- buka undangan ---------------- */
  function openInvite() {
    document.body.classList.add('opened');
    var main = $('#undangan');
    if (main) {
      main.removeAttribute('aria-hidden');
      main.setAttribute('tabindex', '-1');
      main.focus({ preventScroll: true });
    }
    window.scrollTo(0, 0);
    var audio = $('[data-audio]');
    if (audio && audio.dataset.autoplay !== 'off') {
      audio.play().then(function () { setMusic(true); }).catch(function () { setMusic(false); });
    }
  }

  /* ---------------- countdown ---------------- */
  function pad(n) { return n < 10 ? '0' + n : String(n); }

  function tickCountdowns() {
    $$('[data-countdown]').forEach(function (el) {
      var target = new Date(el.dataset.date).getTime();
      if (isNaN(target)) return;
      var diff = target - Date.now();
      var done = el.querySelector('[data-cd-done]');
      var grid = el.querySelector('.cd');

      if (diff <= 0) {
        if (grid) grid.style.display = 'none';
        if (done) done.hidden = false;
        return;
      }
      var d = Math.floor(diff / 86400000);
      var h = Math.floor(diff / 3600000) % 24;
      var m = Math.floor(diff / 60000) % 60;
      var s = Math.floor(diff / 1000) % 60;
      var map = { day: d, hour: pad(h), minute: pad(m), second: pad(s) };
      Object.keys(map).forEach(function (k) {
        var node = el.querySelector('[data-cd="' + k + '"]');
        if (node) node.textContent = map[k];
      });
    });
  }

  /* ---------------- galeri lightbox ---------------- */
  var lastFocus = null;
  function openLightbox(label) {
    var lb = $('#lightbox');
    if (!lb) return;
    lastFocus = document.activeElement;
    $('p', lb).textContent = label || 'Foto contoh';
    lb.classList.add('on');
    lb.setAttribute('aria-hidden', 'false');
    var close = $('button', lb);
    if (close) close.focus();
  }
  function closeLightbox() {
    var lb = $('#lightbox');
    if (!lb) return;
    lb.classList.remove('on');
    lb.setAttribute('aria-hidden', 'true');
    if (lastFocus) lastFocus.focus();
  }

  /* ---------------- salin rekening ---------------- */
  function copyText(text, btn) {
    var original = btn.dataset.label || btn.textContent.trim();
    btn.dataset.label = original;
    var done = function () {
      btn.textContent = 'Tersalin';
      setTimeout(function () { btn.textContent = original; }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { done(); });
    } else {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch (e) {}
      document.body.removeChild(ta);
      done();
    }
  }

  /* ---------------- RSVP + ucapan ---------------- */
  function wishNode(name, msg, attend, time) {
    var el = document.createElement('article');
    el.className = 'wish';
    var tag = attend === 'hadir' ? 'Hadir' : attend === 'tidak' ? 'Tidak hadir' : 'Konfirmasi';
    el.innerHTML =
      '<div class="wish__top"><span class="wish__name"></span><span class="wish__time"></span></div>' +
      '<p class="wish__msg"></p><span class="wish__tag"></span>';
    $('.wish__name', el).textContent = name;
    $('.wish__time', el).textContent = time;
    $('.wish__msg', el).textContent = msg;
    $('.wish__tag', el).textContent = tag;
    return el;
  }

  function initRsvp() {
    $$('form[data-rsvp]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var data = new FormData(form);
        var name = (data.get('nama') || '').toString().trim();
        var msg = (data.get('ucapan') || '').toString().trim();
        var attend = (data.get('kehadiran') || '').toString();
        var guests = (data.get('jumlah') || '1').toString();
        var err = $('[data-rsvp-error]', form);
        var note = $('[data-rsvp-note]', form);

        if (!name || !msg) {
          if (err) { err.textContent = 'Nama dan ucapan masih kosong.'; err.hidden = false; }
          return;
        }
        if (err) err.hidden = true;

        var payload = { nama: name, ucapan: msg, kehadiran: attend, jumlah: guests };
        var endpoint = form.dataset.endpoint;
        var list = $('#wishes-list');

        var addLocally = function (pending) {
          if (!list) return;
          var now = new Date();
          var label = ['Jan','Feb','Mar','Apr','Mei','Jun','Jul','Agu','Sep','Okt','Nov','Des'][now.getMonth()] + ' ' + now.getDate();
          list.appendChild(wishNode(name, msg, attend, pending ? label + ' · belum terkirim' : label));
          form.reset();
          if (note) note.hidden = false;
        };

        if (!endpoint) { addLocally(true); return; }

        fetch(endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        }).then(function (r) {
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return r.json().catch(function () { return {}; });
        }).then(function () {
          addLocally(false);
          if (note) note.hidden = true;
        }).catch(function () {
          addLocally(true);
          if (err) { err.textContent = 'Ucapan belum tersimpan di server. Coba lagi sebentar.'; err.hidden = false; }
        });
      });
    });
  }

  /* ---------------- musik ---------------- */
  function setMusic(playing) {
    var box = $('[data-music]');
    if (!box) return;
    box.classList.toggle('is-paused', !playing);
    var btn = $('[data-music-toggle]', box);
    if (btn) btn.setAttribute('aria-pressed', playing ? 'true' : 'false');
  }

  function initMusic() {
    var audio = $('[data-audio]');
    var box = $('[data-music]');
    if (!box) return;
    var btn = $('[data-music-toggle]', box);
    var hasAudio = !!(audio && audio.getAttribute('src'));
    var msg = $('.music__msg', box);

    // Belum ada file musik: tombol tetap tampil (biar terlihat di pratinjau),
    // tapi jujur bilang belum diisi — tidak memutar apa pun.
    if (!hasAudio) {
      box.classList.add('is-unset');
      if (btn) btn.addEventListener('click', function () {
        if (!msg) return;
        msg.hidden = false;
        clearTimeout(initMusic._t);
        initMusic._t = setTimeout(function () { msg.hidden = true; }, 2200);
      });
      return;
    }
    if (btn) {
      btn.addEventListener('click', function () {
        if (audio.paused) {
          audio.play().then(function () { setMusic(true); }).catch(function () { setMusic(false); });
        } else {
          audio.pause();
          setMusic(false);
        }
      });
    }
    setMusic(!audio.paused);
  }

  /* ---------------- reveal + maps ---------------- */
  function initReveal() {
    var items = $$('.reveal');
    if (!items.length) return;
    if (reduceMotion || !('IntersectionObserver' in window)) {
      items.forEach(function (el) { el.classList.add('in'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('in');
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.06 });
    items.forEach(function (el) { io.observe(el); });
  }

  function initMaps() {
    $$('[data-maps]').forEach(function (a) {
      var lat = a.dataset.lat, lng = a.dataset.lng, q = a.dataset.q;
      var url = (lat && lng)
        ? 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(lat + ',' + lng)
        : 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(q || '');
      a.setAttribute('href', url);
      a.setAttribute('target', '_blank');
      a.setAttribute('rel', 'noopener');
    });
  }

  /* ---------------- delegasi klik ---------------- */
  document.addEventListener('click', function (e) {
    var openBtn = e.target.closest('[data-open]');
    if (openBtn) { e.preventDefault(); openInvite(); return; }

    var gal = e.target.closest('[data-gal]');
    if (gal) { openLightbox(gal.dataset.gal); return; }

    if (e.target.closest('[data-lightbox-close]') || e.target.id === 'lightbox') { closeLightbox(); return; }

    var copyBtn = e.target.closest('[data-copy]');
    if (copyBtn) { copyText(copyBtn.dataset.copy, copyBtn); return; }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeLightbox();
  });

  function boot() {
    initMaps();
    initRsvp();
    initMusic();
    initReveal();
    tickCountdowns();
    setInterval(tickCountdowns, 1000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();