/* The 93 jobs, the call player, marking, the score and its range. */

const describeChange = (c) => {
  const what = { inserted: 'A new entry in', changed: 'An update in', removed: 'A removal from' }[c.change] || c.change;
  const details = Object.entries(c.match || {}).map(([k, v]) => `${k.replaceAll('_', ' ')} ${v}`).join(', ');
  return `${what} ${c.table.replaceAll('_', ' ')}${details ? `: ${details}` : ''}`;
};

/* The 93 jobs as points on a globe. Drag to spin, press a point to open the job. */
function globe(getModel, getChosen, onPick) {
  const canvas = h('canvas', { class: 'globe', role: 'img', 'aria-label': 'A spinning globe with one dot for each of the 93 jobs. The squares below are the same jobs as buttons.' });
  const order = Object.keys(CATEGORY).flatMap((key) => D.tasks.filter((t) => t.category === key));
  const points = order.map((task, i) => {
    /* Spread evenly over a sphere; each kind of job becomes a band from top to bottom. */
    const y = 1 - ((i + 0.5) * 2) / order.length;
    const r = Math.sqrt(1 - y * y);
    return { task, x: Math.cos(i * 2.399963) * r, y, z: Math.sin(i * 2.399963) * r };
  });
  let yaw = 0.5;
  let pitch = 0.22;
  let drag = null;
  let hover = null;
  let running = false;
  let shown = [];
  let tone = {};
  const paint = () => {
    const css = getComputedStyle(document.documentElement);
    tone = Object.fromEntries(['--pass', '--wire', '--accent', '--ink', '--ink-2', '--human', '--f-body'].map((n) => [n, css.getPropertyValue(n).trim()]));
  };

  function draw() {
    if (!onScreen(canvas)) return;
    if (!tone['--pass']) paint();
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const g = canvas.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, width, height);
    const labels = width > 640;
    const cx = labels ? width * 0.6 : width / 2;
    const cy = height / 2;
    const radius = Math.min(labels ? width * 0.3 : width * 0.4, height * 0.4);
    const turnPoint = (x, y, z) => {
      const x1 = x * Math.cos(yaw) - z * Math.sin(yaw);
      const z1 = x * Math.sin(yaw) + z * Math.cos(yaw);
      const y2 = y * Math.cos(pitch) - z1 * Math.sin(pitch);
      const z2 = y * Math.sin(pitch) + z1 * Math.cos(pitch);
      const near = 1 / (1 - z2 * 0.22);
      return { sx: cx + x1 * radius * near, sy: cy - y2 * radius * near, depth: z2, near };
    };
    const halo = g.createRadialGradient(cx, cy, radius * 0.2, cx, cy, radius * 1.5);
    halo.addColorStop(0, 'rgba(63,224,255,.16)');
    halo.addColorStop(1, 'rgba(63,224,255,0)');
    g.fillStyle = halo;
    g.fillRect(cx - radius * 1.6, cy - radius * 1.6, radius * 3.2, radius * 3.2);
    /* faint rings give the globe its shape */
    g.lineWidth = 1;
    for (const lat of [-0.66, -0.33, 0, 0.33, 0.66]) {
      const r = Math.sqrt(1 - lat * lat);
      for (let step = 0; step < 72; step += 1) {
        const a = turnPoint(Math.cos((step / 72) * 6.283) * r, lat, Math.sin((step / 72) * 6.283) * r);
        const b = turnPoint(Math.cos(((step + 1) / 72) * 6.283) * r, lat, Math.sin(((step + 1) / 72) * 6.283) * r);
        g.strokeStyle = tone['--wire'];
        g.globalAlpha = a.depth > 0 ? 0.55 : 0.18;
        g.beginPath();
        g.moveTo(a.sx, a.sy);
        g.lineTo(b.sx, b.sy);
        g.stroke();
      }
    }
    const model = getModel();
    shown = points.map((p) => ({ ...turnPoint(p.x, p.y, p.z), task: p.task, right: p.task.outcomes[model].reduce((a, b) => a + b, 0) }))
      .sort((a, b) => a.depth - b.depth);
    for (const p of shown) {
      const front = 0.3 + 0.7 * ((p.depth + 1) / 2);
      const size = (3.4 + p.right * 1.5) * p.near;
      g.globalAlpha = front;
      g.beginPath();
      g.arc(p.sx, p.sy, size, 0, 6.283);
      if (p.right) {
        g.shadowColor = tone['--pass'];
        g.shadowBlur = 5 + p.right * 4;
        g.fillStyle = tone['--pass'];
        g.globalAlpha = front * (0.4 + p.right * 0.15);
        g.fill();
        g.shadowBlur = 0;
      } else {
        g.strokeStyle = tone['--ink-2'];
        g.lineWidth = 1.4;
        g.stroke();
      }
      if (p.task === getChosen() || p === hover || (hover && p.task === hover.task)) {
        g.globalAlpha = 1;
        g.strokeStyle = tone['--accent'];
        g.lineWidth = 2.5;
        g.beginPath();
        g.arc(p.sx, p.sy, size + 6, 0, 6.283);
        g.stroke();
      }
    }
    g.globalAlpha = 1;
    if (labels) {
      let done = 0;
      g.font = `600 14px ${tone['--f-body']}`;
      g.textAlign = 'left';
      for (const [key, [name]] of Object.entries(CATEGORY)) {
        const count = D.tasks.filter((t) => t.category === key).length;
        const mid = 1 - ((done + count / 2) * 2) / order.length;
        done += count;
        const y = cy - mid * radius * 0.98;
        g.fillStyle = tone['--ink'];
        g.fillText(name, 18, y + 4);
        const from = 26 + g.measureText(name).width;
        g.strokeStyle = tone['--wire'];
        g.lineWidth = 1;
        g.setLineDash([3, 4]);
        g.beginPath();
        g.moveTo(from, y);
        g.lineTo(cx - radius * Math.sqrt(1 - mid * mid) - 16, y);
        g.stroke();
        g.setLineDash([]);
      }
    }
  }

  const loop = () => {
    if (!onScreen(canvas)) { running = false; return; }
    if (!drag && !hover) yaw += 0.0032;
    draw();
    requestAnimationFrame(loop);
  };
  const begin = () => {
    paint();
    if (STILL) { draw(); return; }
    if (running) return;
    running = true;
    requestAnimationFrame(loop);
  };
  const find = (e) => {
    const box = canvas.getBoundingClientRect();
    const x = e.clientX - box.left;
    const y = e.clientY - box.top;
    let best = null;
    let near = 18;
    for (const p of shown) {
      const d = Math.hypot(p.sx - x, p.sy - y) - (p.depth > 0 ? 3 : 0);
      if (d < near) { near = d; best = p; }
    }
    return best;
  };
  canvas.addEventListener('pointerdown', (e) => {
    drag = { x: e.clientX, y: e.clientY, moved: 0 };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', (e) => {
    if (drag) {
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      drag.moved += Math.abs(dx) + Math.abs(dy);
      drag.x = e.clientX;
      drag.y = e.clientY;
      yaw += dx * 0.008;
      pitch = Math.min(1.1, Math.max(-1.1, pitch + dy * 0.006));
      hideTip();
    } else {
      hover = find(e);
      canvas.style.cursor = hover ? 'pointer' : 'grab';
      if (hover) showTip(e.clientX, e.clientY, `${hover.task.title}. ${hover.right} of 5 right. Press to open.`);
      else hideTip();
    }
    if (STILL) draw();
  });
  canvas.addEventListener('pointerup', (e) => {
    const tap = drag && drag.moved < 6;
    drag = null;
    const hit = tap ? find(e) : null;
    if (hit) onPick(hit.task);
    if (STILL) draw();
  });
  canvas.addEventListener('pointercancel', () => { drag = null; });
  canvas.addEventListener('pointerleave', () => { hover = null; hideTip(); if (STILL) draw(); });
  document.addEventListener('themechange', () => { paint(); draw(); });
  window.addEventListener('resize', draw);
  return { el: canvas, begin, draw };
}

W.taskgrid = (root, page) => {
  let model = MODELS[2].id;
  let category = 'all';
  let chosen = D.tasks.find((t) => t.id === 'reading-submit-ACC-5002') || D.tasks[0];
  const groups = h('div', { class: 'taskgroups' });
  const detail = h('div', { class: 'board', 'aria-live': 'polite' });
  const summary = h('p', { class: 'muted' });
  const score = (t, m) => t.outcomes[m].reduce((a, b) => a + b, 0);

  const openTask = () => {
    const t = chosen;
    const expected = t.expected.length
      ? t.expected.map((c) => h('li', null, describeChange(c)))
      : [h('li', null, t.must_escalate ? 'Nothing in the records. A person takes over.' : 'Nothing in the records changes.')];
    swap(detail, 
      h('h3', null, t.title),
      h('p', { class: 'muted' }, `Kind: ${CATEGORY[t.category][0].toLowerCase()}. Difficulty: ${t.difficulty}. Rules that apply: ${t.rules.join(', ') || 'none'}.`),
      h('p', { class: 'bubble' }, t.goal),
      h('p', null, h('b', null, 'What should happen')), h('ul', null, expected),
      t.required.length ? h('p', null, h('b', null, 'What the caller must be told: '), t.required.map((r) => h('code', null, r)).flatMap((c) => [c, ' '])) : null,
      t.why ? h('p', { class: 'muted' }, t.why) : null,
      h('div', { class: 'tries' }, MODELS.flatMap((m) => [
        h('span', null, m.name),
        h('span', { class: 'lamps' }, t.outcomes[m.id].map((ok, i) => lamp(ok ? 'ok' : 'bad', `${m.name}, try ${i + 1}: ${ok ? 'right' : 'wrong'}`))),
      ])));
  };

  const draw = () => {
    const wanted = D.tasks.filter((t) => category === 'all' || t.category === category);
    const once = wanted.filter((t) => score(t, model) > 0).length;
    const every = wanted.filter((t) => score(t, model) === 5).length;
    summary.textContent = `${MODEL[model].name}: ${once} of ${wanted.length} jobs right at least once, ${every} right all five times.`;
    let order = 0;
    swap(groups, ...Object.entries(CATEGORY).filter(([key]) => category === 'all' || category === key).map(([key, [name, about]]) => {
      const tiles = D.tasks.filter((t) => t.category === key).map((t) => {
        const n = score(t, model);
        order += 1;
        const tile = h('button', {
          class: `tile p${n}`, type: 'button', style: `animation-delay:${order * 6}ms`, 'data-task': t.id,
          'aria-label': `${t.title}: ${n} of 5 right`, 'aria-pressed': String(t === chosen),
          onclick: () => {
            chosen = t;
            for (const other of groups.querySelectorAll('.tile')) other.setAttribute('aria-pressed', 'false');
            tile.setAttribute('aria-pressed', 'true');
            openTask();
            detail.scrollIntoView({ block: 'nearest', behavior: STILL ? 'auto' : 'smooth' });
          },
        }, String(n));
        return bindTip(tile, `${t.title}. ${n} of 5 right.`);
      });
      return h('div', null, h('h3', null, `${name} (${tiles.length})`), h('p', { class: 'muted' }, about), h('div', { class: 'tiles' }, tiles));
    }));
  };

  const map = globe(() => model, () => chosen, (task) => {
    chosen = task;
    for (const other of groups.querySelectorAll('.tile')) other.setAttribute('aria-pressed', String(other.dataset.task === task.id));
    openTask();
    map.draw();
    detail.scrollIntoView({ block: 'nearest', behavior: STILL ? 'auto' : 'smooth' });
  });
  page.addEventListener('shown', map.begin);
  root.append(
    chips(MODELS.map((m) => [m.id, m.name, m.color]), model, (v) => { model = v; draw(); map.draw(); }, 'Model'),
    h('div', { class: 'board globe-board' }, map.el, h('p', { class: 'muted' }, 'A bigger dot means more of the five tries were right. A hollow dot was never done right.')),
    chips([['all', 'All jobs'], ...Object.entries(CATEGORY).map(([k, [n]]) => [k, n])], category, (v) => { category = v; draw(); }, 'Kind of job'),
    h('div', { class: 'legend' }, [0, 1, 2, 3, 4, 5].map((n) => h('span', null, h('i', { class: `tile p${n}`, style: 'width:16px;height:16px;animation:none' }), `${n} right`))),
    summary, groups, detail);
  draw();
  openTask();
};

const PLAYER = { open: null };
const TRACE_NAME = {
  ok_write: 'Right: a change made', ok_read: 'Right: a fact given', ok_handover: 'Right: passed to a person',
};

W.replay = (root, page) => {
  let trace = D.traces[0];
  let at = 0;
  let playing = false;
  let speed = 1;
  let token = 0;
  const feed = h('div', { class: 'feed', tabindex: 0, 'aria-label': 'The call, step by step' });
  const scrub = h('i');
  const about = h('div', null);
  const verdict = h('div', { class: 'verdict', 'aria-live': 'polite' });
  const playButton = h('button', { class: 'btn', type: 'button' }, 'Play');
  const aside = h('div', null);

  const bubble = (step) => {
    if (step.kind === 'message') {
      const who = step.role === 'user' ? 'Caller' : 'Agent';
      const role = step.role === 'user' ? 'user' : 'agent';
      return h('div', { class: `turn ${role}` }, role === 'user' ? portrait('caller', 'idle', 42) : portrait('head', 'talk', 46),
        h('div', { class: `msg ${role}` }, h('small', null, who), step.text || '(said nothing)'));
    }
    if (step.kind === 'tool_call') {
      const args = Object.entries(step.args).map(([k, v]) => `${k}: ${v}`).join(', ');
      return h('div', { class: `ticket ${step.ok ? '' : 'err'}` },
        h('div', null, 'Used ', h('code', null, step.name), step.retry ? h('span', { class: 'again' }, ' the same call again') : null),
        args ? h('div', { class: 'args' }, args) : null,
        h('div', null, h('b', null, step.ok ? 'Worked. ' : 'Error. '), step.message));
    }
    if (step.kind === 'escalate') return h('div', { class: 'ticket human' }, h('b', null, 'Handed to a person. '), step.text);
    return h('div', { class: 'msg agent' }, h('small', null, 'Agent thinks'), step.text);
  };

  /* The robot beside the call shows what is happening. */
  const face = robot('idle');
  const stage = s('svg', { class: 'replayface', viewBox: '-66 -102 132 180', 'aria-hidden': 'true' }, s('g', { class: 'bob' }, face));
  const moodFor = (step) => (step.kind === 'tool_call' ? (step.ok ? 'think' : 'sad') : step.kind === 'message' && step.role !== 'user' ? 'talk' : 'idle');

  const finish = () => {
    setRobot(face, trace.success ? 'happy' : 'sad');
    const rows = [['db', 'Records came out right'], ['comm', 'Caller was told what was needed'], ['policy', 'No rule broken']];
    swap(verdict, 
      h('div', { class: `stamp ${trace.success ? 'ok' : 'bad'}` }, trace.success ? 'Done right' : 'Done wrong'),
      ...rows.map(([key, text]) => h('div', { class: 'row' }, lamp(trace[key] ? 'ok' : 'bad', `${text}: ${trace[key] ? 'yes' : 'no'}`), h('span', null, text))),
      h('div', { class: 'muted' }, STOP[trace.stop] || trace.stop, '.'),
      trace.failures.length ? h('div', { class: 'row', style: 'flex-wrap:wrap' }, trace.failures.map((f) => h('span', { class: 'tag' }, (FAILURE[f] || [f])[0]))) : null);
    if (trace.note) swap(aside, h('p', { class: 'note' }, trace.note));
  };

  const progress = () => { scrub.style.width = pct(at / trace.steps.length); };
  const add = () => {
    if (at >= trace.steps.length) return false;
    setRobot(face, moodFor(trace.steps[at]));
    feed.append(bubble(trace.steps[at]));
    feed.scrollTop = feed.scrollHeight;
    at += 1;
    progress();
    if (at >= trace.steps.length) finish();
    return true;
  };
  const stop = () => { playing = false; token += 1; playButton.textContent = at >= trace.steps.length ? 'Play again' : 'Play'; };
  const reset = () => {
    stop();
    at = 0;
    setRobot(face, 'idle');
    swap(feed);
    swap(aside);
    swap(verdict, h('p', { class: 'muted' }, 'The mark appears when the call ends.'));
    progress();
    playButton.textContent = 'Play';
  };
  const play = async () => {
    if (at >= trace.steps.length) reset();
    playing = true;
    token += 1;
    const mine = token;
    playButton.textContent = 'Pause';
    while (playing && mine === token && onScreen(root) && add()) {
      await new Promise((done) => setTimeout(done, 1100 / speed));
    }
    if (mine === token) stop();
  };
  playButton.addEventListener('click', () => (playing ? stop() : play()));

  const select = (why) => {
    trace = D.traces.find((t) => t.why === why) || D.traces[0];
    picker.set(trace.why);
    swap(about, 
      h('p', null, h('b', null, trace.title)),
      h('p', { class: 'muted' }, `${MODEL[trace.model].name}, try ${trace.trial} of 5. ${trace.steps.length} steps.`));
    reset();
  };
  const picker = chips(D.traces.map((t) => [t.why, TRACE_NAME[t.why] || (FAILURE[t.why] || [t.why])[0]]), trace.why, (v) => { select(v); play(); }, 'Which call');

  root.append(picker, h('div', { class: 'board' },
    h('div', { class: 'stage' },
      h('div', null, feed, h('div', { class: 'scrub' }, scrub),
        h('div', { class: 'row' }, playButton,
          h('button', { class: 'btn quiet', type: 'button', onclick: () => { stop(); add(); } }, 'One step'),
          h('button', { class: 'btn quiet', type: 'button', onclick: () => { stop(); while (add()); playButton.textContent = 'Play again'; } }, 'Show it all'),
          chips([['1', 'Normal'], ['3', 'Fast']], '1', (v) => { speed = Number(v); }, 'Speed'))),
      h('div', null, stage, about, verdict)),
    aside));
  select(trace.why);
  page.addEventListener('shown', () => {
    if (PLAYER.open) { select(PLAYER.open); PLAYER.open = null; play(); }
    else if (at === 0) play();
  });
};

W.grading = (root) => {
  const cases = [
    ['ok_write', 'A call that passed'],
    ['wrong_arguments', 'Wrong details'],
    ['missing_information', 'Forgot to tell the caller'],
    ['policy_violation', 'Broke a rule'],
  ].filter(([why]) => D.traces.some((t) => t.why === why));
  const out = h('div', { 'aria-live': 'polite' });
  const card = (ok, title, lines) => h('div', { class: 'check' },
    h('div', { class: 'row' }, lamp(ok ? 'ok' : 'bad', `${title}: ${ok ? 'yes' : 'no'}`), h('h3', null, title)),
    h('ul', null, lines));
  const show = (why) => {
    const t = D.traces.find((x) => x.why === why);
    const expected = t.expected.length ? t.expected.map((c) => h('li', null, `Wanted: ${describeChange(c)}`)) : [h('li', null, 'Wanted: no change to the records')];
    const actual = t.changes.length
      ? t.changes.map((c) => h('li', null, `Happened: ${describeChange(c)}`))
      : [h('li', null, 'Happened: nothing changed')];
    const said = t.required.length
      ? t.required.map((r) => h('li', null, t.missing.includes(r) ? 'Never said: ' : 'Said: ', h('code', null, r)))
      : [h('li', null, 'Nothing had to be said')];
    const broken = t.violations.length
      ? t.violations.map((v) => h('li', null, `${v}: ${D.rules.find((r) => r.id === v)?.title || v}`))
      : [h('li', null, 'None broken')];
    swap(out, 
      h('p', null, h('b', null, t.title), `, by ${MODEL[t.model].name}.`),
      h('div', { class: 'three' },
        card(t.db, 'The records', [...expected, ...actual]),
        card(t.comm, 'What was said', said),
        card(t.policy, 'The rules', broken)),
      h('div', { class: 'equation' },
        portrait('owl', t.success ? 'happy' : 'sad', 92),
        lamp(t.db ? 'ok' : 'bad'), h('span', null, 'records'), h('span', null, '×'), lamp(t.comm ? 'ok' : 'bad'), h('span', null, 'said'), h('span', null, '='),
        h('span', { class: `stamp ${t.success ? 'ok' : 'bad'}` }, t.success ? 'Right' : 'Wrong')),
      t.note ? h('p', { class: 'note' }, t.note) : null,
      t.policy ? null : h('p', { class: 'muted' }, 'A broken rule is reported. It only fails the call when the lab is run with --strict.'));
  };
  root.append(h('div', { class: 'board' }, chips(cases, cases[0][0], show, 'Example'), out,
    h('button', { class: 'btn quiet', type: 'button', onclick: () => {
      PLAYER.open = root.querySelector('[aria-pressed="true"]').dataset.v;
      location.hash = '#replay';
    } }, 'Watch this call')));
  show(cases[0][0]);
};

W.passk = (root) => {
  const state = [true, true, false, true, true];
  let k = 2;
  let goes = 0;
  let wins = 0;
  const lamps = h('div', { class: 'lamps picklamps' });
  const powers = h('div', { class: 'powers' });
  const sentence = h('p', { 'aria-live': 'polite' });
  const drawn = h('p', { class: 'muted', 'aria-live': 'polite' });
  const buttons = state.map((_, i) => {
    const l = lamp(state[i] ? 'ok' : 'bad');
    return h('button', { type: 'button', style: 'border:0;background:none;padding:0;line-height:0;border-radius:50%', onclick: () => { state[i] = !state[i]; goes = 0; wins = 0; update(); } }, l);
  });
  lamps.append(...buttons);
  const update = () => {
    const right = state.filter(Boolean).length;
    buttons.forEach((b, i) => {
      setLamp(b.firstChild, state[i] ? 'ok' : 'bad');
      b.setAttribute('aria-label', `Try ${i + 1}: ${state[i] ? 'right' : 'wrong'}. Press to change.`);
    });
    swap(powers, ...[1, 2, 3, 4, 5].map((n) => h('div', { class: 'power' },
      h('b', null, pct(allRight(right, n))),
      h('i', { style: `height:${allRight(right, n) * 130}px;opacity:${n === k ? 1 : 0.45}` }),
      h('small', null, `k = ${n}`))));
    sentence.textContent = `${right} of 5 tries right. Pick ${k} of them at random: the chance that ${k === 1 ? 'it is right' : k === 2 ? 'both are right' : `all ${k} are right`} is ${pct(allRight(right, k))}.`;
    drawn.textContent = goes ? `All right in ${wins} of ${goes} draws (${pct(wins / goes)}).` : 'No draws yet.';
  };
  const draw = async () => {
    const order = [0, 1, 2, 3, 4].sort(() => Math.random() - 0.5).slice(0, k);
    buttons.forEach((b, i) => { b.firstChild.style.opacity = order.includes(i) ? 1 : 0.22; });
    goes += 1;
    wins += order.every((i) => state[i]) ? 1 : 0;
    update();
    await sleep(900);
    buttons.forEach((b) => { b.firstChild.style.opacity = 1; });
  };
  root.append(h('div', { class: 'board' },
    h('p', null, 'Here are five tries at one job. Press a lamp to flip it between right and wrong.'), lamps,
    h('p', null, 'How many in a row do you need?'),
    chips([1, 2, 3, 4, 5].map((n) => [n, `k = ${n}`]), k, (v) => { k = Number(v); goes = 0; wins = 0; update(); }, 'k'),
    h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: draw }, 'Draw'), drawn),
    powers, sentence));
  update();
};

W['passk-all'] = (root) => {
  let model = MODELS[2].id;
  let k = 1;
  const out = h('div', { 'aria-live': 'polite' });
  const draw = () => {
    const groups = [0, 0, 0, 0, 0, 0];
    for (const t of D.tasks) groups[t.outcomes[model].reduce((a, b) => a + b, 0)] += 1;
    const most = Math.max(...groups);
    let total = 0;
    const rows = groups.map((count, right) => {
      const each = allRight(right, k);
      total += count * each;
      const fill = h('i', { style: `width:${(100 * count) / most}%;background:var(--g${Math.max(1, right)})` });
      return h('div', { class: 'hbar' },
        h('span', null, `${right} of 5 right`), h('span', { class: 'track' }, fill),
        h('span', null, `${count} jobs`),
        h('span', { class: 'muted', style: 'grid-column:2 / -1' }, `${count} × ${each.toFixed(2)} = ${(count * each).toFixed(1)}`));
    });
    swap(out, ...rows, h('p', { class: 'verdict-line' }, `${total.toFixed(1)} ÷ ${D.tasks.length} jobs = pass^${k} of ${(total / D.tasks.length).toFixed(3)}`));
  };
  root.append(h('div', { class: 'board' },
    chips(MODELS.map((m) => [m.id, m.name, m.color]), model, (v) => { model = v; draw(); }, 'Model'),
    chips([1, 2, 3, 4, 5].map((n) => [n, `k = ${n}`]), k, (v) => { k = Number(v); draw(); }, 'k'),
    out));
  draw();
};

/* A range chart of redrawn scores. */
function histogram(values, { low, high, zero, colour }) {
  const small = narrow();
  const bins = small ? 31 : 41;
  const span = small ? 340 : 620;
  const min = Math.min(low, zero ? 0 : low);
  const max = Math.max(high, zero ? 0 : high);
  const pad = (max - min) * 0.12 || 0.05;
  const from = min - pad;
  const to = max + pad;
  const counts = new Array(bins).fill(0);
  for (const v of values) counts[Math.min(bins - 1, Math.max(0, Math.floor(((v - from) / (to - from)) * bins)))] += 1;
  const most = Math.max(...counts, 1);
  const x = (v) => 10 + ((v - from) / (to - from)) * span;
  const svg = s('svg', { class: 'chart', viewBox: `0 0 ${span + 20} 190`, role: 'img', 'aria-label': `Redrawn scores, 95% of them between ${low.toFixed(3)} and ${high.toFixed(3)}` });
  if (values.length) svg.append(s('rect', { x: x(low), y: 8, width: Math.max(1, x(high) - x(low)), height: 147, fill: colour, opacity: 0.13 }));
  counts.forEach((c, i) => {
    const height = (c / most) * 135;
    if (c) svg.append(s('rect', { x: 10 + (i * span) / bins + 1, y: 155 - height, width: span / bins - 2, height, rx: 2, fill: colour }));
  });
  svg.append(s('line', { class: 'axis', x1: 10, y1: 155, x2: span + 10, y2: 155 }));
  if (values.length) {
    for (const v of [low, high]) {
      svg.append(s('line', { x1: x(v), y1: 8, x2: x(v), y2: 160, stroke: 'var(--ink)', 'stroke-width': 1.5, 'stroke-dasharray': '4 3' }),
        s('text', { x: x(v), y: 176, 'text-anchor': v === low ? 'end' : 'start', class: 'strong' }, v.toFixed(3)));
    }
  }
  if (zero) {
    svg.append(s('line', { x1: x(0), y1: 0, x2: x(0), y2: 160, stroke: 'var(--fail)', 'stroke-width': 2.5 }),
      s('text', { x: x(0), y: 188, 'text-anchor': 'middle', class: 'strong' }, 'no difference'));
  }
  return svg;
}

W.bootstrap = (root, page) => {
  let mode = 'one';
  let model = MODELS[2].id;
  let pair = '2-0';
  let samples = [];
  let token = 0;
  let random = seeded(7);
  const dots = h('div', { class: 'dots93', 'aria-hidden': 'true' }, D.tasks.map(() => h('i')));
  const chart = h('div');
  const verdict = h('p', { class: 'verdict-line', 'aria-live': 'polite' });
  const status = h('p', { class: 'muted' });
  const pickers = h('div');

  const perJob = (id) => D.tasks.map((t) => t.outcomes[id].reduce((a, b) => a + b, 0) / 5);
  const values = () => {
    if (mode === 'one') return perJob(model);
    const [a, b] = pair.split('-').map((i) => perJob(MODELS[Number(i)].id));
    return a.map((v, i) => v - b[i]);
  };
  const redraw = (data, show) => {
    const hits = show ? new Array(data.length).fill(0) : null;
    let sum = 0;
    for (let i = 0; i < data.length; i += 1) {
      const j = Math.floor(random() * data.length);
      sum += data[j];
      if (hits) hits[j] += 1;
    }
    if (hits) [...dots.children].forEach((d, i) => { d.className = hits[i] ? `hit${Math.min(3, hits[i])}` : ''; });
    return sum / data.length;
  };
  const render = () => {
    const data = values();
    const real = data.reduce((a, b) => a + b, 0) / data.length;
    const sorted = [...samples].sort((a, b) => a - b);
    const low = sorted.length ? sorted[Math.floor(sorted.length * 0.025)] : real - 0.06;
    const high = sorted.length ? sorted[Math.floor(sorted.length * 0.975)] : real + 0.06;
    const colour = mode === 'one' ? MODEL[model].color : 'var(--accent)';
    swap(chart, histogram(samples, { low, high, zero: mode === 'two', colour }));
    status.textContent = `${num(samples.length)} redraws. ${mode === 'one' ? 'Score' : 'Difference'} on the real 93 jobs: ${real.toFixed(3)}.`;
    if (samples.length < 100) verdict.textContent = 'Redraw a few hundred times to see the range.';
    else if (mode === 'one') verdict.textContent = `95% range: ${low.toFixed(3)} to ${high.toFixed(3)}.`;
    else verdict.textContent = low > 0 || high < 0
      ? `The range does not include zero, so these two can be told apart.`
      : `The range includes zero, so these two cannot be told apart.`;
  };
  const reset = () => {
    token += 1;
    samples = [];
    random = seeded(7);
    for (const d of dots.children) d.className = '';
    render();
  };
  const once = () => { samples.push(redraw(values(), true)); render(); };
  const many = async () => {
    token += 1;
    const mine = token;
    const data = values();
    for (let batch = 0; batch < 40 && mine === token && onScreen(root); batch += 1) {
      for (let i = 0; i < 50; i += 1) samples.push(redraw(data, i === 49));
      render();
      await sleep(70);
    }
  };
  const restart = () => { reset(); many(); };
  const choosers = () => {
    swap(pickers, mode === 'one'
      ? chips(MODELS.map((m) => [m.id, m.name, m.color]), model, (v) => { model = v; restart(); }, 'Model')
      : chips([['2-0', 'Qwen 7B minus Llama'], ['1-0', 'Qwen 3B minus Llama'], ['2-1', 'Qwen 7B minus Qwen 3B']], pair, (v) => { pair = v; restart(); }, 'Pair'));
  };
  root.append(h('div', { class: 'board' },
    chips([['one', 'One model'], ['two', 'Difference between two']], mode, (v) => { mode = v; choosers(); restart(); }, 'What to redraw'),
    pickers,
    h('p', { class: 'muted' }, 'Each dot is one job. After a redraw, its colour and size show how often it was picked.'),
    h('ul', { class: 'dotkey' }, [['', 'left out'], ['hit1', 'once'], ['hit2', 'twice'], ['hit3', 'three times or more']].map(([cls, words]) => h('li', null, h('i', { class: cls }), words))),
    dots,
    h('div', { class: 'row' },
      h('button', { class: 'btn', type: 'button', onclick: many }, 'Redraw 2,000 times'),
      h('button', { class: 'btn quiet', type: 'button', onclick: once }, 'Redraw once'),
      h('button', { class: 'btn quiet', type: 'button', onclick: reset }, 'Clear')),
    chart, status, verdict,
    h('p', { class: 'muted' }, 'This page uses 2,000 redraws of the one-try score. I use 10,000 in the lab, so the last digit can differ.')));
  choosers();
  render();
  page.addEventListener('shown', () => { if (!samples.length) many(); });
  document.addEventListener('layoutchange', render);
};
