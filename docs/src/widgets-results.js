/* What was found: scoreboard, failures and the hand-over model. */

/* pass^k lines with their ranges. Shared by the real and scripted models. */
function reliabilityChart(models, colours) {
  const small = narrow();
  const W_ = small ? 370 : 660;
  const left = small ? 44 : 56;
  const right = small ? 356 : 506;
  const x = (k) => left + ((k - 1) / 4) * (right - left);
  const top = Math.max(...models.flatMap((m) => m.pass_hat.map((p) => p.ci_high)));
  const max = top > 0.5 ? 1 : Math.ceil(top * 20) / 20;
  const y = (v) => 250 - (v / max) * 225;
  const svg = s('svg', { class: 'chart', viewBox: `0 0 ${W_} ${small ? 318 : 292}`, role: 'img', 'aria-label': 'Reliability score against tries in a row, one line for each model. The table below gives the values.' });
  for (let i = 0; i <= 4; i += 1) {
    const v = (max * i) / 4;
    svg.append(s('line', { class: 'grid', x1: left, x2: right, y1: y(v), y2: y(v) }),
      s('text', { x: left - 8, y: y(v) + 4, 'text-anchor': 'end' }, pct(v, max < 0.2 ? 1 : 0)));
  }
  for (let k = 1; k <= 5; k += 1) svg.append(s('text', { x: x(k), y: 270, 'text-anchor': 'middle' }, String(k)));
  svg.append(s('text', { x: (left + right) / 2, y: 288, 'text-anchor': 'middle' }, 'tries that must all be right'));
  const ends = [];
  models.forEach((m, i) => {
    const colour = colours[i];
    const band = [...m.pass_hat.map((p) => `${x(p.k)},${y(p.ci_high)}`), ...[...m.pass_hat].reverse().map((p) => `${x(p.k)},${y(p.ci_low)}`)].join(' ');
    svg.append(s('polygon', { points: band, fill: colour, opacity: 0.14 }));
    const line = s('polyline', { points: m.pass_hat.map((p) => `${x(p.k)},${y(p.value)}`).join(' '), fill: 'none', stroke: colour, 'stroke-width': 2.5, 'stroke-linejoin': 'round' });
    svg.append(line);
    if (!STILL) {
      requestAnimationFrame(() => {
        if (!line.getTotalLength) return;
        const length = line.getTotalLength();
        line.animate([{ strokeDasharray: `${length} ${length}`, strokeDashoffset: length }, { strokeDasharray: `${length} ${length}`, strokeDashoffset: 0 }], { duration: 900, easing: 'ease-out' });
      });
    }
    for (const p of m.pass_hat) svg.append(s('circle', { cx: x(p.k), cy: y(p.value), r: 4.5, fill: colour, stroke: 'var(--panel)', 'stroke-width': 2 }));
    ends.push({ name: m.name, colour, at: y(m.pass_hat[0].value) });
  });
  /* Name each line at its start value, pushed apart so names never overlap. */
  ends.sort((a, b) => a.at - b.at);
  ends.forEach((e, i) => { e.label = Math.max(e.at, i ? ends[i - 1].label + 18 : 20); });
  ends.forEach((e, i) => {
    const at = small ? [14 + i * 122, 312] : [520, e.label];
    svg.append(s('circle', { cx: at[0], cy: at[1] - 4, r: 5, fill: e.colour }), s('text', { x: at[0] + 10, y: at[1], class: 'strong' }, e.name));
  });
  const cross = s('line', { y1: 25, y2: 250, stroke: 'var(--ink-2)', 'stroke-dasharray': '3 3', opacity: 0 });
  const catcher = s('rect', { x: left - 20, y: 10, width: right - left + 40, height: 250, fill: 'transparent' });
  catcher.addEventListener('pointermove', (e) => {
    const box = svg.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W_;
    const k = Math.min(5, Math.max(1, Math.round(((px - left) / (right - left)) * 4) + 1));
    cross.setAttribute('x1', x(k));
    cross.setAttribute('x2', x(k));
    cross.setAttribute('opacity', 1);
    showTip(e.clientX, e.clientY, `k = ${k}. ${models.map((m) => `${m.name}: ${pct(m.pass_hat[k - 1].value, 1)}`).join('. ')}`);
  });
  catcher.addEventListener('pointerleave', () => { cross.setAttribute('opacity', 0); hideTip(); });
  svg.append(cross, catcher);
  return svg;
}

const reliabilityTable = (models) => h('details', { class: 'hood' }, h('summary', null, 'The same numbers as a table'),
  h('div', { class: 'scroll' }, h('table', null,
    h('thead', null, h('tr', null, h('th', null, 'k'), models.map((m) => h('th', null, m.name)))),
    h('tbody', null, [0, 1, 2, 3, 4].map((i) => h('tr', null, h('td', { class: 'num' }, String(i + 1)),
      models.map((m) => {
        const p = m.pass_hat[i];
        return h('td', { class: 'num', style: 'text-align:left' }, `${p.value.toFixed(3)} [${p.ci_low.toFixed(3)}, ${p.ci_high.toFixed(3)}]`);
      })))))));

W.scoreboard = (root, page) => {
  const cards = h('div', { class: 'stats' }, MODELS.map((m) => h('div', { class: 'stat', style: `border-top:7px solid ${m.color}` },
    h('b', null, `${m.right}`, h('span', { style: 'font:400 var(--t-text) var(--f-body);color:var(--ink-2)' }, ` of ${m.runs}`)),
    h('span', null, `calls right for ${m.name}, which got ${m.tasks_once} of ${m.tasks} jobs right at least once.`))));
  const chart = h('div', { class: 'scroll' });
  root.append(cards, h('div', { class: 'board' },
    h('h3', null, 'The score drops fast as more tries must be right'),
    h('p', { class: 'muted' }, 'The shaded bands are 95% ranges.'),
    chart, reliabilityTable(MODELS)));
  const draw = () => swap(chart, reliabilityChart(MODELS, MODELS.map((m) => m.color)));
  page.addEventListener('shown', draw);
  document.addEventListener('layoutchange', draw);
};

W.bycategory = (root) => {
  const times = (m) => (m.handed_on_escalate[0] === 1 ? 'once' : `${m.handed_on_escalate[0]} times`);
  const fills = [];
  const board = h('div', { class: 'board' }, modelLegend(), Object.entries(CATEGORY).map(([key, [name]]) => h('div', { style: 'margin-bottom:var(--space)' },
    h('h3', null, name),
    MODELS.map((m) => {
      const [right, total] = m.category[key];
      const fill = h('i', { style: `background:${m.color}` });
      fills.push([fill, (100 * right) / total]);
      return h('div', { class: 'hbar' }, h('span', { class: 'muted' }, m.name), h('span', { class: 'track' }, fill), h('span', null, `${right} of ${total}`));
    }))),
    h('p', { class: 'muted' }, `On the jobs that need a person, each model had ${MODELS[0].handed_on_escalate[1]} tries. Llama handed over ${times(MODELS[0])}, Qwen 3B ${times(MODELS[1])} and Qwen 7B ${times(MODELS[2])}.`));
  root.append(board);
  requestAnimationFrame(() => requestAnimationFrame(() => fills.forEach(([f, w]) => { f.style.width = `${w}%`; })));
};

/* Dot-and-range rows on a shared axis with one reference line. */
function rangeChart(rows, { min, max, ref, refText, format, label }) {
  const small = narrow();
  const size = small ? { w: 360, row: 46, left: 14, span: 332, top: 30 } : { w: 660, row: 34, left: 250, span: 380, top: 20 };
  const height = rows.length * size.row + 46;
  const x = (v) => size.left + ((v - min) / (max - min)) * size.span;
  const svg = s('svg', { class: 'chart', viewBox: `0 0 ${size.w} ${height}`, role: 'img', 'aria-label': label });
  svg.append(s('line', { x1: x(ref), x2: x(ref), y1: 4, y2: rows.length * size.row + 8, stroke: 'var(--fail)', 'stroke-width': 2 }),
    s('text', { x: x(ref), y: height - 8, 'text-anchor': 'middle', class: 'strong' }, refText));
  for (let i = 0; i <= 4; i += 1) {
    const v = min + ((max - min) * i) / 4;
    if (Math.abs(x(v) - x(ref)) > 55) svg.append(s('text', { x: x(v), y: height - 8, 'text-anchor': 'middle' }, format(v)));
  }
  rows.forEach((r, i) => {
    const y = size.top + i * size.row;
    const colour = r.clear ? r.colour : 'var(--ink-2)';
    const g = s('g', { tabindex: 0 },
      s('rect', { x: 0, y: y - (small ? 28 : 16), width: size.w, height: size.row - 2, fill: 'transparent' }),
      s('line', { class: 'grid', x1: 0, x2: size.w, y1: y + (small ? 13 : 16), y2: y + (small ? 13 : 16) }),
      s('text', { x: 0, y: small ? y - 13 : y + 4, class: 'strong' }, r.name),
      s('line', { x1: x(r.low), x2: x(r.high), y1: y, y2: y, stroke: colour, 'stroke-width': 4, 'stroke-linecap': 'round' }),
      s('circle', { cx: x(r.value), cy: y, r: 7, fill: r.clear ? colour : 'var(--panel)', stroke: colour, 'stroke-width': 3 }));
    bindTip(g, `${r.name}: ${format(r.value)}, range ${format(r.low)} to ${format(r.high)}. ${r.note}`);
    svg.append(g);
  });
  return svg;
}

/* A box that redraws its chart when the width changes over. */
function redrawing(make) {
  const box = h('div', { class: 'scroll' }, make());
  document.addEventListener('layoutchange', () => swap(box, make()));
  return box;
}

W.forest = (root) => {
  const short = (id) => MODEL[id].name.replace(' 2.5', '').replace(' 3.2', '');
  const rows = D.compare.map((c) => {
    const flip = c.delta < 0;
    const [a, b] = flip ? [c.b, c.a] : [c.a, c.b];
    const value = Math.abs(c.delta);
    const low = flip ? -c.ci_high : c.ci_low;
    const high = flip ? -c.ci_low : c.ci_high;
    const k = c.metric.endsWith('_1') ? 1 : 3;
    return {
      name: `${short(a)} over ${short(b)}, pass^${k}`, value, low, high, clear: c.significant, colour: MODEL[a].color,
      note: c.significant ? 'A real difference.' : 'The two cannot be told apart.',
    };
  });
  root.append(h('div', { class: 'board' },
    h('div', { class: 'legend' }, h('span', null, 'Solid dot: a real difference.'), h('span', null, 'Hollow gray dot: the two cannot be told apart.')),
    redrawing(() => rangeChart(rows, { min: -0.05, max: 0.15, ref: 0, refText: 'no difference', format: (v) => v.toFixed(3), label: 'Differences between models with 95% ranges' }))));
};

W.failures = (root) => {
  const modes = Object.keys(FAILURE);
  const share = (m, mode) => m.failures.find((f) => f.mode === mode)?.share || 0;
  const count = (m, mode) => m.failures.find((f) => f.mode === mode)?.count || 0;
  modes.sort((a, b) => MODELS.reduce((t, m) => t + count(m, b), 0) - MODELS.reduce((t, m) => t + count(m, a), 0));
  const panel = h('div', { class: 'panel-info', 'aria-live': 'polite' });
  const fills = [];
  const rows = modes.map((mode) => {
    const bars = MODELS.map((m) => {
      const fill = h('i', { style: `background:${m.color}` });
      fills.push([fill, 100 * share(m, mode)]);
      const value = share(m, mode);
      return h('div', { class: 'hbar' }, h('span', { class: 'muted' }, m.name), h('span', { class: 'track' }, fill), h('span', null, value && value < 0.01 ? 'under 1%' : pct(value)));
    });
    return h('button', { class: 'fuse', type: 'button', style: 'width:100%;margin-bottom:var(--space-half)', onclick: () => pick(mode) }, h('span', null, FAILURE[mode][0]), bars);
  });
  function pick(mode) {
    rows.forEach((r, i) => r.setAttribute('aria-pressed', String(modes[i] === mode)));
    const example = D.traces.find((t) => t.why === mode);
    swap(panel, portrait('robot', 'sad', 96), h('h3', null, FAILURE[mode][0]), h('p', null, FAILURE[mode][1]),
      h('p', { class: 'muted' }, 'Label in the code: ', h('code', null, mode), '. Calls with it: ',
        MODELS.map((m) => `${m.name} ${count(m, mode)}`).join(', '), '.'),
      example ? h('button', { class: 'btn', type: 'button', onclick: () => { PLAYER.open = mode; location.hash = '#replay'; } }, 'Watch a real example') : null);
  }
  root.append(h('div', { class: 'board' }, modelLegend(),
    h('p', { class: 'muted' }, 'Share of each model’s failed calls that carry the label.'),
    h('div', { class: 'stage', style: 'grid-template-columns:minmax(0,1.5fr) minmax(0,1fr)' }, h('div', null, rows), h('div', { style: 'position:sticky;top:1rem' }, panel))));
  pick(modes[0]);
  requestAnimationFrame(() => requestAnimationFrame(() => fills.forEach(([f, w]) => { f.style.width = `${w}%`; })));
  const layout = () => {
    const stage = root.querySelector('.stage');
    const narrow = window.innerWidth <= 920;
    stage.style.gridTemplateColumns = narrow ? 'minmax(0,1fr)' : 'minmax(0,1.5fr) minmax(0,1fr)';
    stage.lastChild.style.position = narrow ? 'static' : 'sticky';
    stage.lastChild.style.order = narrow ? '-1' : '0';
  };
  window.addEventListener('resize', layout);
  layout();
};

/* The hand-over model: one shared choice of model, steps and clues. */
const GATE = { model: MODELS[0].id, k: 3, clues: 'steps', listeners: [] };
const gateNow = () => D.gate[GATE.model][`${GATE.clues}${GATE.k}`];
function gateControls() {
  const row = h('div', null);
  const build = () => {
    const change = (key) => (v) => { GATE[key] = key === 'k' ? Number(v) : v; GATE.listeners.forEach((f) => f()); };
    swap(row, 
      chips(MODELS.map((m) => [m.id, m.name, m.color]), GATE.model, change('model'), 'Model'),
      chips([[3, 'Sees 3 steps'], [5, 'Sees 5 steps']], GATE.k, change('k'), 'Steps seen'),
      chips([['steps', 'Steps only'], ['task', 'Steps and kind of job']], GATE.clues, change('clues'), 'Clues'));
  };
  GATE.listeners.push(build);
  build();
  return row;
}

W.clues = (root, page) => {
  const trace = ['How many steps so far', 'How many tool calls', 'How many failed', 'Share that failed', 'Repeated calls', 'Different tools used', 'Spread across tools', 'Changes attempted', 'Messages to the caller', 'Caller identified yet', 'Time taken', 'Average tool delay', 'Stated confidence (4 clues)'];
  const extra = ['Kind of job', 'Its difficulty rating', 'How many changes it needs', 'Whether a person is needed'];
  let withTask = false;
  const col = h('div', { class: 'col' });
  const needle = s('line', { x1: 100, y1: 100, x2: 30, y2: 100, stroke: 'var(--ink)', 'stroke-width': 5, 'stroke-linecap': 'round' });
  needle.style.transformOrigin = '100px 100px';
  needle.style.transition = 'transform .8s cubic-bezier(.3,1.5,.5,1)';
  const said = h('p', { class: 'muted', style: 'text-align:center', 'aria-live': 'polite' });
  const dial = s('svg', { class: 'dial', viewBox: '0 0 200 116', role: 'img', 'aria-label': 'Risk dial' },
    s('path', { d: 'M20 100A80 80 0 0 1 180 100', fill: 'none', stroke: 'var(--off)', 'stroke-width': 18 }),
    s('path', { d: 'M146 33A80 80 0 0 1 180 100', fill: 'none', stroke: 'var(--human)', 'stroke-width': 18 }),
    needle, s('circle', { cx: 100, cy: 100, r: 9, fill: 'var(--ink)' }));
  const fill = () => swap(col, ...[...trace, ...(withTask ? extra : [])].map((name, i) => h('span', { class: 'clue', style: `animation-delay:${i * 40}ms` }, name)));
  const sample = () => {
    const data = D.gate[MODELS[0].id][withTask ? 'task3' : 'steps3'];
    const [risk, failed] = data.points[Math.floor(Math.random() * data.points.length)];
    needle.style.transform = `rotate(${(risk / 1000) * 180}deg)`;
    said.textContent = `This is one real Llama call. Risk after 3 steps: ${(risk / 1000).toFixed(2)}. In the end, it ${failed ? 'failed' : 'went right'}.`;
  };
  root.append(h('div', { class: 'board' },
    chips([['steps', 'Steps only'], ['task', 'Steps and kind of job']], 'steps', (v) => { withTask = v === 'task'; fill(); sample(); }, 'Clues'),
    h('div', { class: 'flowclues' },
      h('div', null, h('p', { class: 'lane-title' }, 'Clues from the first steps'), col),
      h('div', { class: 'hwire', 'aria-hidden': 'true' }),
      h('div', { class: 'pnode', style: 'flex:0 0 auto' }, icon('gate'), h('b', null, 'Logistic regression'), h('small', null, 'learns a weight for each clue')),
      h('div', { class: 'hwire', 'aria-hidden': 'true' }),
      h('div', null, dial, said, h('div', { class: 'row', style: 'justify-content:center' }, h('button', { class: 'btn', type: 'button', onclick: sample }, 'Another call'))))));
  fill();
  page.addEventListener('shown', sample);
};

W.guess = (root, page) => {
  let rounds = 0;
  let wins = 0;
  const cardFailed = h('div', { class: 'counter' });
  const cardGood = h('div', { class: 'counter' });
  const result = h('p', { class: 'verdict-line', 'aria-live': 'polite' });
  const meter = h('i', { style: 'background:var(--accent)' });
  const share = h('span', null);
  const split = () => {
    const points = gateNow().points;
    return [points.filter((p) => p[1]).map((p) => p[0]), points.filter((p) => !p[1]).map((p) => p[0])];
  };
  const card = (el, title, risk) => swap(el, title, h('b', null, risk === null ? '?' : (risk / 1000).toFixed(3)));
  const reset = () => {
    rounds = 0;
    wins = 0;
    card(cardFailed, 'Risk given to a failed call', null);
    card(cardGood, 'Risk given to a good call', null);
    result.textContent = 'Play a round.';
    meter.style.width = '0';
    share.textContent = '';
  };
  const round = (bad, good) => {
    const a = bad[Math.floor(Math.random() * bad.length)];
    const b = good[Math.floor(Math.random() * good.length)];
    rounds += 1;
    wins += a > b ? 1 : a === b ? 0.5 : 0;
    return [a, b];
  };
  const tally = () => {
    meter.style.width = pct(wins / rounds);
    share.textContent = `${pct(wins / rounds, 1)}`;
  };
  const play = (times) => {
    const [bad, good] = split();
    let last;
    for (let i = 0; i < times; i += 1) last = round(bad, good);
    card(cardFailed, 'Risk given to a failed call', last[0]);
    card(cardGood, 'Risk given to a good call', last[1]);
    result.textContent = times === 1
      ? (last[0] > last[1] ? 'Win: the failed call was ranked riskier.' : last[0] === last[1] ? 'Tie: half a point.' : 'Loss: the good call was ranked riskier.')
      : `Won ${pct(wins / rounds, 1)} of ${num(rounds)} rounds. The exact score is ${pct(gateNow().auc, 1)}.`;
    tally();
  };
  GATE.listeners.push(reset);
  root.append(h('div', { class: 'board' }, gateControls(),
    h('div', { class: 'counters' }, cardFailed, cardGood),
    h('div', { class: 'row', style: 'margin:var(--space) 0' },
      h('button', { class: 'btn', type: 'button', onclick: () => play(1) }, 'Play one round'),
      h('button', { class: 'btn quiet', type: 'button', onclick: () => play(2000) }, 'Play 2,000 rounds')),
    result,
    h('div', { class: 'hbar' }, h('span', null, 'Rounds won'), h('span', { class: 'track', style: 'position:relative' }, meter, h('span', { style: 'position:absolute;left:50%;top:-4px;bottom:-4px;width:3px;background:var(--fail)' })), share),
    h('p', { class: 'muted' }, 'The red mark is a coin toss, at 50%.')));
  reset();
  page.addEventListener('shown', () => { if (!rounds) play(1); });
};

W.threshold = (root, page) => {
  let share = 0.2;
  const canvas = h('canvas', { class: 'dotfield', role: 'img', 'aria-label': 'Every call as a dot, lined up from least risky to most risky. The counts below give the result.' });
  const counters = h('div', { class: 'counters', 'aria-live': 'polite' });
  const shown = h('b', null);
  const cut = h('p', { class: 'muted' });
  const slider = h('input', { type: 'range', min: 0, max: 100, value: 20, 'aria-label': 'Share of calls handed to a person', oninput: (e) => { share = Number(e.target.value) / 100; draw(); } });
  const ink = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const counter = (label, value, note, cls) => h('div', { class: `counter ${cls || ''}` }, label, h('b', null, value), h('span', { class: 'muted' }, note));

  function draw() {
    if (!onScreen(root)) return;
    const points = gateNow().points;
    /* Line the calls up by risk. Equal risks are shuffled the same way every time. */
    const tie = seeded(11);
    const order = points.map(([risk, fail]) => [risk, fail, tie()]).sort((a, b) => a[0] - b[0] || a[2] - b[2]);
    const handed = Math.round(share * order.length);
    const first = order.length - handed;
    const width = canvas.clientWidth;
    const height = 240;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const g = canvas.getContext('2d');
    g.scale(ratio, ratio);
    g.clearRect(0, 0, width, height);
    const x = (i) => 12 + (i / (order.length - 1)) * (width - 24);
    const edge = handed === 0 ? width - 4 : handed === order.length ? 4 : (x(first - 1) + x(first)) / 2;
    g.fillStyle = ink('--human');
    g.globalAlpha = 0.14;
    g.fillRect(edge, 0, width - edge, 220);
    g.globalAlpha = 1;
    const random = seeded(3);
    let caught = 0;
    let lost = 0;
    const failed = points.filter((p) => p[1]).length;
    const good = points.length - failed;
    order.forEach(([, fail], i) => {
      const over = i >= first;
      const y = fail ? 134 + random() * 78 : 26 + random() * 68;
      if (over) { if (fail) caught += 1; else lost += 1; }
      g.beginPath();
      g.arc(x(i), y, fail ? 3 : 5, 0, Math.PI * 2);
      g.fillStyle = ink(fail ? '--fail' : '--pass');
      g.globalAlpha = fail ? 0.65 : 1;
      g.fill();
      if (over && !fail) { g.globalAlpha = 1; g.lineWidth = 2; g.strokeStyle = ink('--human'); g.stroke(); }
    });
    g.globalAlpha = 1;
    g.strokeStyle = ink('--human');
    g.lineWidth = 3;
    g.beginPath();
    g.moveTo(edge, 0);
    g.lineTo(edge, 220);
    g.stroke();
    g.fillStyle = ink('--ink');
    g.font = `700 14px ${ink('--f-body')}`;
    g.textAlign = 'left';
    g.fillText(`Calls that went right (${good})`, 8, 13);
    g.fillText(`Calls that failed (${failed})`, 8, 124);
    g.fillStyle = ink('--ink-2');
    g.fillText('least risky', 8, 236);
    g.textAlign = 'right';
    g.fillText('most risky', width - 8, 236);
    shown.textContent = pct(share);
    cut.textContent = handed === 1 ? 'That is the riskiest call.' : handed ? `These are the ${handed} riskiest calls. The least risky of them scored ${(order[first][0] / 1000).toFixed(3)}.` : 'No call is handed over.';
    swap(counters,
      counter('Handed to a person', `${handed} of ${points.length}`, 'calls', 'h'),
      counter('Failures caught', `${caught} of ${failed}`, `a random pick: about ${Math.round(share * failed)}`),
      counter('Good calls the agent kept', `${good - lost} of ${good}`, `a random pick: about ${Math.round((1 - share) * good)}`),
      counter('Handoffs that were needed', handed ? pct(caught / handed) : 'none', `a random pick: about ${pct(failed / points.length)}`));
  }
  GATE.listeners.push(draw);
  root.append(h('div', { class: 'board' }, gateControls(),
    h('label', null, 'Share of calls handed to a person: ', shown), slider, canvas, cut, counters,
    h('p', { class: 'muted' }, 'A violet ring marks a good call that would be taken from the agent. Every risk score was made by a model that had never seen that job.')));
  page.addEventListener('shown', () => requestAnimationFrame(draw));
  document.addEventListener('themechange', draw);
  window.addEventListener('resize', draw);
};

W.aucs = (root) => {
  const rows = [];
  for (const m of MODELS) {
    for (const [clues, text] of [['steps', 'steps only'], ['task', 'with job']]) {
      for (const k of [3, 5]) {
        const v = D.gate[m.id][`${clues}${k}`];
        rows.push({
          name: `${m.name}, ${k} steps, ${text}`, value: v.auc, low: v.low, high: v.high, clear: v.low > 0.5, colour: m.color,
          note: v.low > 0.5 ? 'Better than a coin toss.' : 'Cannot be told apart from a coin toss.',
        });
      }
    }
  }
  root.append(h('div', { class: 'board' },
    h('div', { class: 'legend' }, h('span', null, 'Solid dot: better than a coin toss.'), h('span', null, 'Hollow gray dot: cannot be told apart from a coin toss.')),
    redrawing(() => rangeChart(rows, { min: 0.2, max: 1, ref: 0.5, refText: 'coin', format: (v) => v.toFixed(2), label: 'Twelve AUC scores with 95% ranges' }))));
};
