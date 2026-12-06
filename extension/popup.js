const conn = document.querySelector('#conn');
const statusEl = document.querySelector('#status');
const look = document.querySelector('#look');

function ago(ms) {
  const m = Math.round((Date.now() - ms) / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 24 ? `${h} hr ago` : `${Math.round(h / 24)} days ago`;
}

async function draw() {
  let ok = false;
  try {
    const res = await fetch('http://127.0.0.1:8787/api/discovery');
    ok = res.ok;
  } catch (e) { ok = false; }
  conn.querySelector('.dot').className = 'dot' + (ok ? ' ok' : '');
  conn.querySelector('span:last-child').textContent = ok ? 'Connected to Groundwork' : 'Groundwork isn’t running. Open it, then try again.';
  look.disabled = !ok;
  const s = await chrome.storage.local.get(['status', 'statusAt', 'lastRun']);
  const parts = [];
  if (s.status) parts.push(s.status + (s.statusAt ? ` (${ago(s.statusAt)})` : ''));
  statusEl.textContent = parts.join(' ');
}

look.addEventListener('click', () => {
  look.disabled = true;
  look.textContent = 'Looking…';
  chrome.runtime.sendMessage({type: 'look-now'}, res => {
    if (!res || !res.ok) {
      statusEl.textContent = (res && res.error) || 'Couldn’t start.';
      look.disabled = false;
      look.textContent = 'Look now';
    }
  });
});

draw();
setInterval(draw, 3000);
