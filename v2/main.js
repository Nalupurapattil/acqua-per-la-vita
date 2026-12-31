/**
 * Acqua per la vita, version 2: language switch, menu, share button and the
 * scroll-driven scenes. The well animation is a sequence of rendered frames
 * drawn on a canvas; its labels follow positions exported from Blender.
 */
(() => {
  'use strict';

  const FRAME_COUNT = 475;
  /** Decoded frames kept around the current one; more would exhaust phone memory. */
  const DECODE_AHEAD = 10;
  const PARALLEL_DOWNLOADS = 8;
  /** Share of each step spent moving; the rest holds still for reading. */
  const MOVING_SHARE = 0.88;
  /** How quickly the film catches up with the scroll, in milliseconds. */
  const FILM_EASE_MS = 170;
  /** Once the drill has reached the water, the page climbs to this frame by itself. */
  const GLIDE_TO_FRAME = 154;
  const GLIDE_MS = 6500;
  /** Connecting line of a label plus a margin, in pixels (line widths are set in style.css). */
  const LABEL_REACH = 60;
  const LABEL_REACH_NARROW = 34;
  const DOT_COLUMNS = 25;
  const DOT_TOTAL = 400;

  const find = (selector, root = document) => root.querySelector(selector);
  const findAll = (selector, root = document) => [...root.querySelectorAll(selector)];
  const clamp = (value, low = 0, high = 1) => Math.min(high, Math.max(low, value));

  const page = document.documentElement;
  const prefersStill = matchMedia('(prefers-reduced-motion: reduce)').matches;
  page.classList.add(prefersStill ? 'still' : 'js');

  // ---------- language: Italian lives in the markup, English in data-en ----------

  const translated = findAll('[data-en]');
  translated.forEach((node) => { node.dataset.it = node.innerHTML; });
  const statement = find('.big');
  let statementWords = [];

  /** Shows the page in the given language ("it" or "en") and remembers it. */
  function setLanguage(language) {
    page.lang = language;
    translated.forEach((node) => { node.innerHTML = node.dataset[language]; });
    findAll('.lang button').forEach((button) => {
      button.setAttribute('aria-pressed', button.dataset.lang === language);
    });
    try {
      localStorage.lang = language;
    } catch {
      // Private browsing can refuse storage; the choice then lasts for this visit only.
    }
    statement.innerHTML = statement.textContent.trim().split(/\s+/).map((word) => `<span>${word}</span>`).join(' ');
    statementWords = findAll('span', statement);
    update();
  }
  findAll('.lang button').forEach((button) => {
    button.addEventListener('click', () => setLanguage(button.dataset.lang));
  });

  // ---------- menu and share ----------

  const menu = find('dialog.menu');
  find('.burger').addEventListener('click', () => menu.showModal());
  findAll('button, a', menu).forEach((item) => item.addEventListener('click', () => menu.close()));

  const shareStatus = find('#said');
  find('#share').addEventListener('click', async () => {
    const url = location.href.split(/[?#]/)[0];
    if (navigator.share) {
      try {
        await navigator.share({ title: document.title, url });
      } catch {
        // The visitor closed the share sheet: nothing to report.
      }
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      shareStatus.textContent = page.lang === 'en' ? 'Link copied.' : 'Link copiato.';
    } catch {
      shareStatus.textContent = url;
    }
  });

  // ---------- the well film ----------

  const well = find('.well');
  const stage = find('.stage');
  const film = find('.film');
  const filmContext = film.getContext('2d');
  const chapters = findAll('.chapter').map((element) => ({
    element, from: +element.dataset.from, to: +element.dataset.to, length: +element.dataset.length,
  }));
  // Steps with more movement get more scroll; positions are shares of the whole scene.
  const totalLength = chapters.reduce((sum, chapter) => sum + chapter.length, 0);
  chapters.reduce((start, chapter) => {
    chapter.start = start;
    chapter.share = chapter.length / totalLength;
    return start + chapter.share;
  }, 0);
  const tags = findAll('.tag').map((element) => ({
    element,
    name: element.firstElementChild,
    point: element.dataset.point,
    ranges: element.dataset.show.split(' ').map((range) => range.split('-').map(Number)),
    onLeft: element.classList.contains('tag-left'),
  }));
  const stepButtons = findAll('.steps button');
  const loadBar = find('.stage-load i');
  const portrait = matchMedia('(max-aspect-ratio: 4/5)');

  let format = null;
  let files = [];
  let bitmaps = new Map();
  let decoding = new Set();
  let tracks = null;
  let shownFrame = 0;
  let wantedFrame = 0;
  let lastPaint = 0;
  let filmStarted = false;
  let paintedKey = '';

  /** Orders frames coarse to fine, so a fast scroll always has something close. */
  function loadingOrder() {
    const order = [];
    for (const step of [16, 8, 4, 2, 1]) {
      for (let frame = 0; frame < FRAME_COUNT; frame += step) {
        if (!order.includes(frame)) order.push(frame);
      }
    }
    return order;
  }

  /** Downloads the sequence that fits the screen shape. */
  async function loadFilm() {
    const chosen = portrait.matches ? 'tall' : 'wide';
    if (chosen === format) return;
    format = chosen;
    files = new Array(FRAME_COUNT);
    bitmaps.forEach((bitmap) => bitmap.close());
    bitmaps = new Map();
    decoding = new Set();
    paintedKey = '';
    const queue = loadingOrder();
    let done = 0;
    fetch(`frames/${chosen}.json?v=9`).then((response) => response.json()).then((data) => {
      if (format === chosen) tracks = data;
      update();
    }).catch(() => { tracks = null; });

    async function worker() {
      while (queue.length && format === chosen) {
        const frame = queue.shift();
        try {
          const response = await fetch(`frames/${chosen}/${String(frame).padStart(3, '0')}.avif?v=9`);
          if (!response.ok) throw new Error(`Frame ${frame}: ${response.status}`);
          const blob = await response.blob();
          if (format !== chosen) return;
          files[frame] = blob;
        } catch {
          // A missing frame is not fatal: the nearest one is shown instead.
        }
        done += 1;
        loadBar.style.transform = `scaleX(${done / FRAME_COUNT})`;
        if (done === FRAME_COUNT) stage.classList.add('loaded');
        requestTick();
      }
    }
    await Promise.all(Array.from({ length: PARALLEL_DOWNLOADS }, worker));
  }

  /** Finds the closest frame that satisfies a test. */
  function nearestFrame(target, isReady) {
    for (let distance = 0; distance < FRAME_COUNT; distance += 1) {
      if (isReady(target - distance)) return target - distance;
      if (isReady(target + distance)) return target + distance;
    }
    return -1;
  }

  /** Decodes frames near the current one and frees the far ones. */
  function keepDecoded(current) {
    const wanted = new Set();
    const closest = nearestFrame(current, (frame) => files[frame]);
    if (closest >= 0) wanted.add(closest);
    for (let offset = 0; offset <= DECODE_AHEAD; offset += 1) {
      for (const frame of [current + offset, current - offset]) if (files[frame]) wanted.add(frame);
    }
    for (const [frame, bitmap] of bitmaps) {
      if (!wanted.has(frame) && Math.abs(frame - current) > DECODE_AHEAD + 4 && bitmaps.size > 1) {
        bitmap.close();
        bitmaps.delete(frame);
      }
    }
    const decodingFormat = format;
    for (const frame of wanted) {
      if (bitmaps.has(frame) || decoding.has(frame)) continue;
      decoding.add(frame);
      createImageBitmap(files[frame]).then((bitmap) => {
        if (format !== decodingFormat) {
          bitmap.close();
          return;
        }
        decoding.delete(frame);
        bitmaps.set(frame, bitmap);
        requestTick();
      }).catch(() => decoding.delete(frame));
    }
  }

  /** Returns how the frame covers the stage, like CSS object-fit: cover. */
  function coverBox(width, height, stageWidth, stageHeight) {
    const scale = Math.max(stageWidth / width, stageHeight / height);
    return { x: (stageWidth - width * scale) / 2, y: (stageHeight - height * scale) / 2, width: width * scale, height: height * scale };
  }

  /** Draws the frame closest to the requested one. */
  function paintFilm(frame) {
    const shown = nearestFrame(frame, (candidate) => bitmaps.has(candidate));
    if (shown < 0) return;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    const width = Math.round(film.clientWidth * ratio);
    const height = Math.round(film.clientHeight * ratio);
    const key = `${format} ${shown} ${width} ${height}`;
    if (key === paintedKey) return;
    if (film.width !== width || film.height !== height) {
      film.width = width;
      film.height = height;
    }
    const bitmap = bitmaps.get(shown);
    const box = coverBox(bitmap.width, bitmap.height, width, height);
    filmContext.imageSmoothingQuality = 'high';
    filmContext.drawImage(bitmap, box.x, box.y, box.width, box.height);
    paintedKey = key;
  }

  /** Places the part names on top of the film. */
  function placeTags(frame) {
    if (!tracks) return;
    const width = film.clientWidth;
    const height = film.clientHeight;
    const box = format === 'tall' ? coverBox(720, 1280, width, height) : coverBox(1600, 900, width, height);
    const whole = Math.floor(frame);
    const part = frame - whole;
    for (const tag of tags) {
      const track = tracks[tag.point];
      const here = track[whole];
      const next = track[Math.min(whole + 1, FRAME_COUNT - 1)];
      const x = box.x + (here[0] + (next[0] - here[0]) * part) * box.width;
      const pointY = box.y + (here[1] + (next[1] - here[1]) * part) * box.height;
      // A name only shows while its part is really in the picture.
      const inPicture = x >= 0 && x <= width && pointY >= 0 && pointY <= height;
      const visible = inPicture && tag.ranges.some(([from, to]) => frame >= from && frame <= to);
      tag.element.classList.toggle('on', visible);
      if (!visible) continue;
      const y = clamp(pointY, format === 'tall' ? 44 : 24, height - (format === 'tall' ? 24 : 96));
      const room = tag.name.offsetWidth + (format === 'tall' ? LABEL_REACH_NARROW : LABEL_REACH);
      // On narrow screens a name near the edge moves to the other side of its dot.
      const onLeft = tag.onLeft ? x >= room : x > width - room;
      tag.element.classList.toggle('tag-left', onLeft);
      const left = onLeft ? clamp(x, room, width) : clamp(x, 8, width - room);
      tag.element.style.transform = `translate(${left.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  }

  /** Works out the frame that matches the scroll position and marks the current step. */
  function frameFromScroll() {
    const distance = well.offsetHeight - stage.offsetHeight;
    const position = clamp(-well.getBoundingClientRect().top / distance);
    let active = chapters[0];
    for (const chapter of chapters) if (chapter.start <= position) active = chapter;
    chapters.forEach((chapter, index) => {
      const progress = clamp((position - chapter.start) / chapter.share);
      chapter.element.classList.toggle('on', chapter === active);
      stepButtons[index].classList.toggle('on', chapter === active);
      stepButtons[index].firstElementChild.style.setProperty('--done', progress);
    });
    const moving = clamp((position - active.start) / active.share / MOVING_SHARE);
    return active.from + (active.to - active.from) * moving;
  }

  // Jumping to a step lands where its movement has finished, so the text matches the picture.
  stepButtons.forEach((button, index) => button.addEventListener('click', () => {
    const { start, share } = chapters[index];
    const distance = well.offsetHeight - stage.offsetHeight;
    const top = well.getBoundingClientRect().top + scrollY;
    pauseGlide();
    scrollTo({ top: top + (start + share * MOVING_SHARE) * distance });
  }));

  // ---------- the page climbs out of the hole by itself ----------

  let gliding = false;
  let glideReady = true;
  let glidePausedUntil = 0;
  let fingersDown = 0;
  let lastScrollY = scrollY;

  /** Keeps the automatic climb off while a link or button moves the page. */
  function pauseGlide() {
    gliding = false;
    glidePausedUntil = performance.now() + 2500;
  }

  /** Starts the climb when the reader scrolls down past the end of the drilling. */
  function watchForGlide() {
    const goingDown = scrollY > lastScrollY;
    lastScrollY = scrollY;
    if (gliding) return;
    const distance = well.offsetHeight - stage.offsetHeight;
    const wellTop = well.getBoundingClientRect().top + scrollY;
    const [drilling, parts] = chapters;
    const begin = wellTop + (drilling.start + drilling.share * MOVING_SHARE) * distance;
    const moved = (GLIDE_TO_FRAME - parts.from) / (parts.to - parts.from) * MOVING_SHARE;
    const finish = wellTop + (parts.start + parts.share * moved) * distance;
    if (scrollY < begin) glideReady = true;
    if (!glideReady || !goingDown || fingersDown || scrollY < begin || scrollY > finish) return;
    if (performance.now() < glidePausedUntil) return;
    glideReady = false;
    glide(scrollY, finish);
  }

  /** Scrolls gently from one position to another until the reader takes over. */
  function glide(from, to) {
    gliding = true;
    const started = performance.now();
    addEventListener('wheel', steer, { passive: false });
    const step = (now) => {
      const progress = clamp((now - started) / GLIDE_MS);
      if (gliding) scrollTo({ top: from + (to - from) * (0.5 - Math.cos(Math.PI * progress) / 2), behavior: 'instant' });
      if (gliding && progress < 1) {
        requestAnimationFrame(step);
        return;
      }
      gliding = false;
      removeEventListener('wheel', steer);
    };
    requestAnimationFrame(step);
  }

  /** Scrolling on keeps the climb going; scrolling back gives control back. */
  function steer(event) {
    if (event.deltaY < 0) gliding = false;
    else event.preventDefault();
  }

  addEventListener('touchstart', (event) => { fingersDown = event.touches.length; gliding = false; }, { passive: true });
  for (const type of ['touchend', 'touchcancel']) {
    addEventListener(type, (event) => { fingersDown = event.touches.length; requestTick(); }, { passive: true });
  }
  addEventListener('keydown', () => { gliding = false; });
  addEventListener('click', (event) => { if (event.target.closest('a[href^="#"]')) pauseGlide(); });

  // ---------- the 400 dots ----------

  const dotField = find('.dot-field');
  const dotContext = dotField.getContext('2d');
  let dotsPainted = -1;

  /** Draws the first `amount` of the 400 dots. */
  function paintDots(amount) {
    const ratio = Math.min(devicePixelRatio || 1, 2);
    const width = dotField.clientWidth;
    const rows = DOT_TOTAL / DOT_COLUMNS;
    const cell = width / DOT_COLUMNS;
    const height = cell * rows;
    const key = amount + width;
    if (key === dotsPainted || !width) return;
    dotsPainted = key;
    dotField.width = Math.round(width * ratio);
    dotField.height = Math.round(height * ratio);
    dotContext.scale(ratio, ratio);
    for (let index = 0; index < DOT_TOTAL; index += 1) {
      dotContext.fillStyle = index < amount ? '#f0713f' : 'rgba(255,255,255,.13)';
      dotContext.beginPath();
      dotContext.arc((index % DOT_COLUMNS + 0.5) * cell, (Math.floor(index / DOT_COLUMNS) + 0.5) * cell, cell * 0.33, 0, Math.PI * 2);
      dotContext.fill();
    }
  }

  // ---------- scroll ----------

  const header = find('.top');
  const hero = find('.hero');
  const heroPhoto = find('.hero img');
  const arc = find('.arc');
  const mapArt = find('.map-art');
  let ticking = false;

  /** Asks for one update on the next animation frame. */
  function requestTick() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      update();
    });
  }

  /** Redraws everything that depends on the scroll position. */
  function update() {
    const viewHeight = innerHeight;
    header.classList.toggle('solid', scrollY > hero.offsetHeight - 80);
    const wellBox = well.getBoundingClientRect();
    header.classList.toggle('away', !prefersStill && wellBox.top < 10 && wellBox.bottom > viewHeight * 0.6);

    if (prefersStill) {
      statementWords.forEach((word) => word.classList.add('on'));
      arc.style.strokeDashoffset = 0;
      paintDots(DOT_TOTAL);
      return;
    }
    if (scrollY < viewHeight) heroPhoto.style.transform = `translateY(${-scrollY * 0.08}px)`;

    const statementBox = statement.getBoundingClientRect();
    const read = clamp((viewHeight * 0.85 - statementBox.top) / (viewHeight * 0.35 + statementBox.height));
    statementWords.forEach((word, index) => word.classList.toggle('on', index / statementWords.length < read));

    const mapBox = mapArt.getBoundingClientRect();
    arc.style.strokeDashoffset = 1 - clamp((viewHeight * 0.75 - mapBox.top) / (mapBox.height * 0.75));

    const dotBox = dotField.getBoundingClientRect();
    paintDots(Math.round(DOT_TOTAL * clamp((viewHeight * 0.88 - dotBox.top) / (viewHeight * 0.6))));

    if (wellBox.top > viewHeight || wellBox.bottom < 0 || !filmStarted) return;
    wantedFrame = frameFromScroll();
    watchForGlide();
    // The picture trails the scroll slightly, which smooths out mouse wheels.
    const now = performance.now();
    const elapsed = Math.min(now - lastPaint, 50);
    lastPaint = now;
    const gap = wantedFrame - shownFrame;
    shownFrame = Math.abs(gap) < 0.05 || Math.abs(gap) > 120 ? wantedFrame : shownFrame + gap * (1 - Math.exp(-elapsed / FILM_EASE_MS));
    const whole = Math.round(shownFrame);
    keepDecoded(whole);
    paintFilm(whole);
    placeTags(shownFrame);
    if (shownFrame !== wantedFrame) requestTick();
  }

  addEventListener('scroll', requestTick, { passive: true });
  addEventListener('resize', requestTick);
  addEventListener('load', requestTick);

  /** Starts downloading the film shortly before it is needed. */
  function startFilm() {
    if (filmStarted || prefersStill) return;
    filmStarted = true;
    loadFilm();
    portrait.addEventListener('change', loadFilm);
  }
  new IntersectionObserver(([entry], observer) => {
    if (!entry.isIntersecting) return;
    startFilm();
    observer.disconnect();
  }, { rootMargin: '2500px 0px' }).observe(well);
  findAll('a[href="#pozzo"]').forEach((link) => link.addEventListener('click', startFilm));

  // A fully clipped element never intersects, so its parent is observed instead.
  findAll('.rv').forEach((element) => {
    new IntersectionObserver(([entry], observer) => {
      if (!entry.isIntersecting) return;
      element.classList.add('in');
      observer.disconnect();
    }, { rootMargin: '0px 0px -10% 0px' }).observe(element.parentElement);
  });

  let startLanguage = new URLSearchParams(location.search).get('lang');
  try {
    startLanguage ||= localStorage.lang;
  } catch {
    // Storage can be blocked; Italian is then the default.
  }
  setLanguage(startLanguage === 'en' ? 'en' : 'it');
})();
