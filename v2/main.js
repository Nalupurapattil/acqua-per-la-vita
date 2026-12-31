/**
 * Acqua per la vita, version 2: language switch, menu, share button, the well
 * film and the scenes that follow the scroll. The film is a video that plays
 * once when it comes on screen, then rests on its last picture; its texts and
 * labels follow the video's clock.
 */
(() => {
  'use strict';

  /** Changes with every new version of the film, so browsers fetch it again. */
  const FILM_VERSION = 1;
  /** Share of the section that must be on screen for the film to run. */
  const FILM_VISIBLE_SHARE = 0.4;
  const HEVC = 'video/mp4; codecs="hvc1.1.6.L123.B0"';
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
  const playButton = find('.stage-play');
  const chapters = findAll('.chapter');
  const stepButtons = findAll('.steps button');
  const tags = findAll('.tag').map((element) => ({
    element,
    name: element.firstElementChild,
    point: element.dataset.point,
    ranges: element.dataset.show.split(' ').map((range) => range.split('-').map(Number)),
    onLeft: element.classList.contains('tag-left'),
  }));
  const portrait = matchMedia('(max-aspect-ratio: 4/5)');

  let format = null;
  let timing = null;
  let filmOnScreen = false;
  // Visitors who asked their browser to save data start the film themselves.
  let pausedByReader = Boolean(navigator.connection?.saveData);

  /** Loads the film that fits the screen shape, keeping the current moment. */
  function loadFilm() {
    const chosen = portrait.matches ? 'tall' : 'wide';
    if (chosen === format) return;
    const moment = film.currentTime || 0;
    format = chosen;
    timing = null;
    // HEVC is lighter; browsers that cannot play it get H.264, which works everywhere.
    const codec = film.canPlayType(HEVC) ? 'hevc' : 'h264';
    film.poster = `film/${chosen}-poster.avif?v=${FILM_VERSION}`;
    film.src = `film/${chosen}-${codec}.mp4?v=${FILM_VERSION}`;
    film.preload = pausedByReader ? 'none' : 'auto';
    if (moment) film.currentTime = moment;
    fetch(`film/${chosen}.json?v=${FILM_VERSION}`).then((response) => response.json()).then((data) => {
      if (format !== chosen) return;
      timing = data;
      showMoment(film.currentTime);
    }).catch(() => { /* Without the timing file the film still plays, only without texts in step. */ });
    runFilm();
  }

  /** Plays while the section is on screen, unless the reader paused it. */
  function runFilm() {
    if (!format) return;
    if (!filmOnScreen || pausedByReader) {
      film.pause();
      // A finished film starts over the next time the reader comes by.
      if (film.ended && !filmOnScreen) film.currentTime = 0;
      return;
    }
    if (film.ended) return;
    // Power saving can forbid automatic playback; the play button then starts it.
    film.play().catch(() => showPlayState());
  }

  /** Keeps the button in line with what the film is doing. */
  function showPlayState() {
    stage.classList.toggle('paused', film.paused && !film.ended);
    stage.classList.toggle('ended', film.ended);
    playButton.setAttribute('aria-pressed', String(!film.paused));
  }

  /** Follows every picture of the video. */
  function followFilm(now, frame) {
    showMoment(frame ? frame.mediaTime : film.currentTime);
    if (!film.paused) watchNextPicture();
  }
  let watching = 0;

  /** Asks to be called at the next picture; older browsers use the screen refresh. */
  function watchNextPicture() {
    if (film.requestVideoFrameCallback) {
      film.cancelVideoFrameCallback(watching);
      watching = film.requestVideoFrameCallback(followFilm);
      return;
    }
    cancelAnimationFrame(watching);
    watching = requestAnimationFrame(() => followFilm());
  }

  film.addEventListener('play', () => { showPlayState(); watchNextPicture(); });
  film.addEventListener('pause', showPlayState);
  film.addEventListener('ended', showPlayState);
  film.addEventListener('seeked', () => { showPlayState(); showMoment(film.currentTime); });

  /** Starts or stops the film at the reader's request. */
  function togglePlay() {
    pausedByReader = !film.paused && !film.ended;
    if (pausedByReader) film.pause();
    else film.play().catch(showPlayState);
  }
  playButton.addEventListener('click', togglePlay);
  // Browsers may stop a silent video in a hidden tab; it goes on when the reader returns.
  document.addEventListener('visibilitychange', () => { if (!document.hidden) runFilm(); });

  stepButtons.forEach((button, index) => button.addEventListener('click', () => {
    if (!timing) return;
    film.currentTime = timing.starts[index] + 0.02;
    pausedByReader = false;
    film.play().catch(showPlayState);
  }));

  /** Shows the text, progress and labels that belong to a moment of the film. */
  function showMoment(seconds) {
    if (!timing) return;
    const { starts, duration, rate, pictures } = timing;
    let active = 0;
    starts.forEach((start, index) => { if (seconds >= start) active = index; });
    chapters.forEach((chapter, index) => {
      const end = index + 1 < starts.length ? starts[index + 1] : duration;
      chapter.classList.toggle('on', index === active);
      stepButtons[index].classList.toggle('on', index === active);
      stepButtons[index].firstElementChild.style.setProperty('--done', clamp((seconds - starts[index]) / (end - starts[index])));
    });
    // The timing file says which rendered picture is on screen; labels are tied to pictures.
    const sample = Math.min(seconds * rate, pictures.length - 1);
    const before = pictures[Math.floor(sample)];
    const after = pictures[Math.min(Math.floor(sample) + 1, pictures.length - 1)];
    placeTags(before + (after - before) * (sample % 1));
  }

  /** Returns how a picture covers the stage, like CSS object-fit: cover. */
  function coverBox(width, height, stageWidth, stageHeight) {
    const scale = Math.max(stageWidth / width, stageHeight / height);
    return { x: (stageWidth - width * scale) / 2, y: (stageHeight - height * scale) / 2, width: width * scale, height: height * scale };
  }

  /** Places the part names on top of the film. */
  function placeTags(frame) {
    const width = film.clientWidth;
    const height = film.clientHeight;
    const box = format === 'tall' ? coverBox(9, 16, width, height) : coverBox(16, 9, width, height);
    const whole = Math.floor(frame);
    const part = frame - whole;
    for (const tag of tags) {
      const track = timing.points[tag.point];
      const here = track[whole];
      const next = track[Math.min(whole + 1, track.length - 1)];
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
  }

  addEventListener('scroll', requestTick, { passive: true });
  addEventListener('resize', () => {
    requestTick();
    showMoment(film.currentTime);
  });
  addEventListener('load', requestTick);

  if (!prefersStill) {
    // The download starts shortly before the film is needed.
    new IntersectionObserver(([entry], observer) => {
      if (!entry.isIntersecting) return;
      loadFilm();
      portrait.addEventListener('change', loadFilm);
      observer.disconnect();
    }, { rootMargin: '1500px 0px' }).observe(well);
    new IntersectionObserver((entries) => {
      // A fast scroll reports several positions at once; the last one counts.
      filmOnScreen = entries[entries.length - 1].intersectionRatio >= FILM_VISIBLE_SHARE;
      runFilm();
    }, { threshold: [0, FILM_VISIBLE_SHARE] }).observe(stage);
  }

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
