/* Overview, the idea, the pipeline and the pretend company. */

W.hero = (root, page) => {
  /* Jobs where a model was right on some tries and wrong on others. */
  const mixed = [];
  for (const task of D.tasks) {
    for (const m of MODELS) {
      const right = task.outcomes[m.id].reduce((a, b) => a + b, 0);
      if (right >= 2 && right <= 4) mixed.push({ task, model: m, right });
    }
  }
  let at = Math.max(0, mixed.findIndex((x) => x.task.id === 'reading-submit-ACC-5002' && x.model.id === MODELS[2].id));
  let turn = 0;

  const WIDE = {
    view: [990, 392], floor: 288, label: 368,
    caller: [120, 252], robot: [388, 246], cabinet: [574, 262], owl: [800, 250],
    say: { caller: [18, 92, 232, 120], robot: [286, 66, 204, 388], owl: [704, 132, 170, 800] },
    ask: 'M176 236Q260 168 330 224', tool: 'M448 236Q498 190 540 232', done: 'M440 214Q610 120 752 222',
    string: 'M560 14Q765 70 974 14', lamp: (i) => { const x = 604 + i * 82; const u = (x - 560) / 414; return [x, 14 + 112 * u * (1 - u)]; },
    up: (x, y) => `M800 188Q${(800 + x) / 2} 150 ${x} ${y + 30}`,
  };
  const TALL = {
    view: [360, 668], floor: 560, label: 660,
    caller: [70, 238], robot: [266, 396], cabinet: [80, 566], owl: [276, 578],
    say: { caller: [126, 134, 226, 100], robot: [14, 312, 172, 204], owl: [96, 470, 132, 256] },
    ask: 'M124 238Q230 210 262 290', tool: 'M212 420Q110 440 92 506', done: 'M322 418Q352 480 306 524',
    string: 'M8 12Q180 64 352 12', lamp: (i) => { const x = 40 + i * 70; const u = (x - 8) / 344; return [x, 12 + 104 * u * (1 - u)]; },
    up: (x, y) => `M320 520C368 430 368 170 ${x} ${y + 30}`,
  };

  const holder = h('div', { class: 'hero-scroll' });
  let cast; let says; let paths; let bulbs; let packet; let drawers;

  const link = (node, hash, name) => {
    node.classList.add('tap');
    node.setAttribute('role', 'link');
    node.setAttribute('tabindex', 0);
    node.setAttribute('aria-label', name);
    node.addEventListener('click', () => { location.hash = hash; });
    node.addEventListener('keydown', (e) => { if (e.key === 'Enter') location.hash = hash; });
    bindTip(node, name);
    return node;
  };
  const put = ([x, y], child, bob) => s('g', { transform: `translate(${x} ${y})` }, bob ? s('g', { class: 'bob' }, child) : child);
  const ring = (x, y) => [s('ellipse', { class: 'ring', cx: x, cy: y, rx: 58, ry: 13 }), s('ellipse', { cx: x, cy: y, rx: 40, ry: 8, fill: 'var(--accent)', opacity: 0.16 })];

  const cabinet = () => {
    drawers = [0, 1, 2].map((i) => s('rect', { class: 'drawer', x: -32, y: -38 + i * 31, width: 64, height: 26, rx: 6 }));
    return s('g', { class: 'cabinet' },
      s('rect', { x: -40, y: -48, width: 80, height: 108, rx: 12, fill: 'var(--c-gear)', stroke: 'var(--c-line)', 'stroke-width': 3 }),
      drawers, [0, 1, 2].map((i) => s('rect', { x: -10, y: -28 + i * 31, width: 20, height: 5, rx: 2.5, fill: 'var(--c-glow)' })));
  };

  const build = () => {
    const L = narrow() ? TALL : WIDE;
    const [W_, H_] = L.view;
    const random = seeded(5);
    const floor = [];
    for (let i = -8; i <= 8; i += 1) floor.push(s('line', { x1: W_ / 2 + i * 34, y1: L.floor, x2: W_ / 2 + i * 150, y2: H_ }));
    for (const step of [0, 12, 30, 56, 92]) floor.push(s('line', { x1: 0, y1: L.floor + step, x2: W_, y2: L.floor + step }));

    cast = { caller: caller(), robot: robot('idle'), owl: owl('idle') };
    says = Object.fromEntries(Object.entries(L.say).map(([k, v]) => [k, bubble(...v)]));
    paths = Object.fromEntries(['ask', 'tool', 'done'].map((k) => [k, s('path', { class: 'beam', d: L[k] })]));
    bulbs = [0, 1, 2, 3, 4].map((i) => {
      const [x, y] = L.lamp(i);
      return s('g', { class: 'bulb' },
        s('line', { x1: x, y1: y, x2: x, y2: y + 12, stroke: 'var(--ink-2)', 'stroke-width': 2.5 }),
        s('rect', { x: x - 7, y: y + 10, width: 14, height: 9, rx: 2, fill: 'var(--c-gear)' }),
        s('path', { class: 'glass', d: `M${x - 8} ${y + 19}C${x - 26} ${y + 32} ${x - 17} ${y + 58} ${x} ${y + 58}C${x + 17} ${y + 58} ${x + 26} ${y + 32} ${x + 8} ${y + 19}Z` }),
        s('path', { class: 'tick', d: '', transform: `translate(${x} ${y + 40})` }),
        s('text', { x, y: y + 76, 'text-anchor': 'middle', class: 'sub' }, `try ${i + 1}`));
    });
    packet = s('g', { class: 'packet' },
      s('circle', { r: 15, fill: 'var(--accent)', opacity: 0.25 }),
      s('rect', { x: -7, y: -7, width: 14, height: 14, rx: 3, fill: 'var(--accent)', transform: 'rotate(45)' }));
    packet.style.display = 'none';

    const names = [[L.caller, 'Caller'], [L.robot, 'AI agent'], [L.cabinet, 'Company records'], [L.owl, 'Marker']];
    const svg = s('svg', { class: 'hero-svg', viewBox: `0 0 ${W_} ${H_}`, role: 'group', 'aria-label': 'A caller talks to a robot agent, which looks things up. An owl marks the call and one lamp lights for each try.' },
      s('defs', null, s('linearGradient', { id: 'sky', x1: 0, y1: 0, x2: 0, y2: 1 },
        s('stop', { offset: 0, style: 'stop-color:var(--sky-1)' }), s('stop', { offset: 1, style: 'stop-color:var(--sky-2)' }))),
      s('rect', { width: W_, height: H_, rx: 22, fill: 'url(#sky)' }),
      s('g', null, Array.from({ length: 46 }, () => s('circle', { class: 'star', cx: random() * W_, cy: random() * L.floor * 0.9, r: 0.6 + random() * 1.6, style: `animation-delay:${random() * 4}s` }))),
      s('g', { class: 'floor' }, floor),
      s('path', { d: L.string, fill: 'none', stroke: 'var(--ink-2)', 'stroke-width': 2.5 }),
      link(s('g', null, bulbs), '#passk', 'Five lamps, one per try. Open the reliability score.'),
      names.map(([[x], ], i) => ring(x, narrow() ? [316, 478, 634, 645][i] : 330)),
      Object.values(paths),
      link(put(L.cabinet, cabinet()), '#company', 'Company records. Open the pretend company.'),
      link(put(L.caller, cast.caller, true), '#tasks', 'The caller. Open the 93 jobs.'),
      link(put(L.robot, cast.robot, true), '#replay', 'The AI agent. Watch a real call.'),
      link(put(L.owl, cast.owl, true), '#grading', 'The marker. See how a call is marked.'),
      narrow() ? null : names.map(([[x], name]) => s('text', { x, y: L.label, 'text-anchor': 'middle' }, name)),
      Object.values(says), packet);
    swap(holder, svg);
    return L;
  };
  let layout = build();

  const title = h('p', { class: 'muted' });
  const status = h('p', { class: 'says', 'aria-live': 'polite' });
  const again = h('button', { class: 'btn', type: 'button' }, 'Run it again');
  const other = h('button', { class: 'btn quiet', type: 'button' }, 'Try another job');
  root.append(h('div', { class: 'board hero-board' }, title, holder, status, h('div', { class: 'row' }, again, other),
    h('p', { class: 'muted' }, 'The job and the five results are real. What the characters say is a cartoon. Press any of them to dig in.')));

  const travel = (d, ms, backwards, token) => new Promise((done) => {
    if (STILL) return done();
    const path = s('path', { d });
    const length = path.getTotalLength();
    const began = performance.now();
    packet.style.display = '';
    const step = (now) => {
      if (token !== turn) return done();
      const t = Math.min(1, (now - began) / ms);
      const e = t < 0.5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2;
      const p = path.getPointAtLength(length * (backwards ? 1 - e : e));
      packet.setAttribute('transform', `translate(${p.x} ${p.y}) rotate(${t * 360})`);
      if (t < 1) requestAnimationFrame(step);
      else { packet.style.display = 'none'; done(); }
    };
    requestAnimationFrame(step);
  });
  const light = (i, ok) => {
    bulbs[i].setAttribute('class', `bulb ${ok ? 'ok' : 'bad'}`);
    bulbs[i].querySelector('.tick').setAttribute('d', ok ? 'M-7 0l5 5 9-10' : 'M-6 -6l12 12M6 -6l-12 12');
  };

  const play = async () => {
    turn += 1;
    const token = turn;
    const live = () => token === turn;
    const { task, model, right } = mixed[at];
    const outcomes = task.outcomes[model.id];
    title.textContent = `A real result: ${model.name} on the job “${task.title}”, tried five times.`;
    for (const b of bulbs) { b.setAttribute('class', 'bulb'); b.querySelector('.tick').setAttribute('d', ''); }
    const goal = task.goal.length > 70 ? `${task.goal.slice(0, 68)}…` : task.goal;
    says.caller.say(goal);
    says.owl.say('');
    for (let i = 0; i < 5 && live(); i += 1) {
      /* The first try plays slowly enough to follow; the rest hurry. */
      const pace = i === 0 ? 1 : 0.5;
      status.textContent = `Try ${i + 1} of 5.`;
      setRobot(cast.robot, 'idle');
      setOwl(cast.owl, 'idle');
      says.robot.say('');
      says.owl.say('');
      await travel(layout.ask, 420 * pace, false, token);
      if (!live()) return;
      setRobot(cast.robot, 'think');
      says.robot.say('Let me check.');
      await travel(layout.tool, 320 * pace, false, token);
      if (!live()) return;
      drawers[i % 3].classList.add('open');
      await sleep(180 * pace);
      await travel(layout.tool, 280 * pace, true, token);
      for (const d of drawers) d.classList.remove('open');
      if (!live()) return;
      setRobot(cast.robot, 'talk');
      says.robot.say('I think that is done.');
      await travel(layout.done, 420 * pace, false, token);
      if (!live()) return;
      says.owl.say('Checking…');
      await sleep(240 * pace);
      await travel(layout.up(...layout.lamp(i)), 320 * pace, false, token);
      if (!live()) return;
      light(i, outcomes[i]);
      setOwl(cast.owl, outcomes[i] ? 'happy' : 'sad');
      setRobot(cast.robot, outcomes[i] ? 'happy' : 'sad');
      says.owl.say(outcomes[i] ? 'Right!' : 'Wrong.');
      status.textContent = `Try ${i + 1} of 5: ${outcomes[i] ? 'done right' : 'done wrong'}.`;
      await sleep(520 * pace);
    }
    if (!live()) return;
    if (STILL) outcomes.forEach((ok, i) => light(i, ok));
    setRobot(cast.robot, right >= 4 ? 'happy' : 'sad');
    says.robot.say('');
    says.owl.say(`Right ${right} of 5.`);
    status.textContent = `Right ${right} times out of 5. A single test could easily have shown you only the good side.`;
  };
  again.addEventListener('click', play);
  other.addEventListener('click', () => { at = (at + 7) % mixed.length; play(); });
  page.addEventListener('shown', play);
  document.addEventListener('layoutchange', () => { layout = build(); if (onScreen(root)) play(); });
};

W.stats = (root) => {
  const perfect = D.tasks.filter((t) => MODELS.some((m) => t.outcomes[m.id].every(Boolean))).length;
  const tiles = [
    [D.runs, 'real calls made and marked'],
    [D.tasks.length, 'different jobs, five tries each'],
    [MODELS.length, 'free models on one laptop'],
    [perfect, 'jobs any model got right five times out of five'],
  ];
  root.append(h('div', { class: 'stats' }, tiles.map(([value, text], i) => {
    const big = h('b', null, num(value));
    if (!STILL && value > 3) {
      const began = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - began) / 900);
        big.textContent = num(Math.round(value * (1 - (1 - t) ** 3)));
        if (t < 1) requestAnimationFrame(step);
      };
      big.textContent = '0';
      requestAnimationFrame(step);
    }
    return h('div', { class: `stat ${i === 3 && value === 0 ? 'zero' : ''}` }, big, h('span', null, text));
  })));
};

W.series = (root) => {
  let p = 0.9;
  let k = 5;
  let goes = 0;
  let lit = 0;
  let token = 0;
  const pOut = h('b', null);
  const kOut = h('b', null);
  const chance = h('div', { class: 'big' });
  const sentence = h('p', { class: 'muted' });
  const tally = h('p', { class: 'muted', 'aria-live': 'polite' });
  const bars = h('div', null);
  const holder = h('div', { class: 'scroll' });
  let switches = [];
  let wires = [];
  let bulb = null;

  const draw = () => {
    const small = narrow();
    const size = small ? { w: 360, battery: 30, start: 34, end: 310, lamp: 338, r: 19 } : { w: 720, battery: 46, start: 52, end: 612, lamp: 682, r: 28 };
    const step = (size.end - size.start) / k;
    const svg = s('svg', { class: 'circuit', viewBox: `0 0 ${size.w} 130`, role: 'img', 'aria-label': `${k} switches in a row, then a lamp` });
    switches = [];
    wires = [];
    svg.append(s('rect', { x: 2, y: 75 - size.battery / 2, width: size.battery, height: size.battery, rx: 8, fill: 'var(--panel-2)', stroke: 'var(--ink)', 'stroke-width': 2 }),
      s('text', { x: 2 + size.battery / 2, y: 81, 'text-anchor': 'middle', fill: 'var(--ink)', 'font-size': small ? 14 : 20, 'font-weight': 700 }, '+ −'));
    let x = size.start;
    for (let i = 0; i < k; i += 1) {
      const from = x + step * 0.3;
      const to = x + step;
      const end = to - step * 0.14;
      const wire = s('line', { x1: x, y1: 75, x2: from, y2: 75, stroke: 'var(--wire)', 'stroke-width': 6, 'stroke-linecap': 'round' });
      const after = s('line', { x1: end, y1: 75, x2: to, y2: 75, stroke: 'var(--wire)', 'stroke-width': 6, 'stroke-linecap': 'round' });
      const arm = s('line', { x1: from, y1: 75, x2: end, y2: 48, stroke: 'var(--ink)', 'stroke-width': small ? 4 : 5, 'stroke-linecap': 'round' });
      svg.append(wire, after, arm, s('circle', { cx: from, cy: 75, r: small ? 3.5 : 5, fill: 'var(--ink)' }), s('circle', { cx: end, cy: 75, r: small ? 3.5 : 5, fill: 'var(--ink)' }),
        s('text', { x: (from + end) / 2, y: 112, 'text-anchor': 'middle', fill: 'var(--ink-2)', 'font-size': small ? 14 : 13 }, small ? String(i + 1) : `try ${i + 1}`));
      switches.push({ arm, x: end });
      wires.push([wire, after]);
      x = to;
    }
    const last = s('line', { x1: x, y1: 75, x2: size.lamp - size.r, y2: 75, stroke: 'var(--wire)', 'stroke-width': 6, 'stroke-linecap': 'round' });
    bulb = s('circle', { cx: size.lamp, cy: 75, r: size.r, fill: 'var(--off)', stroke: 'var(--wire)', 'stroke-width': 4 });
    svg.append(last, bulb);
    wires.push([last]);
    swap(holder, svg);
  };

  const flip = (i, closed) => {
    const sw = switches[i];
    sw.arm.setAttribute('x2', closed ? sw.x : sw.x - 6);
    sw.arm.setAttribute('y2', closed ? 75 : 48);
    sw.arm.setAttribute('stroke', closed ? 'var(--pass)' : 'var(--fail)');
  };
  const power = (on, segment) => { for (const line of wires[segment]) line.setAttribute('stroke', on ? 'var(--flow)' : 'var(--wire)'); };
  const reset = () => {
    switches.forEach((sw, i) => { flip(i, false); sw.arm.setAttribute('stroke', 'var(--ink)'); });
    wires.forEach((_, i) => power(false, i));
    bulb.setAttribute('fill', 'var(--off)');
    bulb.style.filter = '';
  };

  const send = async () => {
    token += 1;
    const mine = token;
    reset();
    let flowing = true;
    for (let i = 0; i < k; i += 1) {
      if (mine !== token) return;
      const ok = Math.random() < p;
      if (flowing) power(true, i);
      flip(i, ok);
      flowing = flowing && ok;
      await sleep(230);
    }
    if (mine !== token) return;
    goes += 1;
    if (flowing) {
      lit += 1;
      power(true, k);
      bulb.setAttribute('fill', 'var(--pass)');
      bulb.style.filter = 'drop-shadow(0 0 14px var(--pass))';
    } else {
      bulb.setAttribute('fill', 'var(--fail)');
    }
    report();
  };
  const report = () => {
    tally.textContent = goes ? `The lamp lit on ${num(lit)} of ${num(goes)} goes (${pct(lit / goes)}).` : 'No goes yet.';
  };
  const update = () => {
    token += 1;
    goes = 0;
    lit = 0;
    pOut.textContent = pct(p);
    kOut.textContent = String(k);
    draw();
    chance.textContent = pct(p ** k);
    sentence.textContent = `If one try works ${pct(p)} of the time, ${k} ${k === 1 ? 'try' : 'tries in a row all work'} only ${pct(p ** k)} of the time.`;
    swap(bars, ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => {
      const fill = h('i', { style: `width:${100 * p ** n}%;background:${n === k ? 'var(--accent)' : 'var(--wire)'}` });
      return h('div', { class: 'hbar' }, h('span', null, `${n} in a row`), h('span', { class: 'track' }, fill), h('span', null, pct(p ** n)));
    }));
    report();
  };

  const slider = (min, max, value, onInput, label) => h('input', { type: 'range', min, max, value, 'aria-label': label, oninput: (e) => onInput(Number(e.target.value)) });
  root.append(h('div', { class: 'board' },
    h('div', { class: 'sliders' },
      h('label', null, 'One try works ', pOut, slider(50, 99, 90, (v) => { p = v / 100; update(); }, 'Chance one try works')),
      h('label', null, 'Tries in a row: ', kOut, slider(1, 8, 5, (v) => { k = v; update(); }, 'Number of tries in a row'))),
    holder,
    h('div', { class: 'row' },
      h('button', { class: 'btn', type: 'button', onclick: send }, 'Send current once'),
      h('button', { class: 'btn quiet', type: 'button', onclick: () => {
        for (let n = 0; n < 500; n += 1) {
          goes += 1;
          lit += Array.from({ length: k }, () => Math.random() < p).every(Boolean) ? 1 : 0;
        }
        report();
      } }, 'Add 500 quick goes')),
    tally,
    h('h3', null, 'Chance the lamp lights'), chance, sentence, bars,
    h('p', { class: 'muted' }, 'A simple picture: it assumes every try is separate and equally likely to work. The lab measures the real thing job by job.')));
  update();
  document.addEventListener('layoutchange', update);
};

const ICON = {
  db: 'M5 6c0-4 14-4 14 0s-14 4-14 0v12c0 4 14 4 14 0V6M5 12c0 4 14 4 14 0',
  tools: 'M14 6a4 4 0 0 0 5 5l-8 8a2 2 0 0 1-3-3l8-8M14 6l3-3a4 4 0 0 0-3 3',
  rules: 'M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7',
  caller: 'M7 4h3l1.5 4.5-2 1.5a11 11 0 0 0 4.500 4.500l1.5-2L20 14v3a2 2 0 0 1-2 2A14 14 0 0 1 5 6a2 2 0 0 1 2-2z',
  agent: 'M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM12 8V4M9 13h.01M15 13h.01M9.500 16h5',
  runner: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2',
  store: 'M4 7h16v12H4zM4 7l2-3h12l2 3M9 11h6',
  grader: 'M5 12.500l4.500 4.500L19 7.500',
  labels: 'M4 4h8l8 8-8 8-8-8zM8 8h.01',
  passk: 'M4 19V5M4 19h16M7 9c4 1 5 6 12 7',
  gate: 'M4 20V4h3M20 20V4h-3M7 12h10m0 0l-3-3m3 3l-3 3',
  export: 'M12 4v11m0 0l-4-4m4 4l4-4M5 19h14',
  people: 'M9 5a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM3 20c0-7 12-7 12 0M16 6a3 3 0 0 1 0 5M17 15c3 .500 4 2.500 4 5',
  meter: 'M4 15a8 8 0 0 1 16 0zM12 15l4-4M3 19h18',
  bill: 'M6 3h12v18l-2-1.500-2 1.500-2-1.500-2 1.500-2-1.500-2 1.500zM9 8h6M9 12h6',
  plug: 'M9 3v5M15 3v5M7 8h10v3a5 5 0 0 1-10 0zM12 16v5',
  calendar: 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4',
  account: 'M4 6h16v12H4zM4 10h16M7 15h4',
};
const icon = (name) => s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, s('path', { d: ICON[name] }));

W.pipeline = (root) => {
  const parts = {
    db: ['Company records', 'invented data', 'A small database of 40 customers with their accounts, bills and meter readings. It is rebuilt from a fixed seed before every call, so each try starts from the same world.', ['domain/seed.py', 'domain/db.py']],
    tools: ['12 tools and a hand-off', 'the only way in', 'Five tools look, seven change things, and one passes the call to a person. Some calls fail on purpose, as real systems do.', ['domain/tools.py']],
    rules: ['8 rules', 'what must not happen', 'The agent reads the rules as text. The tools do not enforce them. A checker for each rule reads the finished call.', ['domain/policy.md', 'domain/policy_rules.py']],
    caller: ['Scripted caller', 'answers questions', 'A simple program plays the customer. It gives a fact only when asked, says yes when an amount is read back, and hangs up after 12 replies.', ['harness/user_sim.py']],
    agent: ['The agent', 'the thing measured', 'An open-weight model running on the laptop through Ollama, or a scripted stand-in. At each turn it either speaks, calls one tool, or ends the call.', ['agents/llm.py', 'agents/stub.py']],
    runner: ['The runner', 'keeps order', 'Gives the agent its turns, stops at the turn limit or spending limit, retries a flaky model, and resumes after a crash without counting anything twice.', ['harness/runner.py']],
    store: ['Run store', 'every step saved', 'A SQLite file. Each finished call is saved in one go, so killing the program loses at most the call in progress.', ['harness/store.py']],
    grader: ['The marker', 'right or wrong', 'Compares the records before and after, checks what the caller was told, and checks the rules.', ['harness/grade.py']],
    labels: ['Failure labels', 'what went wrong', 'Reads a failed call and attaches one or more of 11 labels. It also reports how many it could not label.', ['taxonomy/classify.py']],
    passk: ['Reliability score', 'pass^k with a range', 'How often k tries of a job all succeed, with a 95% range from redrawing the jobs.', ['metrics/passk.py', 'metrics/bootstrap.py']],
    gate: ['Hand-over model', 'early warning', 'Scores the risk of failure from the first few steps. It is always tested on jobs it has never seen.', ['gate/features.py', 'gate/model.py']],
    export: ['Data file', 'for a web page', 'Everything above written as one versioned JSON file.', ['export/trace.py']],
  };
  const lanes = [
    ['The pretend company', ['db', 'tools', 'rules'], ''],
    ['One phone call', ['caller', 'agent', 'runner'], 'two'],
    ['Keep it and mark it', ['store', 'grader', 'labels'], ''],
    ['Measure', ['passk', 'gate', 'export'], ''],
  ];
  const buttons = {};
  const info = h('div', { class: 'panel-info', 'aria-live': 'polite' });
  const pick = (id) => {
    for (const [key, b] of Object.entries(buttons)) b.setAttribute('aria-pressed', String(key === id));
    const [name, , text, files] = parts[id];
    swap(info, h('h3', null, name), h('p', null, text), h('div', { class: 'files' }, files.map((f) => h('code', null, `src/arlab/${f}`))));
  };
  const board = h('div', { class: 'board' });
  lanes.forEach(([title, ids, kind], i) => {
    if (i) board.append(h('div', { class: 'vwire', 'aria-hidden': 'true' }));
    const row = h('div', { class: 'nodes' });
    ids.forEach((id, j) => {
      if (j) row.append(h('div', { class: `hwire ${kind}`, 'aria-hidden': 'true' }));
      buttons[id] = h('button', { class: 'pnode', type: 'button', onclick: () => pick(id) }, icon(id), h('b', null, parts[id][0]), h('small', null, parts[id][1]));
      row.append(buttons[id]);
    });
    board.append(h('div', { class: 'lane' }, h('p', { class: 'lane-title' }, title), row));
  });
  board.append(info);
  root.append(board);
  pick('agent');
};

W.database = (root) => {
  const cells = [['customers', 'customers', 'people'], ['accounts', 'accounts', 'account'], ['bills', 'bills', 'bill'], ['meter_readings', 'meter readings', 'meter'], ['tariffs', 'tariffs', 'plug'], ['appointment_slots', 'visit slots', 'calendar']];
  root.append(h('div', { class: 'dbrow' }, cells.map(([key, label, shape]) => h('div', { class: 'dbcell' }, icon(shape), h('b', null, num(D.database[key])), h('span', null, label)))));
};

const modelLegend = () => h('div', { class: 'legend' }, MODELS.map((m) => h('span', null, h('i', { style: `background:${m.color}` }), m.name)));

W.tools = (root) => {
  const most = Math.max(...MODELS.flatMap((m) => Object.values(m.tools).map((u) => u[0])));
  const kinds = { read: 'only looks', write: 'changes something', control: 'hands to a person' };
  root.append(modelLegend(), h('div', { class: 'toolgrid' }, D.tools.map((t) => h('div', { class: `tool ${t.kind}` },
    h('code', null, t.name),
    h('p', null, `${t.what} It ${kinds[t.kind]}.`),
    MODELS.map((m) => {
      const [calls, errors] = m.tools[t.name] || [0, 0];
      const width = (100 * calls) / most;
      const row = h('div', { class: 'usebar', tabindex: 0 },
        h('span', null, m.name.replace(' 2.5', '').replace(' 3.2', '')),
        h('span', { class: 'track' },
          h('i', { style: `width:${width * (calls ? (calls - errors) / calls : 0)}%;background:${m.color}` }),
          h('i', { class: 'err', style: `width:${width * (calls ? errors / calls : 0)}%;background-color:${m.color}` })),
        h('span', { class: 'num' }, num(calls)));
      return bindTip(row, `${m.name}: used ${num(calls)} times, ${num(errors)} of them returned an error.`);
    })))));
};

W.rules = (root) => {
  const out = h('div', { class: 'panel-info', 'aria-live': 'polite' });
  const buttons = D.rules.map((r) => h('button', { class: 'fuse', type: 'button', onclick: () => pick(r.id) }, h('b', null, r.id), h('span', null, r.title)));
  const most = Math.max(...D.rules.flatMap((r) => MODELS.map((m) => m.rules[r.id] || 0)));
  function pick(id) {
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(D.rules[i].id === id)));
    const rule = D.rules.find((r) => r.id === id);
    const fills = [];
    swap(out, h('h3', null, `${rule.id}. ${rule.title}`), h('p', null, rule.summary),
      h('p', { class: 'muted' }, 'Calls that broke it, out of 465 for each model:'),
      ...MODELS.map((m) => {
        const n = m.rules[id] || 0;
        const fill = h('i', { style: `background:${m.color}` });
        fills.push([fill, (100 * n) / most]);
        return h('div', { class: 'hbar' }, h('span', null, m.name), h('span', { class: 'track' }, fill), h('span', null, num(n)));
      }));
    requestAnimationFrame(() => requestAnimationFrame(() => fills.forEach(([f, w]) => { f.style.width = `${w}%`; })));
  }
  root.append(h('div', { class: 'board' }, h('div', { class: 'fuses' }, buttons), out));
  pick('P2');
};
