/* Carryover web app — vanilla JS, no build step.
 * All user-provided text is inserted with text nodes (never innerHTML). */
'use strict';

const state = { me: null, timer: null };

/* ------------------------------------------------------------ helpers */

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

async function api(path, data) {
  const opts = { method: data ? 'POST' : 'GET', credentials: 'same-origin',
                 headers: { 'X-Requested-With': 'carryover' } };
  if (data) {
    opts.headers['Content-Type'] = 'application/x-www-form-urlencoded';
    opts.body = new URLSearchParams(data).toString();
  }
  const res = await fetch('/api' + path, opts);
  let body = {};
  try { body = await res.json(); } catch (_) { /* empty or non-JSON body */ }
  if (!res.ok) {
    const err = new Error(body.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return body;
}

const money = (n) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(n);
const when = (sec) => (sec ? new Date(sec * 1000).toLocaleString() : '—');
const day = (iso) => new Date(iso + 'T00:00:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
const skillList = (s) => (s ? s.split(',').filter(Boolean) : []);
const stars = (n) => '★'.repeat(n) + '☆'.repeat(5 - n);

function flash(msg, kind = 'ok') {
  const box = document.getElementById('flash');
  box.replaceChildren(h('div', { class: `flash ${kind}` }, msg));
  clearTimeout(flash.t);
  flash.t = setTimeout(() => box.replaceChildren(), 5000);
}

function render(...nodes) {
  const app = document.getElementById('app');
  app.replaceChildren(...nodes.flat());
  app.focus({ preventScroll: true });
}

function formData(form) {
  const out = {};
  for (const [k, v] of new FormData(form).entries()) out[k] = v;
  return out;
}

/* Wraps a submit handler: disables the button, shows server errors inline. */
function onSubmit(handler) {
  return async (ev) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    const btn = form.querySelector('button[type=submit]');
    const errBox = form.querySelector('.form-error');
    if (errBox) errBox.textContent = '';
    if (btn) btn.disabled = true;
    try {
      await handler(formData(form), form);
    } catch (e) {
      if (errBox) errBox.textContent = e.message; else flash(e.message, 'err');
      if (e.status === 401) { state.me = null; renderNav(); }
    } finally {
      if (btn && btn.isConnected) btn.disabled = false;
    }
  };
}

function field(label, input, hint) {
  return h('label', { class: 'field' }, h('span', { class: 'lbl' }, label), input, hint ? h('small', { class: 'muted' }, hint) : null);
}

function chips(skills, highlight) {
  const hl = new Set(highlight || []);
  return h('div', { class: 'chips' }, skillList(skills).map((s) => h('span', { class: hl.has(s) ? 'chip hit' : 'chip' }, s)));
}

function matchInfo(sprintSkills) {
  if (!state.me || state.me.role !== 'candidate') return null;
  const mine = new Set(skillList(state.me.skills));
  const need = skillList(sprintSkills);
  const hit = need.filter((s) => mine.has(s));
  return { hit, pct: need.length ? Math.round((hit.length / need.length) * 100) : 0 };
}

function accountability(s) {
  const reviewedPct = s.employer_submissions ? Math.round((s.employer_reviewed / s.employer_submissions) * 100) : null;
  const paidPct = s.employer_submissions ? Math.round((s.employer_paid / s.employer_submissions) * 100) : null;
  return h('div', { class: 'acct' },
    h('strong', {}, s.company), ' · ',
    reviewedPct === null ? 'new employer, no track record yet'
      : [`reviews ${reviewedPct}% of submissions`, ' · ', `pays ${paidPct}%`,
         s.employer_avg_review_hours !== null ? ` · avg review ${Number(s.employer_avg_review_hours).toFixed(1)}h` : '']);
}

function badge(text, kind) { return h('span', { class: `badge ${kind || ''}` }, text); }

function setTimer(fn, ms) {
  clearTimeout(state.timer);
  state.timer = setTimeout(fn, ms);
}

/* ------------------------------------------------------------- nav */

function renderNav() {
  const nav = document.getElementById('nav');
  const me = state.me;
  const link = (href, text) => h('a', { href, class: location.hash === href ? 'active' : null }, text);
  if (!me) { nav.replaceChildren(link('#/', 'Sign in')); return; }
  const items = me.role === 'candidate'
    ? [link('#/sprints', 'Sprints'), link('#/mine', 'My Sprints'), link('#/vault', 'Evidence Vault')]
    : [link('#/employer', 'My Sprints'), link('#/new', 'Post a Sprint')];
  nav.replaceChildren(...items, link('#/profile', 'Profile'),
    h('button', { class: 'linkish', onclick: logout }, 'Log out'));
}

async function logout() {
  try { await api('/logout', {}); } catch (_) { /* session may already be gone */ }
  state.me = null;
  location.hash = '#/';
  route();
}

/* ------------------------------------------------------------ views */

function viewLanding() {
  const roleRadio = (value, label, checked) =>
    h('label', { class: 'radio' }, h('input', { type: 'radio', name: 'role', value, checked }), label);
  const companyField = field('Company', h('input', { name: 'company', maxlength: 120, autocomplete: 'organization' }));
  companyField.hidden = true;

  const register = h('form', { class: 'card', onsubmit: onSubmit(async (d) => {
      const r = await api('/register', d);
      state.me = r.user;
      flash('Welcome to Carryover.');
      location.hash = r.user.role === 'candidate' ? '#/profile' : '#/new';
    }) },
    h('h2', {}, 'Create an account'),
    h('div', { class: 'radios', onchange: (e) => { companyField.hidden = e.target.value !== 'employer'; } },
      roleRadio('candidate', "I'm a candidate", true), roleRadio('employer', "I'm hiring", false)),
    field('Your name', h('input', { name: 'display_name', required: true, maxlength: 80, autocomplete: 'name' }),
      'Employers only see this after you both agree to a Mutual Reveal.'),
    companyField,
    field('Email', h('input', { name: 'email', type: 'email', required: true, autocomplete: 'email' })),
    field('Password', h('input', { name: 'password', type: 'password', required: true, minlength: 8, maxlength: 128, autocomplete: 'new-password' }), 'At least 8 characters.'),
    h('p', { class: 'form-error' }),
    h('button', { type: 'submit' }, 'Create account'));

  const login = h('form', { class: 'card', onsubmit: onSubmit(async (d) => {
      const r = await api('/login', d);
      state.me = r.user;
      location.hash = r.user.role === 'candidate' ? '#/sprints' : '#/employer';
    }) },
    h('h2', {}, 'Sign in'),
    field('Email', h('input', { name: 'email', type: 'email', required: true, autocomplete: 'email' })),
    field('Password', h('input', { name: 'password', type: 'password', required: true, autocomplete: 'current-password' })),
    h('p', { class: 'form-error' }),
    h('button', { type: 'submit' }, 'Sign in'));

  render(
    h('section', { class: 'hero' },
      h('h1', {}, 'One paid audition. More than one shot.'),
      h('p', { class: 'lede' }, 'Hire on evidence, not adjectives. Candidates prove what they can do in paid, blind Sprints, and every reviewed Sprint becomes a Proof Card they keep, even if someone else gets the job.'),
      h('ul', { class: 'pillars' },
        h('li', {}, h('strong', {}, 'Paid Sprints'), ' — every candidate who submits gets a stipend.'),
        h('li', {}, h('strong', {}, 'Blind review'), ' — employers judge the work before they see who did it.'),
        h('li', {}, h('strong', {}, 'Curveballs'), ' — one standardized twist, the same for everyone.'),
        h('li', {}, h('strong', {}, 'Proof Cards'), ' — verified, reusable evidence in your Evidence Vault.'),
        h('li', {}, h('strong', {}, 'Mutual Reveal'), ' — identities unlock only when both sides agree.'),
        h('li', {}, h('strong', {}, 'No feed'), ' — no posts, likes, followers or infinite scroll.'))),
    h('section', { class: 'two-col' }, login, register));
}

async function viewSprints() {
  const { sprints } = await api('/sprints');
  const open = sprints.filter((s) => s.is_open && !s.is_mine).map((s) => ({ s, m: matchInfo(s.skills) }));
  open.sort((a, b) => (b.m ? b.m.pct : 0) - (a.m ? a.m.pct : 0) || a.s.deadline.localeCompare(b.s.deadline));
  const mySkills = skillList(state.me.skills);
  render(
    h('div', { class: 'page-head' }, h('h1', {}, 'Open Sprints'),
      h('p', { class: 'muted' }, mySkills.length
        ? 'Sorted by how well each Sprint matches the skills in your profile.'
        : ['Add skills to your ', h('a', { href: '#/profile' }, 'profile'), ' to see your match for each Sprint.'])),
    open.length ? open.map(({ s, m }) => sprintCard(s, m)) : h('p', { class: 'empty' }, 'No open Sprints right now. Check back soon.'));
}

function sprintCard(s, m) {
  return h('article', { class: 'card sprint' },
    h('div', { class: 'row' },
      h('div', {}, h('h3', {}, h('a', { href: `#/sprint/${s.id}` }, s.title)), h('div', { class: 'muted' }, s.role_title)),
      m ? h('div', { class: `match m${Math.floor(m.pct / 34)}` }, `${m.pct}% match`) : null),
    h('div', { class: 'facts' },
      h('span', {}, h('strong', {}, money(s.stipend)), ' Sprint stipend'),
      h('span', {}, 'Salary ', h('strong', {}, `${money(s.salary_min)}–${money(s.salary_max)}`)),
      h('span', {}, 'Deadline ', h('strong', {}, day(s.deadline)))),
    chips(s.skills, m ? m.hit : null),
    accountability(s),
    s.my_submission_id ? badge('You started this Sprint', 'info') : null);
}

async function viewSprint(id) {
  const { sprint: s } = await api(`/sprints/${id}`);
  const me = state.me;
  const m = matchInfo(s.skills);
  const actions = [];
  if (me.role === 'candidate') {
    if (s.my_submission_id) actions.push(h('a', { class: 'btn', href: '#/mine' }, 'Go to my Sprint'));
    else if (s.is_open) actions.push(h('button', { onclick: async (e) => {
      e.target.disabled = true;
      try {
        await api(`/sprints/${s.id}/start`, {});
        flash('Sprint started. Your Curveball will arrive during the Sprint.');
        location.hash = '#/mine';
      } catch (err) { flash(err.message, 'err'); e.target.disabled = false; }
    } }, `Start Sprint (${money(s.stipend)} stipend)`));
  }
  if (s.is_mine) {
    actions.push(h('a', { class: 'btn', href: `#/review/${s.id}` }, `Review submissions (${s.submitted_count})`));
    if (!s.closed) actions.push(h('button', { class: 'secondary', onclick: async (e) => {
      if (!confirm('Close this Sprint to new candidates? Candidates already working can still submit until the deadline.')) return;
      e.target.disabled = true;
      try { await api(`/sprints/${s.id}/close`, {}); flash('Sprint closed to new candidates.'); route(); }
      catch (err) { flash(err.message, 'err'); e.target.disabled = false; }
    } }, 'Close to new candidates'));
  }
  render(
    h('article', { class: 'card' },
      h('div', { class: 'row' },
        h('div', {}, h('h1', {}, s.title), h('div', { class: 'muted' }, `${s.role_title} · ${s.company}`)),
        s.is_open ? badge('Open', 'ok') : badge('Closed', 'muted')),
      h('div', { class: 'facts big' },
        h('span', {}, h('strong', {}, money(s.stipend)), h('small', {}, 'paid for your Sprint')),
        h('span', {}, h('strong', {}, `${money(s.salary_min)}–${money(s.salary_max)}`), h('small', {}, 'salary for the role')),
        h('span', {}, h('strong', {}, day(s.deadline)), h('small', {}, 'hiring deadline')),
        h('span', {}, h('strong', {}, s.curveball_after_min ? `${s.curveball_after_min} min` : 'At start'), h('small', {}, 'Curveball arrives'))),
      chips(s.skills, m ? m.hit : null),
      h('h3', {}, 'The brief'),
      h('p', { class: 'pre' }, s.brief),
      s.is_mine ? [h('h3', {}, 'Curveball (hidden from candidates until it arrives)'), h('p', { class: 'pre curveball' }, s.curveball)] : null,
      h('h3', {}, 'Employer track record'),
      accountability(s),
      h('div', { class: 'actions' }, actions)));
}

async function viewMine() {
  const { now, submissions } = await api('/my/submissions');
  const skew = Date.now() / 1000 - now;
  let soonest = Infinity;
  const cards = submissions.map((s) => {
    const waiting = !s.curveball && !s.submitted_at;
    if (waiting) soonest = Math.min(soonest, s.curveball_at - now);
    return mineCard(s, skew);
  });
  if (soonest !== Infinity && soonest < 6 * 3600) setTimer(route, Math.max(1, soonest + 1) * 1000);
  render(
    h('div', { class: 'page-head' }, h('h1', {}, 'My Sprints'),
      h('p', { class: 'muted' }, 'Your work is judged blind. Employers see a random label, never your name, unless you accept a Mutual Reveal.')),
    cards.length ? cards : h('p', { class: 'empty' }, ['You have not started a Sprint yet. ', h('a', { href: '#/sprints' }, 'Browse open Sprints'), '.']));
}

function mineCard(s, skew) {
  const status = s.reviewed_at ? badge('Reviewed', 'ok') : s.submitted_at ? badge('Submitted, awaiting review', 'info') : badge('In progress', 'warn');
  const parts = [
    h('div', { class: 'row' },
      h('div', {}, h('h3', {}, h('a', { href: `#/sprint/${s.sprint_id}` }, s.title)), h('div', { class: 'muted' }, `${s.role_title} · ${s.company} · you appear as “${s.anon_label}”`)),
      status),
    h('div', { class: 'facts' },
      h('span', {}, 'Started ', h('strong', {}, when(s.started_at))),
      h('span', {}, 'Deadline ', h('strong', {}, day(s.deadline))),
      h('span', {}, 'Stipend ', h('strong', {}, money(s.stipend)), s.paid_at ? ' — paid ✓' : s.submitted_at ? ' — pending' : '')),
  ];

  if (s.curveball) parts.push(h('div', { class: 'curveball-box' }, h('strong', {}, 'Curveball: '), h('span', { class: 'pre' }, s.curveball)));
  else if (!s.submitted_at) {
    const at = new Date((s.curveball_at + skew) * 1000);
    parts.push(h('div', { class: 'curveball-box waiting' }, `Your Curveball arrives at ${at.toLocaleString()}. You can submit once you have handled it.`));
  }

  if (!s.submitted_at && s.curveball && s.before_deadline) parts.push(submitForm(s));
  if (!s.submitted_at && !s.before_deadline) parts.push(h('p', { class: 'muted' }, 'The deadline passed before this Sprint was submitted.'));

  if (s.submitted_at) {
    parts.push(h('details', {}, h('summary', {}, `Your submission (${when(s.submitted_at)})`),
      h('p', { class: 'pre' }, s.work),
      s.link ? h('p', {}, h('a', { href: s.link, target: '_blank', rel: 'noopener noreferrer' }, s.link)) : null));
  }
  if (s.reviewed_at) {
    parts.push(h('div', { class: 'review' },
      h('div', { class: 'stars', 'aria-label': `${s.score} out of 5` }, stars(s.score)),
      h('p', { class: 'pre' }, s.feedback),
      s.card_code ? h('p', {}, 'Proof Card issued: ', h('a', { href: '#/vault' }, s.card_code)) : null));
  }
  if (s.reveal === 'requested') {
    const respond = (accept) => async (e) => {
      e.target.disabled = true;
      try { await api(`/submissions/${s.submission_id}/reveal-response`, { accept }); flash(accept === '1' ? 'Identities revealed. You can now message the employer.' : 'Reveal declined. You stay anonymous.'); route(); }
      catch (err) { flash(err.message, 'err'); e.target.disabled = false; }
    };
    parts.push(h('div', { class: 'reveal-box' },
      h('p', {}, h('strong', {}, `${s.company} wants to know who you are.`), ' Accepting reveals your name and email to them and theirs to you, and unlocks messaging.'),
      h('div', { class: 'actions' }, h('button', { onclick: respond('1') }, 'Accept Mutual Reveal'), h('button', { class: 'secondary', onclick: respond('0') }, 'Decline'))));
  }
  if (s.reveal === 'accepted') {
    parts.push(h('div', { class: 'reveal-box ok' },
      'Mutual Reveal accepted. Contact: ', h('strong', {}, s.employer_contact_name), ` <${s.employer_contact_email}> · `,
      h('a', { href: `#/messages/${s.submission_id}` }, 'Open messages')));
  }
  if (s.reveal === 'declined') parts.push(h('p', { class: 'muted' }, 'You declined the reveal request for this Sprint.'));
  return h('article', { class: 'card' }, parts);
}

function submitForm(s) {
  const cardsBox = h('div', { class: 'attach' }, h('span', { class: 'muted' }, 'Loading your Proof Cards…'));
  api('/vault').then(({ cards }) => {
    if (!cards.length) { cardsBox.replaceChildren(h('small', { class: 'muted' }, 'Proof Cards you earn will show up here so you can attach them to future Sprints.')); return; }
    cardsBox.replaceChildren(h('span', { class: 'lbl' }, 'Attach Proof Cards from your Evidence Vault (optional)'),
      h('small', { class: 'muted' }, 'Attached cards are shown to this employer. They can reveal which past Sprints you did, but not your name.'),
      cards.map((c) => h('label', { class: 'check' }, h('input', { type: 'checkbox', value: c.code, 'data-card': '1' }),
        `${c.sprint_title} · ${c.company} · ${stars(c.score)}`)));
  }).catch(() => cardsBox.replaceChildren());

  return h('form', { class: 'submit-form', onsubmit: onSubmit(async (d, form) => {
      d.cards = [...form.querySelectorAll('input[data-card]:checked')].map((i) => i.value).join(',');
      if (!confirm('Submit now? You cannot edit a submission afterwards.')) return;
      await api(`/submissions/${s.submission_id}/submit`, d);
      flash('Submitted. Your work goes to the employer under an anonymous label.');
      route();
    }) },
    field('Your work', h('textarea', { name: 'work', rows: 10, required: true, minlength: 20, maxlength: 20000 }),
      'Explain your solution and how you handled the Curveball. Do not include your name.'),
    field('Link (optional)', h('input', { name: 'link', type: 'url', maxlength: 500, placeholder: 'https://…' })),
    cardsBox,
    h('p', { class: 'form-error' }),
    h('button', { type: 'submit' }, 'Submit Sprint'));
}

async function viewVault() {
  const { cards } = await api('/vault');
  render(
    h('div', { class: 'page-head' }, h('h1', {}, 'Evidence Vault'),
      h('p', { class: 'muted' }, 'Every reviewed Sprint becomes a Proof Card. Cards are private until you make them public; public cards can be verified by anyone with the link.')),
    cards.length ? h('div', { class: 'grid' }, cards.map(proofCard)) : h('p', { class: 'empty' }, 'Your Proof Cards will appear here after an employer reviews one of your Sprints.'));
}

function proofCard(c) {
  const verifyUrl = `${location.origin}/#/verify/${c.code}`;
  const toggle = async (e) => {
    e.target.disabled = true;
    try { await api(`/cards/${c.code}/visibility`, { public: c.is_public ? '0' : '1' }); route(); }
    catch (err) { flash(err.message, 'err'); e.target.disabled = false; }
  };
  return h('article', { class: 'card proof' },
    h('div', { class: 'row' }, h('span', { class: 'proof-label' }, 'Proof Card'), c.is_public ? badge('Public', 'ok') : badge('Private', 'muted')),
    h('h3', {}, c.sprint_title),
    h('div', { class: 'muted' }, `${c.role_title} · ${c.company}`),
    h('div', { class: 'stars' }, stars(c.score)),
    chips(c.skills),
    h('p', { class: 'pre small' }, c.feedback),
    h('div', { class: 'muted small' }, `Issued ${when(c.issued_at)} · code ${c.code} · included a Curveball`),
    h('div', { class: 'actions' },
      h('button', { class: 'secondary', onclick: toggle }, c.is_public ? 'Make private' : 'Make public'),
      c.is_public ? h('button', { class: 'secondary', onclick: async () => {
        try { await navigator.clipboard.writeText(verifyUrl); flash('Verification link copied.'); }
        catch (_) { prompt('Copy this verification link:', verifyUrl); }
      } }, 'Copy verify link') : null));
}

async function viewVerify(code) {
  try {
    const { card: c } = await api(`/verify/${encodeURIComponent(code)}`);
    render(h('article', { class: 'card proof verify' },
      h('span', { class: 'proof-label' }, 'Verified Proof Card'),
      h('h1', {}, c.candidate_name),
      h('p', {}, 'completed the paid Sprint ', h('strong', {}, c.sprint_title), ` (${c.role_title}) for ${c.company}.`),
      h('div', { class: 'stars big' }, stars(c.score)),
      chips(c.skills),
      h('h3', {}, 'Employer feedback'),
      h('p', { class: 'pre' }, c.feedback),
      h('p', { class: 'muted small' }, `Submitted ${when(c.submitted_at)} · issued ${when(c.issued_at)} · code ${c.code}`),
      h('p', { class: 'muted small' }, 'This card was issued by Carryover from a real, blind-reviewed Sprint. It was not written by the candidate.')));
  } catch (e) {
    render(h('article', { class: 'card' }, h('h1', {}, 'Proof Card not found'), h('p', { class: 'muted' }, 'This card does not exist or its owner has made it private.')));
  }
}

async function viewProfile() {
  const me = state.me;
  render(h('form', { class: 'card narrow', onsubmit: onSubmit(async (d) => {
      const r = await api('/profile', d);
      state.me = r.user;
      flash('Profile saved.');
      route();
    }) },
    h('h1', {}, 'Profile'),
    h('p', { class: 'muted' }, me.role === 'candidate'
      ? 'Your profile is evidence-first. Employers never see your name or email unless you accept a Mutual Reveal.'
      : 'Your company name is shown on every Sprint you post, next to your public review and payment record.'),
    field('Name', h('input', { name: 'display_name', required: true, maxlength: 80, value: me.display_name })),
    me.role === 'employer' ? field('Company', h('input', { name: 'company', required: true, maxlength: 120, value: me.company })) : null,
    field('Headline', h('input', { name: 'headline', maxlength: 160, value: me.headline }), 'One line about the work you do. No buzzwords needed.'),
    me.role === 'candidate'
      ? field('Skills', h('input', { name: 'skills', maxlength: 1000, value: skillList(me.skills).join(', '), placeholder: 'python, sql, figma' }),
          'Comma separated. Used to match you to Sprints.')
      : null,
    h('p', { class: 'muted small' }, `Signed in as ${me.email} (${me.role})`),
    h('p', { class: 'form-error' }),
    h('button', { type: 'submit' }, 'Save profile')));
}

async function viewEmployer() {
  const { sprints } = await api('/sprints');
  const mine = sprints.filter((s) => s.is_mine);
  render(
    h('div', { class: 'page-head row' }, h('h1', {}, 'My Sprints'), h('a', { class: 'btn', href: '#/new' }, 'Post a Sprint')),
    mine.length ? mine.map((s) => h('article', { class: 'card sprint' },
      h('div', { class: 'row' },
        h('div', {}, h('h3', {}, h('a', { href: `#/sprint/${s.id}` }, s.title)), h('div', { class: 'muted' }, s.role_title)),
        s.is_open ? badge('Open', 'ok') : badge(s.closed ? 'Closed' : 'Deadline passed', 'muted')),
      h('div', { class: 'facts' },
        h('span', {}, h('strong', {}, s.submitted_count), ' submitted'),
        h('span', {}, h('strong', {}, s.in_progress_count), ' in progress'),
        h('span', { class: s.pending_review_count ? 'warn-text' : null }, h('strong', {}, s.pending_review_count), ' awaiting your review'),
        h('span', {}, 'Deadline ', h('strong', {}, day(s.deadline)))),
      h('div', { class: 'actions' }, h('a', { class: 'btn', href: `#/review/${s.id}` }, 'Review submissions'))))
      : h('p', { class: 'empty' }, 'You have not posted a Sprint yet.'));
}

function viewNewSprint() {
  const today = new Date();
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const inTwoWeeks = new Date(today.getTime() + 14 * 86400000);
  render(h('form', { class: 'card narrow', onsubmit: onSubmit(async (d) => {
      const r = await api('/sprints', d);
      flash('Sprint posted.');
      location.hash = `#/sprint/${r.sprint.id}`;
    }) },
    h('h1', {}, 'Post a Sprint'),
    h('p', { class: 'muted' }, 'A Sprint is a short, paid piece of real work. Salary range, stipend and deadline are required and shown publicly.'),
    field('Sprint title', h('input', { name: 'title', required: true, minlength: 3, maxlength: 120, placeholder: 'Build a CSV import validator' })),
    field('Role you are hiring for', h('input', { name: 'role_title', required: true, minlength: 2, maxlength: 120, placeholder: 'Backend Engineer' })),
    field('Brief', h('textarea', { name: 'brief', rows: 8, required: true, minlength: 20, maxlength: 8000 }),
      'What should candidates do, what should they hand in, and how will you judge it?'),
    field('Curveball', h('textarea', { name: 'curveball', rows: 4, required: true, minlength: 10, maxlength: 4000 }),
      'The same twist for every candidate, e.g. “the client now needs it to handle 10x the data”. Hidden until it arrives.'),
    field('Curveball arrives after (minutes)', h('input', { name: 'curveball_after_min', type: 'number', min: 0, max: 10080, required: true, value: 30 }),
      'Counted from when each candidate starts. 0 = immediately.'),
    field('Skills', h('input', { name: 'skills', required: true, maxlength: 1000, placeholder: 'python, sql, testing' }), 'Comma separated.'),
    h('div', { class: 'two-col tight' },
      field('Salary min (USD/yr)', h('input', { name: 'salary_min', type: 'number', min: 1, max: 10000000, required: true })),
      field('Salary max (USD/yr)', h('input', { name: 'salary_max', type: 'number', min: 1, max: 10000000, required: true }))),
    h('div', { class: 'two-col tight' },
      field('Sprint stipend (USD)', h('input', { name: 'stipend', type: 'number', min: 1, max: 100000, required: true }), 'Paid to every candidate who submits.'),
      field('Hiring deadline', h('input', { name: 'deadline', type: 'date', required: true, min: iso(today), value: iso(inTwoWeeks) }))),
    h('p', { class: 'form-error' }),
    h('button', { type: 'submit' }, 'Post Sprint')));
}

async function viewReview(id) {
  const [{ sprint: s }, { submissions }] = await Promise.all([api(`/sprints/${id}`), api(`/sprints/${id}/submissions`)]);
  render(
    h('div', { class: 'page-head' }, h('h1', {}, `Review: ${s.title}`),
      h('p', { class: 'muted' }, 'Blind review. You see anonymous labels only. Every review issues the candidate a Proof Card they keep, so be specific and fair.')),
    submissions.length ? submissions.map((sub) => reviewCard(sub)) : h('p', { class: 'empty' }, `No submissions yet. ${s.in_progress_count} candidate(s) in progress.`));
}

function reviewCard(sub) {
  const act = (path, data, msg) => async (e) => {
    e.target.disabled = true;
    try { await api(path, data); flash(msg); route(); }
    catch (err) { flash(err.message, 'err'); e.target.disabled = false; }
  };
  const attached = h('div', {});
  if (sub.cards) {
    attached.append(h('span', { class: 'muted small' }, 'Loading attached Proof Cards…'));
    api(`/submissions/${sub.submission_id}/cards`).then(({ cards }) => {
      attached.replaceChildren(h('h4', {}, 'Attached Proof Cards'),
        h('div', { class: 'grid small-cards' }, cards.map((c) => h('div', { class: 'card proof mini' },
          h('strong', {}, c.sprint_title), h('div', { class: 'muted small' }, `${c.company} · ${when(c.issued_at)}`),
          h('div', { class: 'stars' }, stars(c.score)), chips(c.skills), h('p', { class: 'pre small' }, c.feedback)))));
    }).catch(() => attached.replaceChildren());
  }

  const parts = [
    h('div', { class: 'row' }, h('h3', {}, sub.candidate),
      sub.reviewed_at ? badge('Reviewed', 'ok') : badge('Needs review', 'warn')),
    h('div', { class: 'muted small' }, `Submitted ${when(sub.submitted_at)}`),
    h('p', { class: 'pre' }, sub.work),
    sub.link ? h('p', {}, h('a', { href: sub.link, target: '_blank', rel: 'noopener noreferrer' }, sub.link)) : null,
    attached,
  ];

  if (!sub.reviewed_at) {
    parts.push(h('form', { class: 'review-form', onsubmit: onSubmit(async (d) => {
        await api(`/submissions/${sub.submission_id}/review`, d);
        flash('Review saved and Proof Card issued.');
        route();
      }) },
      field('Score', h('select', { name: 'score', required: true },
        h('option', { value: '' }, 'Choose…'),
        [5, 4, 3, 2, 1].map((n) => h('option', { value: n }, `${n} — ${stars(n)}`)))),
      field('Feedback (goes on their Proof Card)', h('textarea', { name: 'feedback', rows: 4, required: true, minlength: 20, maxlength: 4000 })),
      h('p', { class: 'form-error' }),
      h('button', { type: 'submit' }, 'Submit review')));
  } else {
    parts.push(h('div', { class: 'review' }, h('div', { class: 'stars' }, stars(sub.score)), h('p', { class: 'pre' }, sub.feedback)));
  }

  const actions = [];
  if (!sub.paid_at) actions.push(h('button', { class: 'secondary', onclick: act(`/submissions/${sub.submission_id}/paid`, {}, 'Stipend marked as paid.') }, 'Mark stipend paid'));
  else actions.push(badge(`Stipend paid ${when(sub.paid_at)}`, 'ok'));
  if (sub.reveal === 'none') actions.push(h('button', { onclick: act(`/submissions/${sub.submission_id}/reveal`, {}, 'Reveal requested. The candidate decides.') }, 'Request Mutual Reveal'));
  if (sub.reveal === 'requested') actions.push(badge('Reveal requested — waiting for candidate', 'info'));
  if (sub.reveal === 'declined') actions.push(badge('Candidate declined reveal', 'muted'));
  if (sub.reveal === 'accepted') actions.push(h('span', {}, 'Revealed: ', h('strong', {}, sub.candidate_name), ` <${sub.candidate_email}> · `,
    h('a', { href: `#/messages/${sub.submission_id}` }, 'Open messages')));
  parts.push(h('div', { class: 'actions' }, actions));
  return h('article', { class: 'card' }, parts);
}

async function viewMessages(id) {
  const { messages } = await api(`/submissions/${id}/messages`);
  const list = h('div', { class: 'thread' }, messages.length
    ? messages.map((m) => h('div', { class: m.mine ? 'msg mine' : 'msg' }, h('div', { class: 'muted small' }, `${m.sender} · ${when(m.created_at)}`), h('p', { class: 'pre' }, m.body)))
    : h('p', { class: 'muted' }, 'No messages yet. Messaging is open because you both agreed to a Mutual Reveal.'));
  render(
    h('div', { class: 'page-head' }, h('h1', {}, 'Messages'), h('a', { href: state.me.role === 'candidate' ? '#/mine' : '#/employer' }, '← Back')),
    h('article', { class: 'card' }, list,
      h('form', { class: 'send', onsubmit: onSubmit(async (d, form) => {
          await api(`/submissions/${id}/messages`, d);
          form.reset();
          route();
        }) },
        h('textarea', { name: 'body', rows: 3, required: true, maxlength: 4000, placeholder: 'Write a message…', 'aria-label': 'Message' }),
        h('p', { class: 'form-error' }),
        h('button', { type: 'submit' }, 'Send'))));
}

/* ------------------------------------------------------------ router */

async function route() {
  clearTimeout(state.timer);
  const parts = (location.hash.replace(/^#\/?/, '') || '').split('/').filter(Boolean);
  const [page, arg] = parts;

  if (page === 'verify' && arg) { renderNav(); return viewVerify(arg); }

  if (!state.me) {
    try { state.me = (await api('/me')).user; } catch (_) { state.me = null; }
  }
  renderNav();
  const me = state.me;
  if (!me) return viewLanding();

  const isId = (v) => /^\d+$/.test(v || '');
  try {
    if (me.role === 'candidate') {
      if (page === 'sprints' || !page) return await viewSprints();
      if (page === 'mine') return await viewMine();
      if (page === 'vault') return await viewVault();
    } else {
      if (page === 'employer' || !page) return await viewEmployer();
      if (page === 'new') return viewNewSprint();
      if (page === 'review' && isId(arg)) return await viewReview(arg);
    }
    if (page === 'sprint' && isId(arg)) return await viewSprint(arg);
    if (page === 'messages' && isId(arg)) return await viewMessages(arg);
    if (page === 'profile') return await viewProfile();
    render(h('article', { class: 'card' }, h('h1', {}, 'Page not found'), h('a', { href: '#/' }, 'Go home')));
  } catch (e) {
    if (e.status === 401) { state.me = null; renderNav(); return viewLanding(); }
    render(h('article', { class: 'card' }, h('h1', {}, 'Something went wrong'), h('p', {}, e.message), h('a', { href: '#/' }, 'Go home')));
  }
}

window.addEventListener('hashchange', route);
route();
