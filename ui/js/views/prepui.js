// Interview prep on the application page. By devstral (v3-prep); small fixes by the coordinator.
import { h, icon, toast, busy } from '../dom.js';
import { api } from '../api.js';

export function prepCard(app, refresh) {
  if (!app.posting) return null;

  const title = h('h2', { class: 'card-title' }, 'Interview prep');
  const sub = h('p', { class: 'card-sub' },
    'Likely questions for this job, the proof you have for each, and a talking point built only from that proof.'
  );

  if (!(app.prep || []).length && !app.prep_state) {
    const para = h('p', {}, 'It takes a minute or two with the local AI to write talking points. You can leave this page while it works.');
    const btn = h('button', {
      class: 'btn btn-primary',
      onClick: () => busy(btn, async () => {
        try { await api.post(`/applications/${encodeURIComponent(app.id)}/prep`, {}); refresh(); }
        catch (e) { toast(e.message, 'bad'); }
      })
    }, [icon('sparkle'), ' Get ready for the interview']);
    return h('div', { class: 'card' }, [title, sub, para, btn]);
  }

  if (app.prep_state === 'working') {
    const callout = h('div', { class: 'callout' }, icon('sparkle'), h('div', {}, 'Writing talking points… you can leave this page.'));
    const storyMap = renderStoryMap(app.prep, false);
    const pollCard = h('div', { class: 'card' }, [title, sub, callout, storyMap]);
    // Keep checking until the page redraws this card (then the new card takes over) or the person leaves.
    const tick = () => { if (!pollCard.isConnected) return; refresh(); setTimeout(tick, 6000); };
    setTimeout(tick, 6000);
    return pollCard;
  }

  if (app.prep_state === 'error') {
    const callout = h('div', { class: 'callout warn' },
      'The talking points didn\'t finish, but the story map below is ready.'
    );
    const btn = h('button', {
      class: 'btn btn-secondary',
      onClick: () => busy(btn, async () => {
        try { await api.post(`/applications/${encodeURIComponent(app.id)}/prep`, {}); refresh(); }
        catch (e) { toast(e.message, 'bad'); }
      })
    }, 'Try again');
    const storyMap = renderStoryMap(app.prep, false);
    return h('div', { class: 'card' }, [title, sub, callout, btn, storyMap]);
  }

  const storyMap = renderStoryMap(app.prep, true);
  const refreshBtn = h('button', {
    class: 'btn btn-ghost btn-sm',
    onClick: () => busy(refreshBtn, async () => {
      try { await api.post(`/applications/${encodeURIComponent(app.id)}/prep`, {}); refresh(); }
      catch (e) { toast(e.message, 'bad'); }
    })
  }, 'Write fresh talking points');

  const tip = app.status === 'drafted'
    ? h('p', { class: 'hint' }, 'Tip: most people prepare once they hear back. It\'s here whenever you need it.')
    : null;

  return h('div', { class: 'card' }, [title, sub, tip, storyMap, refreshBtn]);
}

function renderStoryMap(prep, showTalkingPoints) {
  const mustHaves = prep.filter(p => p.kind === 'basic');
  const niceToHaves = prep.filter(p => p.kind === 'preferred');

  const mustSection = mustHaves.length > 0
    ? h('div', {}, [
        h('h4', {}, 'Must-haves'),
        ...mustHaves.map(p => renderPrepItem(p, showTalkingPoints))
      ])
    : null;

  const niceSection = niceToHaves.length > 0
    ? h('div', {}, [
        h('h4', {}, 'Nice to have'),
        ...niceToHaves.map(p => renderPrepItem(p, showTalkingPoints))
      ])
    : null;

  return h('div', { class: 'stack' }, [mustSection, niceSection]);
}

function renderPrepItem(prep, showTalkingPoints) {
  const question = h('strong', {}, prep.question);
  const requirement = h('p', { class: 'hint' }, prep.requirement);
  const proof = prep.evidence.length > 0
    ? h('ul', { class: 'hint' }, prep.evidence.map(e => h('li', {}, e)))
    : h('p', { class: 'hint' }, 'No confirmed proof matched this one yet. Think of an example before the interview.');
  const talkingPoint = showTalkingPoints && prep.talking_point
    ? h('div', { class: 'callout ok' }, [
        prep.talking_point,
        h('button', {
          class: 'btn btn-ghost btn-sm',
          onClick: () => navigator.clipboard.writeText(prep.talking_point)
            .then(() => toast('Copied'))
            .catch(() => toast('Copy failed', 'bad'))
        }, 'Copy')
      ])
    : null;

  return h('div', { class: 'prep-item' }, [question, requirement, h('div', { class: 'hint' }, h('strong', {}, 'Your proof')), proof, talkingPoint]);
}
