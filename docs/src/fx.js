/* The reading bar, arrow keys, a hint on every page and the guided tour. */

const HINTS = {
  overview: 'Watch the five lamps, then press “Try another job.” Every character is a button.',
  idea: 'Move the two sliders, then send current through the switches.',
  pipeline: 'Press any box to see what it does.',
  company: 'Press a rule to see which model broke it most often.',
  tasks: 'Drag the globe to spin it. Press a dot to open that job.',
  replay: 'Pick a call and watch it play. The robot’s face shows how it ended.',
  grading: 'Switch between the examples and watch the owl.',
  passk: 'Press a lamp to flip it, then press “Draw.”',
  bootstrap: 'Watch the range build, then try “Difference between two.”',
  results: 'Point at the chart to read the values.',
  failures: 'Press a label, then watch a real example of it.',
  gate: 'Drag the slider to hand more calls to a person.',
  quickstart: 'Press the steps to see what each command prints.',
  code: 'Press a folder or file to see what it is for.',
  export: 'Press a box to see its fields.',
  testing: 'Open the table to see the same numbers.',
  limits: 'Each card ends with what could be done next.',
  diary: 'Start at the top, with the oldest entry.',
  glossary: 'Type a word to find it.',
};

function readingBar() {
  const bar = document.getElementById('readbar');
  const move = () => {
    const room = document.documentElement.scrollHeight - window.innerHeight;
    bar.style.transform = `scaleX(${room > 0 ? Math.min(1, window.scrollY / room) : 0})`;
  };
  window.addEventListener('scroll', move, { passive: true });
  window.addEventListener('hashchange', move);
}

function guide() {
  const pages = [...document.querySelectorAll('.page')];
  const now = () => Math.max(0, pages.findIndex((p) => p.classList.contains('on')));
  const go = (i) => { if (pages[i]) location.hash = `#${pages[i].id}`; };

  /* A short "what to try" under every page's opening line. */
  for (const page of pages) {
    const after = page.querySelector('.lead');
    after.after(h('p', { class: 'try' }, portrait('head', 'happy', 34), h('span', null, h('b', null, 'Try this: '), HINTS[page.id])));
  }

  let touring = false;
  const title = h('b', null);
  const text = h('span', null);
  const count = h('small', null);
  const face = h('div', { class: 'tourface' }, portrait('robot', 'happy', 64));
  const back = h('button', { class: 'btn quiet', type: 'button', onclick: () => go(now() - 1) }, 'Back');
  const next = h('button', { class: 'btn', type: 'button', onclick: () => (now() === pages.length - 1 ? stop() : go(now() + 1)) }, 'Next');
  const close = h('button', { class: 'tourclose', type: 'button', 'aria-label': 'End the tour', onclick: () => stop() }, '×');
  const bar = h('div', { class: 'tour', hidden: true, role: 'region', 'aria-label': 'Guided tour' },
    face, h('div', { class: 'tourtext', 'aria-live': 'polite' }, title, text, count), h('div', { class: 'row' }, back, next), close);
  document.body.append(bar);

  function sync() {
    if (!touring) return;
    const i = now();
    title.textContent = pages[i].dataset.title;
    text.textContent = HINTS[pages[i].id];
    count.textContent = `Stop ${i + 1} of ${pages.length}`;
    back.disabled = i === 0;
    next.textContent = i === pages.length - 1 ? 'Finish' : 'Next';
  }
  function stop() {
    touring = false;
    bar.hidden = true;
    document.body.classList.remove('touring');
  }
  const start = () => {
    touring = true;
    bar.hidden = false;
    document.body.classList.add('touring');
    sync();
  };
  window.addEventListener('hashchange', sync);

  for (const spot of document.querySelectorAll('[data-tour]')) {
    spot.append(h('button', { class: 'btn tourstart', type: 'button', onclick: () => { document.body.classList.remove('menu-open'); document.getElementById('scrim').hidden = true; start(); } }, 'Take the guided tour'));
  }

  document.addEventListener('keydown', (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.target.closest && e.target.closest('input, select, textarea, canvas')) return;
    if (e.key === 'ArrowRight') go(now() + 1);
    if (e.key === 'ArrowLeft') go(now() - 1);
  });
}

function extras() {
  readingBar();
  guide();
}
