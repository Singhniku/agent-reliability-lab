/* Running it, the code map, the data file, tests, limits and the glossary. */

/* Commands, and what they printed on the project's own machine on 30 Dec 2026. */
const STEPS = [
  ['Get it', 'Download and install',
    ['git clone https://github.com/Singhniku/agent-reliability-lab.git', 'cd agent-reliability-lab', 'pip install -e ".[dev]"'], ''],
  ['Check it', 'Style check and tests',
    ['make check'],
    'All checks passed!\n42 files already formatted\n........................................................ [100%]\n220 passed in 6.42s'],
  ['Small run', 'The whole process in under a minute',
    ['make eval'],
    'suite acme_utilities_v1: 93 tasks\n\nsweep    stub-careful-acme_utilities_v1-t3-2d3b2763\nexecuted 72  skipped 0  failed 0\npass^1   71/72 = 0.986\n\nsweep    stub-hasty-acme_utilities_v1-t3-727192e3\nexecuted 72  skipped 0  failed 0\npass^1   47/72 = 0.653\n\n  stub-careful beats stub-hasty on pass_hat_1 by 0.333 [+0.208, +0.458].\n\nwrote exports/smoke.json  (657 KiB, 144 runs)\n\nsmoke test passed'],
  ['Run it all', 'Three scripted agents, then the scores',
    ['make run', 'make metrics'],
    'stub-careful  (465 runs)\n   k   pass^k              95% CI\n   1    0.903  [ 0.875,  0.929]\n   2    0.817  [ 0.767,  0.867]\n   3    0.742  [ 0.671,  0.810]\n   4    0.677  [ 0.587,  0.761]\n   5    0.624  [ 0.527,  0.720]'],
  ['Test the warning', 'The handoff model and the data file',
    ['python -m arlab gate --k 5 --no-task-features', 'make export'],
    'stub-hasty  k=5  task features off\n  runs 465 over 93 tasks, failure base rate 0.370\n  AUC 0.835 (chance 0.5)\n  -> At k=5, handing off on p_fail >= 0.45 caught 62% of failing runs\n     for 0.25 interventions per task attempt, keeping 98% of the successes.'],
];
const TERMINAL = { show: null };

W.steps = (root) => {
  const buttons = STEPS.map(([name, about], i) => h('button', {
    type: 'button', 'aria-pressed': String(i === 0),
    onclick: () => { buttons.forEach((b, j) => b.setAttribute('aria-pressed', String(i === j))); TERMINAL.show(i); },
  }, h('b', null, name), h('span', null, about)));
  root.append(h('ol', { class: 'stepper' }, buttons.map((b) => h('li', null, b))));
};

W.terminal = (root, page) => {
  const out = h('pre', { 'aria-live': 'off' });
  let token = 0;
  let current = 0;
  const show = async (i) => {
    current = i;
    token += 1;
    const mine = token;
    const [, , commands, output] = STEPS[i];
    swap(out);
    const cursor = h('span', { class: 'cursor' });
    for (const command of commands) {
      const line = document.createTextNode('');
      out.append('$ ', line, cursor);
      for (let c = 0; c < command.length; c += 2) {
        if (mine !== token) return;
        line.textContent = command.slice(0, c + 2);
        await sleep(18);
      }
      line.textContent = command;
      out.append('\n');
    }
    for (const text of output ? output.split('\n') : []) {
      if (mine !== token) return;
      out.append(`${text.replace(/ {2,}/g, '\t')}\n`);
      out.scrollTop = out.scrollHeight;
      await sleep(70);
    }
    out.append(cursor);
  };
  const copy = h('button', { type: 'button' }, 'Copy commands');
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(STEPS[current][2].join('\n'));
      copy.textContent = 'Copied';
    } catch {
      copy.textContent = 'Select and copy';
    }
    setTimeout(() => { copy.textContent = 'Copy commands'; }, 1600);
  });
  root.append(h('div', { class: 'term' }, h('div', { class: 'bar' }, h('i'), h('i'), h('i'), copy), out),
    h('p', { class: 'muted' }, 'The output here is shortened from real runs.'));
  TERMINAL.show = show;
  page.addEventListener('shown', () => show(current));
};

const CODE = [
  ['README.md', 'The front page: the question, the results and how to run it.'],
  ['SCHEMA.md', 'Describes the data file, field by field.'],
  ['TUTORIAL.md', 'A step-by-step walkthrough in text.'],
  ['CHANGELOG.md', 'A dated list of changes.'],
  ['Makefile', 'Short commands such as make check.'],
  ['src/arlab/', 'The lab itself.'],
  ['src/arlab/domain/', 'The pretend company.'],
  ['src/arlab/domain/db.py', 'A tiny database held in memory that can be copied and compared.'],
  ['src/arlab/domain/seed.py', 'Builds customers, bills and readings from a fixed seed.'],
  ['src/arlab/domain/tools.py', 'The 13 tools the agent can use.'],
  ['src/arlab/domain/policy.md', 'The 8 rules, as the agent reads them.'],
  ['src/arlab/domain/policy_rules.py', 'One checker for each rule.'],
  ['src/arlab/tasks/', 'The 93 jobs.'],
  ['src/arlab/tasks/suite.py', 'Writes the jobs from the seeded data.'],
  ['src/arlab/tasks/schema.py', 'What a job is made of.'],
  ['src/arlab/agents/', 'The agents that take calls.'],
  ['src/arlab/agents/llm.py', 'Talks to a local model through Ollama.'],
  ['src/arlab/agents/stub.py', 'Scripted agents that make mistakes at set rates.'],
  ['src/arlab/agents/base.py', 'What every agent must be able to do.'],
  ['src/arlab/harness/', 'Runs the calls and marks them.'],
  ['src/arlab/harness/runner.py', 'Turns, limits, retries and resuming.'],
  ['src/arlab/harness/store.py', 'Saves every step in SQLite.'],
  ['src/arlab/harness/grade.py', 'Marks each call right or wrong.'],
  ['src/arlab/harness/user_sim.py', 'The scripted caller.'],
  ['src/arlab/metrics/', 'The scores and statistics.'],
  ['src/arlab/metrics/passk.py', 'pass^k and its range.'],
  ['src/arlab/metrics/bootstrap.py', 'Compares two agents on the same jobs.'],
  ['src/arlab/metrics/report.py', 'Puts the numbers together.'],
  ['src/arlab/taxonomy/', 'Why calls failed.'],
  ['src/arlab/taxonomy/classify.py', 'Attaches the 11 failure labels.'],
  ['src/arlab/gate/', 'The early warning.'],
  ['src/arlab/gate/features.py', 'Turns the first steps into clues.'],
  ['src/arlab/gate/model.py', 'Fits the risk score and tests it on unseen jobs.'],
  ['src/arlab/export/', 'The data file.'],
  ['src/arlab/export/trace.py', 'Writes real runs as JSON.'],
  ['src/arlab/export/sample.py', 'Writes a made-up example with every field filled.'],
  ['src/arlab/cli.py', 'The lab command.'],
  ['src/arlab/cost.py', 'Estimates what a paid model would cost.'],
  ['src/arlab/records.py', 'The shapes of a run, a step and a mark.'],
  ['scripts/', 'Scripts you run yourself.'],
  ['scripts/local_sweep.sh', 'Runs every local model over all the jobs.'],
  ['scripts/gate_interval.py', 'Puts a range on the warning score.'],
  ['scripts/build_docs_data.py', 'Collects the numbers for these pages.'],
  ['scripts/build_docs.py', 'Builds these pages and the README pictures.'],
  ['tests/', 'The automatic tests.'],
  ['tests/test_domain.py', 'The company, its database and tools.'],
  ['tests/test_harness.py', 'Running and resuming, and a check that every job can be solved.'],
  ['tests/test_policy_and_grading.py', 'Each rule and the marking.'],
  ['tests/test_metrics.py', 'The scores and their ranges.'],
  ['tests/test_gate_and_export.py', 'The warning score and the data file.'],
  ['tests/test_llm_agent.py', 'Talking to a model, with a fake server.'],
  ['docs/', 'These pages.'],
  ['docs/src/', 'The page, its style, its scripts and its data. build_docs.py joins them.'],
];

W.codemap = (root) => {
  const size = (path) => (path.endsWith('/')
    ? Object.entries(D.lines).filter(([p]) => p.startsWith(path)).reduce((t, [, n]) => t + n, 0)
    : D.lines[path] || 0);
  const most = Math.max(...CODE.filter(([p]) => !p.endsWith('/')).map(([p]) => size(p)));
  const detail = h('div', { class: 'board detail', 'aria-live': 'polite' });
  const buttons = [];
  const pick = (path, about, button) => {
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
    swap(detail, h('h3', null, path), h('p', null, about), h('p', { class: 'muted' }, `${num(size(path))} lines${path.endsWith('/') ? ' in all' : ''}.`),
      h('a', { href: `https://github.com/Singhniku/agent-reliability-lab/${path.endsWith('/') ? 'tree' : 'blob'}/main/${path}` }, 'Open on GitHub'));
  };
  const list = h('ul', null, CODE.map(([path, about]) => {
    const parts = path.replace(/\/$/, '').split('/');
    const folder = path.endsWith('/');
    const depth = path.startsWith('src/arlab/') ? parts.length - 2 : parts.length - 1;
    const name = path === 'src/arlab/' ? path : `${parts[parts.length - 1]}${folder ? '/' : ''}`;
    const button = h('button', { type: 'button', class: folder ? 'dir' : '', style: `padding-left:${0.5 + depth * 1.1}rem` },
      h('span', null, name),
      folder ? h('span') : h('span', { class: 'size', style: `width:${Math.max(3, (100 * size(path)) / most)}%` }));
    button.addEventListener('click', () => pick(path, about, button));
    buttons.push(button);
    return h('li', null, button);
  }));
  root.append(h('div', { class: 'tree' }, h('div', { class: 'board' }, list), detail));
  pick(CODE[5][0], CODE[5][1], buttons[5]);
};

W.commands = (root) => {
  const list = [
    ['lab tasks', 'Describes the 93 jobs.'],
    ['lab run --agent ollama:qwen2.5:7b', 'Runs or resumes a sweep. Takes --trials, --step-cap and --cost-cap.'],
    ['lab status', 'Lists sweeps and how far they got.'],
    ['lab metrics', 'Reliability scores and comparisons.'],
    ['lab taxonomy', 'Counts the failure labels.'],
    ['lab gate --k 3', 'Fits and reports the handoff score.'],
    ['lab cost', 'Estimates the price of a paid model.'],
    ['lab export', 'Writes the data file.'],
  ];
  root.append(h('div', { class: 'cmds' }, list.map(([command, about]) => h('div', { class: 'cmd' }, h('code', null, command), h('p', null, about)))),
    h('p', { class: 'muted' }, 'If you have not installed the lab, write PYTHONPATH=src python -m arlab in place of lab.'));
};

W.schema = (root) => {
  const parts = {
    export: ['about the file', [['created_at', 'When it was written'], ['source', 'stub, live, mixed or sample'], ['is_real_data', 'False for the made-up sample'], ['counts', 'How many jobs, sweeps and runs']]],
    domain: ['the company', [['tools', 'Name, kind and inputs'], ['policy_rules', 'ID, title and summary']]],
    tasks: ['the jobs', [['task_id', 'Name of the job'], ['category', 'Which of the five kinds'], ['user_goal', 'What the caller says first'], ['expected_changes', 'How the records should end up'], ['required_info', 'What must be said'], ['must_escalate', 'Whether a person has to take over']]],
    sweeps: ['one agent, all jobs', [['sweep_id', 'The same settings always give the same ID'], ['agent_config', 'Model and temperature'], ['trials_per_task', 'Tries at each job'], ['step_cap', 'Turn limit'], ['cost_cap_usd', 'Spending limit']]],
    runs: ['one call each', [['run_id', 'Sweep, job and try number'], ['reward', 'db, comm, policy and total'], ['failure_modes', 'Labels, empty if right'], ['stop_reason', 'Why the call ended'], ['db_diff', 'What changed in the records'], ['gate', 'Risk score, if it was stored']]],
    steps: ['inside a call', [['kind', 'thought, tool_call, message or escalate'], ['tool_call', 'Name, inputs and whether it worked'], ['text', 'What was said'], ['retry_of', 'Which earlier step it repeats'], ['t_ms', 'When it happened']]],
    metrics: ['the scores', [['by_agent', 'pass^k with ranges'], ['comparisons', 'Differences, and whether they are real'], ['failure_distribution', 'Label counts'], ['gate_curve', 'What each limit would have done']]],
  };
  const out = h('div', { class: 'panel-info scroll', 'aria-live': 'polite' });
  const buttons = Object.entries(parts).map(([key, [about]]) => h('button', { type: 'button', onclick: () => pick(key) }, key, h('small', null, about)));
  function pick(key) {
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(Object.keys(parts)[i] === key)));
    swap(out, h('table', null, h('thead', null, h('tr', null, h('th', null, 'Field'), h('th', null, 'What it holds'))),
      h('tbody', null, parts[key][1].map(([field, text]) => h('tr', null, h('td', null, h('code', null, field)), h('td', null, text))))));
  }
  root.append(h('div', { class: 'board' }, h('div', { class: 'er' }, buttons), out));
  pick('runs');
};

W.tests = (root) => {
  const about = {
    'tests/test_domain.py': 'The company, its database and tools',
    'tests/test_gate_and_export.py': 'The warning score and the data file',
    'tests/test_harness.py': 'Running and resuming, and a check that every job can be solved',
    'tests/test_llm_agent.py': 'Talking to a model, with a fake server',
    'tests/test_metrics.py': 'The scores and their ranges',
    'tests/test_policy_and_grading.py': 'Each rule and the marking',
  };
  const most = Math.max(...Object.values(D.tests));
  const total = Object.values(D.tests).reduce((a, b) => a + b, 0);
  const fills = [];
  const rows = Object.entries(D.tests).sort((a, b) => b[1] - a[1]).map(([file, n]) => {
    const fill = h('i', { style: 'background:var(--pass)' });
    fills.push([fill, (100 * n) / most]);
    return h('div', { class: 'hbar', style: 'grid-template-columns:minmax(9rem,18rem) 1fr 3rem' }, h('span', null, about[file] || file), h('span', { class: 'track' }, fill), h('span', null, String(n)));
  });
  root.append(h('div', { class: 'board' }, h('p', { class: 'big' }, `${total} tests`), rows));
  requestAnimationFrame(() => requestAnimationFrame(() => fills.forEach(([f, w]) => { f.style.width = `${w}%`; })));
};

W.scripted = (root, page) => {
  const chart = h('div', { class: 'scroll' });
  const gate = D.scripted_gate;
  root.append(h('div', { class: 'board' }, chart, reliabilityTable(D.scripted),
    h('p', null, `I checked the warning score here too. For the hasty script, it reaches ${gate['stub-hasty'].steps5.auc.toFixed(3)} after 5 steps. For the careful script, it is ${gate['stub-careful'].steps3.auc.toFixed(3)} after 3, no better than a coin toss, because that script’s mistakes come at the end of a call.`)));
  page.addEventListener('shown', () => swap(chart, reliabilityChart(D.scripted, ['var(--m1)', 'var(--m2)', 'var(--m3)'])));
};

W.limits = (root) => {
  const items = [
    ['caller', 'The caller is scripted', 'A simple program plays the customer and is sometimes unhelpful.', 'Next: let a second model play the caller.'],
    ['labels', 'Words are matched exactly', 'A right answer phrased differently can be marked wrong. A wrong statement can also pass if the expected words appear in it.', 'Next: let a model judge what was said.'],
    ['runner', 'The turn limit is tight', 'At 12 turns, the 3B Qwen was cut off in 82% of calls.', 'Next: run again with a higher limit.'],
    ['agent', 'Three small models', 'One setting each, on one laptop. Larger models may behave differently.', 'Next: add an adapter for a larger model.'],
    ['gate', 'The warning is simple', 'It uses a few counts from the first steps. Its ranges may be a little too narrow.', 'Next: use the words the agent says as clues.'],
    ['db', 'An invented world', 'One pretend company and 93 jobs. Real customers are messier.', 'Next: add more kinds of jobs.'],
  ];
  root.append(h('div', { class: 'limits' }, items.map(([shape, title, text, next]) => h('div', { class: 'limit' }, icon(shape), h('h3', null, title), h('p', null, text), h('p', { class: 'next' }, next)))));
};

W.cost = (root) => {
  const prices = [['Claude Haiku 5.5', 0.85, 0.58, 0.29], ['Claude Sonnet 5.6', 16.91, 11.24, 5.62], ['Claude Opus 5.6', 33.81, 22.49, 11.24]];
  let way = 1;
  const out = h('div', { 'aria-live': 'polite' });
  const fills = prices.map(() => h('i', { style: 'background:var(--accent)' }));
  const labels = prices.map(() => h('span'));
  out.append(...prices.map(([name], i) => h('div', { class: 'hbar' }, h('span', null, name), h('span', { class: 'track' }, fills[i]), labels[i])));
  const draw = () => prices.forEach((p, i) => {
    fills[i].style.width = `${(100 * p[way]) / 33.81}%`;
    labels[i].textContent = `$${p[way].toFixed(2)}`;
  });
  root.append(h('div', { class: 'board' },
    chips([[1, 'Plain'], [2, 'With prompt caching'], [3, 'Caching and batch']], way, (v) => { way = Number(v); draw(); }, 'How it is bought'),
    out,
    h('p', { class: 'muted' }, 'Prices from ', h('a', { href: 'https://platform.claude.com/docs/en/about-claude/pricing' }, 'the published price list'), '. No paid provider has been chosen.')));
  requestAnimationFrame(() => requestAnimationFrame(draw));
};

W.glossary = (root) => {
  const terms = [
    ['Agent', 'A language model that can act, here by using tools while talking to a caller.'],
    ['Tool', 'One action the agent may take, such as looking up a bill or taking a payment.'],
    ['Job or task', 'One thing a caller wants. There are 93.'],
    ['Try or trial', 'One attempt at a job. Each job gets five.'],
    ['Run', 'One call: one agent, one job, one try.'],
    ['Sweep', 'All the runs of one agent: 93 jobs times 5 tries.'],
    ['pass^k', 'The chance that k tries at a job are all right, averaged over jobs.'],
    ['95% range', 'Where the score would mostly fall if the jobs were drawn again. Also called a confidence interval.'],
    ['Bootstrap', 'Redrawing the jobs many times, with repeats, to find that range.'],
    ['Paired comparison', 'Comparing two agents job by job on the same redraws.'],
    ['Failure label', 'A short name for what went wrong in a call.'],
    ['Policy rule', 'Something the agent must or must not do, checked after the call.'],
    ['Turn or step limit', 'The most moves an agent gets in one call. Here it is 12.'],
    ['Handoff, or gate', 'Passing a risky call to a person before it fails.'],
    ['Logistic regression', 'A simple model that adds up weighted clues into a chance between 0 and 1.'],
    ['AUC', 'How often a failed call is ranked riskier than a good one. A score of 0.5 is a coin toss, and 1 is perfect.'],
    ['Open-weight model', 'A model you can download and run yourself.'],
    ['Ollama', 'A free program that runs such models on your own computer.'],
    ['Scripted agent', 'A program that follows the answer key and makes mistakes at set rates. I use it to test the lab.'],
    ['tau-bench', 'A published test of tool-using agents. The reliability score comes from it.'],
  ];
  const grid = h('div', { class: 'gloss' }, terms.map(([term, text]) => h('div', null, h('h3', null, term), h('p', null, text))));
  const box = h('input', { type: 'search', placeholder: 'Find a word', 'aria-label': 'Find a word', oninput: (e) => {
    const q = e.target.value.toLowerCase();
    [...grid.children].forEach((c, i) => { c.hidden = !terms[i].join(' ').toLowerCase().includes(q); });
  } });
  root.append(h('div', { class: 'search', style: 'max-width:20rem;margin-bottom:var(--space)' }, box), grid);
};

