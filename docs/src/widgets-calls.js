/* The 93 jobs, the call player, marking, the score and its range. */

const describeChange = (c) => {
  const what = { inserted: 'A new entry in', changed: 'An update in', removed: 'A removal from' }[c.change] || c.change;
  const details = Object.entries(c.match || {}).map(([k, v]) => `${k.replaceAll('_', ' ')} ${v}`).join(', ');
  return `${what} ${c.table.replaceAll('_', ' ')}${details ? `: ${details}` : ''}`;
};

W.taskgrid = (root) => {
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
      h('p', { class: 'muted' }, `${CATEGORY[t.category][0]}. Marked ${t.difficulty}. Rules in play: ${t.rules.join(', ') || 'none'}.`),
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
          class: `tile p${n}`, type: 'button', style: `animation-delay:${order * 6}ms`,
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

  root.append(
    chips(MODELS.map((m) => [m.id, m.name, m.color]), model, (v) => { model = v; draw(); }, 'Model'),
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

  const bubble = (step) => {
    if (step.kind === 'message') {
      const who = step.role === 'user' ? 'Caller' : 'Agent';
      return h('div', { class: `msg ${step.role === 'user' ? 'user' : 'agent'}` }, h('small', null, who), step.text || '(said nothing)');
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

  const finish = () => {
    const rows = [['db', 'Records came out right'], ['comm', 'Caller was told what was needed'], ['policy', 'No rule broken']];
    swap(verdict, 
      h('div', { class: `stamp ${trace.success ? 'ok' : 'bad'}` }, trace.success ? 'Done right' : 'Done wrong'),
      ...rows.map(([key, text]) => h('div', { class: 'row' }, lamp(trace[key] ? 'ok' : 'bad', `${text}: ${trace[key] ? 'yes' : 'no'}`), h('span', null, text))),
      h('div', { class: 'muted' }, STOP[trace.stop] || trace.stop, '.'),
      trace.failures.length ? h('div', { class: 'row', style: 'flex-wrap:wrap' }, trace.failures.map((f) => h('span', { class: 'tag' }, (FAILURE[f] || [f])[0]))) : null,
      trace.note ? h('p', { class: 'note' }, trace.note) : null);
  };

  const progress = () => { scrub.style.width = pct(at / trace.steps.length); };
  const add = () => {
    if (at >= trace.steps.length) return false;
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
    swap(feed);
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
      h('div', null, about, verdict))));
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
    sentence.textContent = `${right} of 5 tries right. Pick ${k} of them at random: the chance that all ${k} are right is ${pct(allRight(right, k))}.`;
    drawn.textContent = goes ? `All right in ${wins} of ${goes} draws (${pct(wins / goes)}).` : 'Press “Draw” to try it.';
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
    h('p', null, 'One job, five tries. Press a lamp to flip it between right and wrong.'), lamps,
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
      ? `The range misses zero, so these two can be told apart.`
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
    h('p', { class: 'muted' }, 'Each dot is one job. After a redraw: grey was left out, teal picked once, copper twice, red three times or more.'),
    dots,
    h('div', { class: 'row' },
      h('button', { class: 'btn', type: 'button', onclick: many }, 'Redraw 2,000 times'),
      h('button', { class: 'btn quiet', type: 'button', onclick: once }, 'Redraw once'),
      h('button', { class: 'btn quiet', type: 'button', onclick: reset }, 'Clear')),
    chart, status, verdict,
    h('p', { class: 'muted' }, 'This page uses 2,000 redraws of the one-try score. The lab uses 10,000, so the last digit can differ.')));
  choosers();
  render();
  page.addEventListener('shown', () => { if (!samples.length) many(); });
  document.addEventListener('layoutchange', render);
};
