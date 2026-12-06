import { api } from '../api.js';
import { h, icon, toast, busy } from '../dom.js';

// "Will Groundwork run well on this computer?" for the Settings page.
// First draft by devstral (v4-setup); rewritten by the coordinator: element attributes, busy buttons, in-place refresh.

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch (e) { toast(`Couldn’t copy: ${e.message}`, 'bad'); }
}

function button(label, cls, onClick, iconName) {
  const b = h('button', {class: `btn ${cls} btn-sm`, type: 'button'}, iconName ? icon(iconName, 14) : null, label);
  b.addEventListener('click', () => busy(b, onClick));
  return b;
}

function shell(...children) {
  return h('div', {class: 'card', id: 'machine'},
    h('h2', {class: 'card-title'}, 'This computer'),
    h('p', {class: 'card-sub'}, 'Groundwork runs its AI on this computer. Here’s whether everything it needs is in place.'),
    ...children);
}

export async function setupCard(onUseModel) {
  let data;
  try {
    data = await api.get('/setup');
  } catch (e) {
    return shell(h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn’t check this computer: ${e.message}`)));
  }
  let card;
  const redraw = async () => { const next = await setupCard(onUseModel); if (card.isConnected) card.replaceWith(next); };

  const messages = data.messages.map(m => {
    const cmd = (m.text.match(/run: (ollama pull \S+)/) || [])[1];
    return h('div', {class: `callout ${m.level}`}, icon(m.level === 'ok' ? 'check' : 'alert'),
      h('div', {}, m.text, cmd ? h('div', {style: 'margin-top:6px'}, button('Copy command', 'btn-secondary', () => copy(cmd))) : null));
  });

  const summary = h('dl', {class: 'kv'},
    h('dt', {}, 'Memory'), h('dd', {}, data.ram_gb ? `${data.ram_gb} GB` : 'Unknown'),
    h('dt', {}, 'Reads postings with'), h('dd', {}, data.roles.parser.model),
    h('dt', {}, 'Writes documents with'), h('dd', {}, data.roles.writer.model));

  const use = (key, name) => async () => { await onUseModel(key, name); await redraw(); };
  const installed = data.models.length
    ? data.models.map(m => h('div', {class: 'rate-row'},
        h('div', {}, h('strong', {}, m.name), h('span', {class: 'hint'}, ` ${m.size_gb} GB`),
          m.fits ? null : h('span', {class: 'hint'}, ' · may be too big for this computer')),
        h('div', {class: 'actions'},
          data.roles.parser.model === m.name ? h('span', {class: 'pill st-applied'}, 'Reading') : button('Use for reading', 'btn-ghost', use('parser_model', m.name)),
          data.roles.writer.model === m.name ? h('span', {class: 'pill st-applied'}, 'Writing') : button('Use for writing', 'btn-ghost', use('writer_model', m.name)))))
    : [h('p', {class: 'hint'}, data.ollama_ok ? 'No models installed yet.' : 'Start Ollama to see installed models.')];

  const recommended = data.recommended.map(r => h('div', {class: 'rate-row'},
    h('div', {}, h('strong', {}, r.name), h('div', {class: 'hint'}, r.note)),
    h('div', {class: 'actions'}, r.installed ? h('span', {class: 'pill st-applied'}, 'Installed')
      : button(`Copy “ollama pull ${r.name}”`, 'btn-secondary', () => copy(`ollama pull ${r.name}`)))));

  card = shell(...messages, summary,
    h('h3', {}, 'Models on this computer'), ...installed,
    h('h3', {}, 'Recommended for this computer'), ...recommended,
    h('div', {}, button('Check again', 'btn-ghost', redraw, 'refresh')));
  return card;
}
