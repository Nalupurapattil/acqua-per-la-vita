(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement; root.classList.add('js');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

  /* language: Italian lives in the markup, English in data-en */
  const nodes = $$('[data-en]'); nodes.forEach(n => n.dataset.it = n.innerHTML);
  const big = $('.big'); let words = [];
  const split = () => {
    big.innerHTML = big.textContent.trim().split(/\s+/).map(w => `<span>${w}</span>`).join(' ');
    words = $$('span', big); frame();
  };
  function setLang(l) {
    root.lang = l;
    nodes.forEach(n => n.innerHTML = n.dataset[l]);
    $$('.lang button').forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === l));
    try { localStorage.lang = l; } catch {}
    split(); measure();
  }
  $$('.lang button').forEach(b => b.onclick = () => setLang(b.dataset.lang));

  const menu = $('dialog.menu');
  $('.burger').onclick = () => menu.showModal();
  $$('button, a', menu).forEach(e => e.addEventListener('click', () => menu.close()));

  /* share */
  const share = $('#share'), said = $('#said');
  share.onclick = async () => {
    const url = location.href.split(/[?#]/)[0];
    if (navigator.share) { try { await navigator.share({ title: document.title, url }); } catch {} return; }
    try { await navigator.clipboard.writeText(url); said.textContent = root.lang === 'en' ? 'Link copied.' : 'Link copiato.'; }
    catch { said.textContent = url; }
  };

  /* scroll-linked scenes */
  const top = $('.top'), hero = $('.hero'), heroImg = $('.hero img'), say = $('.say');
  const bore = $('.bore'), pipe = $('.pipe'), water = $('.s4'), arc = $('.arc'), map = $('.map-art');
  let boreH = 0, waterTop = 0;
  function measure() { boreH = bore.offsetHeight; waterTop = water.offsetTop; frame(); }
  function frame() {
    const vh = innerHeight, y = scrollY;
    top.classList.toggle('solid', y > hero.offsetHeight - 80);
    if (!still && y < vh) heroImg.style.transform = `translateY(${-y * .1}px)`;

    const b = big.getBoundingClientRect(), p = clamp((vh * .85 - b.top) / (vh * .35 + b.height));
    words.forEach((w, i) => w.classList.toggle('on', still || i / words.length < p));

    const m = map.getBoundingClientRect();
    arc.style.strokeDashoffset = still ? 0 : 1 - clamp((vh * .75 - m.top) / (m.height * .75));

    const r = bore.getBoundingClientRect();
    const stop = waterTop + water.offsetHeight * .52;
    const depth = still ? stop : clamp(vh * .62 - r.top, 0, stop);
    pipe.style.setProperty('--h', depth + 'px');
    /* once the bit is in the water, the column fills back up the pipe */
    const into = still ? 1 : clamp((vh * .62 - r.top - (waterTop + vh * .3)) / (vh * .42));
    pipe.style.setProperty('--f', into * Math.min(vh * 1.1, depth) + 'px');
  }
  let tick = 0;
  addEventListener('scroll', () => { if (!tick) tick = requestAnimationFrame(() => { tick = 0; frame(); }); }, { passive: true });
  addEventListener('resize', measure); addEventListener('load', measure);

  /* observe the parent: a fully clipped element never intersects */
  $$('.rv').forEach(e => { const o = new IntersectionObserver(([x]) => { if (x.isIntersecting) { e.classList.add('in'); o.disconnect(); } }, { rootMargin: '0px 0px -12% 0px' }); o.observe(e.parentElement); });

  /* the well photos are CSS backgrounds: fetch them only when the visitor gets close */
  const load = () => { bore.classList.add('near'); near.disconnect(); };
  const near = new IntersectionObserver(([x]) => { if (x.isIntersecting) load(); }, { rootMargin: '2400px 0px' });
  near.observe(bore);
  $$('a[href="#pozzo"]').forEach(a => a.addEventListener('click', load));

  let l = new URLSearchParams(location.search).get('lang'); try { l ||= localStorage.lang; } catch {}
  setLang(l === 'en' ? 'en' : 'it');
})();
