import {api} from './api.js';
import {h, icon} from './dom.js';
import {render as renderHome} from './views/home.js';
import {render as renderEvidence} from './views/evidence.js';
import {renderNew, renderApp} from './views/apply.js';
import {render as renderTracker} from './views/tracker.js';
import {render as renderSettings} from './views/settings.js';
import {render as renderInsights} from './views/insights.js';

const routes = {
  home: {name: 'Home', render: renderHome},
  evidence: {name: 'Evidence', render: renderEvidence},
  new: {name: 'New application', render: renderNew},
  app: {name: 'Application', render: renderApp},
  tracker: {name: 'Tracker', render: renderTracker},
  insights: {name: 'Insights', render: renderInsights},
  settings: {name: 'Settings', render: renderSettings}
};

const page = document.querySelector('#view .page');
const navItems = document.querySelectorAll('.nav-item');
const statusDot = document.querySelector('.status-line .dot');
const statusText = document.getElementById('ollama-status');

function setActive(route) {
  navItems.forEach(item => {
    const r = item.dataset.route;
    if (r === route || (r === 'tracker' && route === 'app')) item.classList.add('active');
    else item.classList.remove('active');
  });
}

async function updateOllamaStatus() {
  try {
    const health = await api.get('/health');
    const ok = Boolean(health.ollama && health.ollama.ok);
    statusText.textContent = ok ? 'Local AI ready' : 'Ollama isn\u2019t running';
    statusDot.className = ok ? 'dot ok' : 'dot bad';
  } catch {
    statusText.textContent = 'Groundwork server stopped';
    statusDot.className = 'dot bad';
  }
}

let cleanup = null;

async function loadRoute(hash) {
  const [path, param] = hash.replace(/^#\/?/, '').split('/');
  const key = path || 'home';
  const route = routes[key];
  if (!route) { window.location.hash = '#/home'; return; }
  if (typeof cleanup === 'function') { try { cleanup(); } catch { /* ignore */ } }
  cleanup = null;
  setActive(key);
  document.title = `${route.name} \u00b7 Groundwork`;
  page.replaceChildren();
  window.scrollTo(0, 0);
  try {
    const result = await route.render(page, {id: param ? decodeURIComponent(param) : undefined});
    if (typeof result === 'function') cleanup = result;
  } catch (e) {
    console.error(e);
    page.replaceChildren(h('div', {class: 'callout bad', role: 'alert'},
      icon('alert'), h('div', {}, h('strong', {}, 'Something went wrong on this page. '), e.message || String(e))));
  }
}

function init() {
  const navIcons = {home: 'home', evidence: 'file', new: 'plus', tracker: 'list', insights: 'sparkle', settings: 'settings'};
  navItems.forEach(a => { const old = a.querySelector('svg'); if (old) old.replaceWith(icon(navIcons[a.dataset.route] || 'dash')); });
  window.addEventListener('hashchange', () => loadRoute(window.location.hash));
  loadRoute(window.location.hash || '#/home');
  updateOllamaStatus();
  setInterval(updateOllamaStatus, 30000);
}

init();
