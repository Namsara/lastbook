'use strict';
/* "Ask the library" — chat with the local model, grounded in the library. Conversations stay on this device only. */
const Chat = (() => {
  const STARTERS_FR = [
    ['water', 'L’eau est coupée. Comment rendre l’eau potable ?'],
    ['hurt', 'Une plaie profonde saigne sans arrêt. Que faire ?'],
    ['power', 'Comment utiliser un groupe électrogène en sécurité pendant une panne ?'],
    ['food', 'Le réfrigérateur est arrêté depuis six heures. Quels aliments puis-je garder ?'],
    ['sanitation', 'Comment installer des toilettes de secours ?'],
    ['comms', 'Comment rester en contact sans téléphone ?'],
    ['grow', 'Quels légumes planter ce mois-ci ?'],
    ['repair', 'Où placer mon groupe électrogène 230 V pour éviter une intoxication au monoxyde de carbone ?']
  ];
  const STARTERS = [
    ['water', 'The tap water is off. How do I make water safe to drink?'],
    ['hurt', 'Someone has a deep cut that won’t stop bleeding. What do I do?'],
    ['power', 'How do I run a generator safely during a power outage?'],
    ['food', 'The fridge has been off for 6 hours. What food is still safe?'],
    ['sanitation', 'The toilets don’t work. How do we make an emergency toilet?'],
    ['comms', 'Phones are down. How can our household stay in contact?'],
    ['grow', 'What vegetables can I plant this month?'],
    ['repair', 'How do I change the oil on a Honda EU2200i generator?'],
  ];
  // The Chat page's first screen: one card per urgent guide, each asking its guide's starter question, then a few learning guides.
  // The ink drawings are the website's own (website-next/img/ink/), copied flat into web/ because builds ship web/ without folders.
  const HOME = [['water', 'water'], ['hurt', 'aid'], ['food', 'food'], ['power', 'power'], ['comms', 'radio'], ['grow', 'garden']];
  const LEARN = [['grow', 'garden'], ['health', 'carer'], ['energy', 'lantern']];
  const ABOUT_STARTERS = { doc: ['Explain this page in simple words', 'What are the warnings on this page?', 'Is there a video that shows this?'],
    video: ['Summarise what this video shows', 'What safety points does this video make?', 'Find a manual page that covers the same thing'],
    topic: ['What should I do first?', 'What are the most important warnings?', 'Which video should I watch first?'] };
  const states = () => french() ? { starting: 'Démarrage de l’IA locale…', thinking: 'Réflexion…', searching: 'Recherche dans la bibliothèque…', reading: 'Lecture des pages trouvées…', writing: 'Rédaction de la réponse…' } : STATES;
  const STATES = { starting: 'Starting the local AI…', thinking: 'Thinking…', searching: 'Searching the library…', reading: 'Reading the pages it found…', writing: 'Writing the answer…' };
  // Where an answer is: search, then read, then write (none yet while the local AI starts). A later round can search again, so a step can light up a second time.
  const stagesForLanguage = () => tr(['Search', 'Read', 'Write'], ['Recherche', 'Lecture', 'Rédaction']);
  const STAGE_AT = { starting: -1, thinking: 0, searching: 0, reading: 1, writing: 2 };
  // The stage the answer is at, and how far the local AI has loaded (null: no figure, so the bar sweeps).
  const stage = m => ({ at: STAGE_AT[m.state] ?? 0, pct: m.state === 'starting' && m.pct != null ? Math.max(0, Math.min(100, +m.pct || 0)) : null });
  const stageClass = (i, at) => i < at ? 'done' : i === at ? 'now' : '';
  function progress(m) {
    const { at, pct } = stage(m);
    const stages = stagesForLanguage().map((t, i) => `<li class="${stageClass(i, at)}">${t}</li>`).join('');
    return `<ol class="wk-stages" aria-hidden="true">${stages}</ol><span class="wk-bar${pct === null ? ' run' : ''}" aria-hidden="true"><span${pct === null ? '' : ` style="width:${pct}%"`}></span></span>`;
  }
  let chats = load(), live = {};   // live[chatId] = {abort, state, steps}
  let status = null;

  function load() { try { return JSON.parse(localStorage.getItem('sg.chats')) || [] } catch { return [] } }
  const keep = () => { try { return localStorage.getItem('sg.chatKeep') !== 'no' } catch { return true } };
  function persist() { if (!keep()) return; try { localStorage.setItem('sg.chats', JSON.stringify(chats.slice(0, 60))) } catch { } }
  const byId = id => chats.find(c => c.id === id);
  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const count = () => chats.length;

  async function getStatus() {
    try { status = await (await fetch('/api/assistant/status')).json() } catch { status = { online: false, error: 'server' } }
    return status;
  }

  /* ---------------------------------------------------------------- page -- */
  let root = null, cur = null, aboutCtx = null;
  async function page(main, parts, q) {
    root = main;
    const id = parts[0];
    cur = id ? byId(id) : null;
    if (id && !cur) { swap('#/ask'); return }
    const about = q.get('about'), me = routeSeq;
    const ctx = !cur && about ? await describe(about) : (cur && cur.about ? cur.aboutInfo : null);
    if (stale(me)) return;   // the person has gone to another page: the chat now open keeps its own context
    aboutCtx = ctx;
    document.title = (cur ? cur.title : tr('Chat', 'Discussion')) + ' · Lastbook';
    $('#tbTitle').textContent = cur ? cur.title : tr('Chat', 'Discussion');
    main.innerHTML = `<div class="chat">
      <aside class="chat-side" id="chatSide" aria-label="Conversations">
        <div class="cs-head"><b>${tr('Chats', 'Discussions')}</b><button class="iconbtn" id="closeSide" aria-label="${tr('Close chat list', 'Fermer les discussions')}">${ico('back')}</button></div>
        <a class="btn plain" href="#/ask" id="newChat2">${ico('ask')}${tr('New chat', 'Nouvelle discussion')}</a>
        <ul class="cs-list" id="csList"></ul>
        <div class="cs-privacy">
          <label><input type="checkbox" id="keepChats" ${keep() ? 'checked' : ''}> ${tr('Keep chat history on this device', 'Conserver l’historique sur cet appareil')}</label>
          <p class="small muted">${tr('Chats stay on this device. Nothing is sent anywhere except this computer’s own assistant.', 'Vos discussions restent sur cet appareil et seul l’assistant de cet ordinateur les reçoit.')}</p>
          <button class="btn plain" id="clearChats">${tr('Delete all chats', 'Supprimer toutes les discussions')}</button>
        </div>
      </aside>
      <section class="chat-main">
        <div class="chat-top">
          <button class="btn plain chat-histbtn" id="openSide" aria-label="${tr('Show chats', 'Afficher les discussions')}">${ico("clock")}<span>${tr('Chats', 'Discussions')}</span></button>
          <div class="chat-status" id="chatStatus" aria-live="polite"></div>
          <a class="btn plain" href="#/ask" id="newChat" aria-label="${tr('New chat', 'Nouvelle discussion')}">${ico('ask')}<span>${tr('New', 'Nouvelle')}</span></a>
        </div>
        ${q.get('from') && !cur ? `<div style="margin:2px 0 8px">${backButton(q.get('from'))}</div>` : ''}
        <div class="ai-setup" id="aiSetup" hidden></div>
        <div class="chat-log" id="chatLog" role="log" aria-live="polite" aria-label="Conversation"></div>
        <form class="composer" id="composer">
          <div class="ctxchip" id="ctxChip" hidden></div>
          <div class="comp-row">
            <label class="sr" for="chatIn">${tr('Your question', 'Votre question')}</label>
            <textarea id="chatIn" rows="1" placeholder="${tr('Ask a question…', 'Posez une question…')}" enterkeyhint="send"></textarea>
            <button class="sendbtn" id="sendBtn" aria-label="${tr('Send', 'Envoyer')}">${ico("up")}</button>
          </div>
          <p class="comp-note">${tr('Answers come from the library on this computer and can be wrong. Check the linked pages; get trained help for anything serious.', 'Les réponses issues de cette bibliothèque peuvent contenir des erreurs. Vérifiez les pages citées et demandez une aide qualifiée en cas de problème grave.')}</p>
        </form>
        <div class="ask-more" id="askMore" hidden></div>
      </section></div>`;
    renderSide(); renderCtx(); renderLog(); setBusy(!!busy());   // back on a chat whose answer is still being written: its Stop button
    const ta = $('#chatIn');
    ta.addEventListener('input', autosize);
    ta.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('#composer').requestSubmit() }
      if (e.key === 'Escape') stop();
    });
    $('#composer').addEventListener('submit', e => { e.preventDefault(); if (busy()) { if (e.submitter) stop(); return } send(ta.value) });   // Enter while an answer is written leaves it be: only the Stop button stops it
    $('#openSide').onclick = () => side(true);
    $('#closeSide').onclick = () => side(false);
    $('#keepChats').onchange = e => {
      try { localStorage.setItem('sg.chatKeep', e.target.checked ? 'yes' : 'no') } catch { }
      if (!e.target.checked) { try { localStorage.removeItem('sg.chats') } catch { } toast(tr('Chats will be forgotten when you close this page', 'Les discussions seront effacées à la fermeture de cette page.')) } else { persist(); toast(tr('Chats will be kept on this device', 'Les discussions seront conservées sur cet appareil.')) }
    };
    $('#clearChats').onclick = () => { if (!confirm(tr('Delete all chats on this device?', 'Supprimer toutes les discussions sur cet appareil ?'))) return; Object.values(live).forEach(l => l.abort && l.abort()); chats = []; try { localStorage.removeItem('sg.chats') } catch { } location.hash = '#/ask' };
    // A link in the chats list (New chat on the new-chat screen, the chat already open) may not change the page: close the list
    $('#chatSide').addEventListener('click', e => { if (e.target.closest('a[href]') && $('#chatSide.open')) side(false, '#chatIn') });
    // Widened past the chats column's breakpoint: the list is a column there, not a cover over the chat
    const wide = matchMedia('(min-width: 1000px)'), widened = () => { if (wide.matches && $('#chatSide.open')) side(false, '#chatIn') };
    wide.addEventListener('change', widened);
    leaving = () => { document.removeEventListener('keydown', escStop); wide.removeEventListener('change', widened) };
    document.addEventListener('keydown', escStop);
    statusLine();
    const initial = q.get('q');
    if (initial && !cur) { history.replaceState(null, '', '#/ask'); send(initial) }
    else if (matchMedia('(hover:hover)').matches) setTimeout(() => ta.focus({ preventScroll: true }), 60);
    const y = scrolls[here()];
    if (y != null) requestAnimationFrame(() => scrollTo(0, y)); else if (cur && cur.messages.length) scrollEnd(true); else scrollTo(0, 0);   // a new chat opens at its top
  }
  const escStop = e => { if (e.key !== 'Escape') return; if ($('#chatSide.open')) side(false); else if (busy()) stop() };
  // The chats list over the whole window (narrow windows): the chat behind it is out of reach until it closes.
  function side(open, to) {
    $('#chatSide').classList.toggle('open', open);
    $('.chat-main').inert = open;
    $(to || (open ? '#closeSide' : '#openSide')).focus();
  }
  function autosize() { const ta = $('#chatIn'); if (!ta) return; ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 180) + 'px' }
  const busy = () => cur && live[cur.id] && live[cur.id].running;
  // The optional local AI (desktop app): [ready?, the line to show]. The server version has no s.local.
  function localLine(l) {
    const gb = n => (n / 1e9).toFixed(0) + ' GB';
    if (french()) {
      const progress = l.pct != null ? ' ' + l.pct + ' %' : '…';
      return ({
        ready: [true, 'IA locale prête'],
        stopped: [true, 'IA locale disponible · son chargement à la première question peut prendre du temps'],
        loading: [true, 'Démarrage de l’IA locale' + progress],
        checking: [false, 'Vérification du fichier de l’IA locale' + progress],
        measuring: [false, 'Vérification de la mémoire de cet ordinateur…'],
        absent: [false, 'Aucune IA locale installée'],
        wrong: [false, 'Le fichier de l’IA locale ne convient pas.'],
        too_big: [false, `L’IA locale nécessite environ ${Math.round((l.needs_bytes || 0) / 1e9)} Go de mémoire.`],
        off: [false, 'IA locale désactivée'],
        error: [false, 'Le démarrage de l’IA locale a échoué.']
      })[l.state] || [false, 'IA locale indisponible'];
    }
    return ({
      ready: [true, 'Local AI ready'],
      stopped: [true, 'Local AI available · your first question loads it and may take a while'],
      loading: [true, `Starting the local AI${l.pct != null ? ' ' + l.pct + '%' : '…'}`],
      checking: [false, `Checking the local AI file${l.pct != null ? ' ' + l.pct + '%' : '…'}`],
      measuring: [false, 'Checking this computer’s memory…'],
      absent: [false, 'No local AI added'],
      wrong: [false, l.message || 'The local AI file is not the right one.'],
      too_big: [false, l.message || `The local AI needs about ${gb(l.needs_bytes || 0)} of memory.`],
      off: [false, 'Local AI is off'],
      error: [false, l.message || 'The local AI could not start.'],
    })[l.state] || [false, l.message || 'Local AI unavailable'];
  }
  let polling = null;
  async function statusLine() {
    const s = await getStatus(), el = $('#chatStatus'); if (!el) return;
    const ix = s.index || {}, l = s.local;
    const still = ix.state === 'indexing' || ix.state === 'indexing (other process)' ? ` · <span class="muted">${tr('still indexing', 'indexation en cours')} (${(ix.chunks || 0).toLocaleString()} ${tr('passages so far', 'passages indexés')})</span>` : '';
    if (l && (/ready|stopped|loading/.test(l.state) || !s.online)) {
      const [ok, line] = localLine(l);
      el.innerHTML = `<span class="${ok ? 'dotok' : 'dotoff'}"></span><span>${esc(line)}${ok ? still : `<span class="long"> — ${tr('search and reading still work', 'la recherche et la lecture restent disponibles')}</span>`}</span>`;
    } else {
      const srv = s.server;   // a model server the person chose in Settings (#78)
      el.innerHTML = s.online ? `<span class="dotok"></span>${srv ? esc(srv.model) + tr(' ready', ' prêt') : tr('Local assistant ready', 'Assistant local prêt')}${still}`
        : `<span class="dotoff"></span><span>${srv ? tr(`The model server at ${esc(srv.address)} is not answering`, `Le serveur du modèle à l’adresse ${esc(srv.address)} ne répond pas`) : tr('Assistant offline', 'Assistant hors ligne')}<span class="long">${tr(' — search and browsing still work', ' — la recherche et la consultation restent disponibles')}</span></span>`;
    }
    const sb = $('#sendBtn'); if (sb) sb.title = s.online ? tr('Send', 'Envoyer') : tr('The assistant is offline; you will get matching pages instead', 'Assistant hors ligne. Vous recevrez les pages correspondantes.');
    setupCard(s);
    clearTimeout(polling);
    if (l && /checking|measuring|loading/.test(l.state) && $('#chatStatus')) polling = setTimeout(statusLine, 1000);
  }
  // How to add the local AI, on a new chat when it is missing, wrong or off. The file comes from the website, outside the app.
  function setupCard(s) {
    const box = $('#aiSetup'), l = s.local; if (!box) return;
    const show = !!l && !s.online && /absent|wrong|off|error/.test(l.state) && !(cur && cur.messages.length);
    box.hidden = !show;
    if (!show) return;
    box.innerHTML = l.state === 'off'
      ? `<p>${tr('The local AI is turned off.', 'L’IA locale est désactivée.')}</p><div class="row"><button class="btn" data-ai="on">${tr('Turn on', 'Activer')}</button></div>`
      : l.state === 'error' ? `<p>${esc(l.message || tr('The local AI could not start.', 'Le démarrage de l’IA locale a échoué.'))}</p><div class="row"><button class="btn" data-ai="rescan">${tr('Look again', 'Rechercher à nouveau')}</button></div>`
      : `<p><b>${tr('Add the local AI to get written answers.', 'Ajoutez l’IA locale pour obtenir des réponses écrites.')}</b> ${tr('It is about 17 GB, and runs on this computer only.', 'Elle occupe environ 17 Go et fonctionne uniquement sur cet ordinateur.')}</p>
         <div class="row"><a class="btn" href="/ui/setup.html#manage">${tr('Add the local AI', 'Ajouter l’IA locale')}</a><button class="btn plain" data-ai="rescan">${tr('Look again', 'Rechercher à nouveau')}</button></div>
         <p class="small">${french() ? `Si vous avez déjà <code>${esc(l.file)}</code>, placez-le dans <b>LastbookData/models</b> puis relancez la recherche ou choisissez ce fichier dans les paramètres.` : `Already downloaded <code>${esc(l.file)}</code>? Move it into the <b>models</b> folder inside your <b>LastbookData</b> folder, then ${tr('Look again', 'Rechercher à nouveau')}. Or open <b>Add the local AI</b> and pick the file you already have.`}</p>`;
    $$('[data-ai]', box).forEach(b => b.onclick = async () => {
      b.disabled = true;
      try { await fetch('/api/assistant/local', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: b.dataset.ai }) }) } catch { }
      setTimeout(statusLine, 300);
    });
  }
  async function describe(about) {
    const [kind, id, n] = about.split(':');
    try {
      if (kind === 'topic') { const t = (await topics()).find(x => x.id === id); return { about, label: t ? (SHORT[id] || t.title) : id, sub: 'Guide', kind } }
      const d = await api('/api/doc/' + encodeURIComponent(id));
      return { about, kind, label: d.title, sub: kind === 'video' ? (n ? tr('Video at ', 'Vidéo à ') + clock(+n) : tr('Video', 'Vidéo')) : 'Page ' + (n || 1), href: kind === 'video' ? `#/watch/${encodeURIComponent(id)}${n ? '?t=' + n : ''}` : `#/read/${encodeURIComponent(id)}?p=${n || 1}` };
    } catch { return null }
  }
  function renderCtx() {
    const el = $('#ctxChip'); if (!el) return;
    const a = aboutCtx;
    if (!a) { el.hidden = true; return }
    el.hidden = false;
    el.innerHTML = `${ico(a.kind === 'video' ? 'video' : a.kind === 'topic' ? 'book' : 'page')}<span>${tr('Asking about: ', 'Question sur ')}<b>${esc(a.label)}</b> <span class="muted">${esc(a.sub || '')}</span></span>${cur && cur.messages.length ? '' : `<button type="button" aria-label="${tr('Don’t use this as context', 'Retirer ce contexte')}" id="ctxX">×</button>`}`;
    const x = $('#ctxX'); if (x) x.onclick = () => { aboutCtx = null; renderCtx(); renderLog() };
  }
  function renderSide() {
    const el = $('#csList'); if (!el) return;
    el.innerHTML = chats.length ? chats.map(c => `<li><a href="#/ask/${c.id}" ${cur && cur.id === c.id ? 'aria-current="page"' : ''}><b>${esc(c.title)}</b><small>${new Date(c.updated).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} · ${c.messages.filter(m => m.role === 'user').length} question${c.messages.filter(m => m.role === 'user').length > 1 ? 's' : ''}</small></a><button class="iconbtn" data-del="${c.id}" aria-label="${tr('Delete this chat', 'Supprimer cette discussion')}">×</button></li>`).join('')
      : `<li class="muted small" style="padding:8px 4px">${tr('No chats yet.', 'Aucune discussion.')}</li>`;
    const clr = $('#clearChats'); if (clr) clr.hidden = !chats.length;   // nothing to delete
    $$('[data-del]', el).forEach(b => b.onclick = () => { const id = b.dataset.del; live[id]?.abort?.(); chats = chats.filter(c => c.id !== id); persist(); if (cur && cur.id === id) location.hash = '#/ask'; else renderSide() });
    // the list fades at an edge with more chats past it, so a row cut off there reads as more to scroll to
    const edge = () => { const more = el.scrollHeight - el.clientHeight; el.classList.toggle('more-b', more > 1 && el.scrollTop < more - 1); el.classList.toggle('more-t', more > 1 && el.scrollTop > 1) };
    el.onscroll = edge; edge();
    if (!el.lbEdge) { el.lbEdge = new ResizeObserver(edge); el.lbEdge.observe(el) }
  }

  /* --------------------------------------------------------------- log --- */
  function renderLog() {
    const log = $('#chatLog'); if (!log) return;
    const empty = !cur || !cur.messages.length, home = empty && !aboutCtx, more = $('#askMore');
    log.closest('.chat-main').classList.toggle('home', home);
    if (more) { more.hidden = !home; more.innerHTML = home ? homeMore() : '' }
    if (home) {
      log.innerHTML = `<div class="ask-hero">
        <div><h1>${tr('What do you need to know?', 'Que voulez-vous savoir ?')}</h1>
        <p class="lead">${tr('Answers from the guides, manuals and videos on this computer, with the page or video moment for each point.', 'Les réponses s’appuient sur les guides, manuels et vidéos de cet ordinateur et indiquent les pages ou passages concernés.')}</p></div>
        <img class="ink-art" src="/ui/ink-pair.svg" alt="" width="240" height="120"></div>`;
      $$('[data-start]', more).forEach(b => b.onclick = () => send(b.dataset.start));
      return;
    }
    if (empty) {
      const st = french() ? ['Que faire en premier ?', 'Quelles précautions prendre ?', 'Existe-t-il une vidéo sur le sujet ?'] : ABOUT_STARTERS[aboutCtx.kind] || [];
      log.innerHTML = `<div class="chat-empty">
        <div class="ce-mark">${ico('ask')}</div>
        <h1>${tr('Chat', 'Discussion')}</h1>
        <p class="lead">${tr('Answers are built only from the manuals, guides and video transcripts on this computer — with the exact page or video moment for each point.', 'Les réponses s’appuient uniquement sur les manuels, guides et transcriptions de cet ordinateur, avec les pages ou passages concernés.')}</p>
        <div class="starters">${st.map(t => ['ask', t]).map(([i, t]) => `<button class="starter" ${tcStyle(i)} data-start="${esc(t)}"><span class="ico">${ico(i)}</span><span>${esc(t)}</span></button>`).join('')}</div>
        <p class="small muted" style="margin-top:18px">${tr('It reads text only: it can’t see inside videos without captions, scanned pages without text, or raw map files. It tells you when the library has nothing on a question.', 'L’assistant lit le texte. Il n’a pas accès aux vidéos sans sous-titres, aux pages numérisées sans texte ni aux fichiers cartographiques bruts.')}</p></div>`;
      $$('[data-start]', log).forEach(b => b.onclick = () => send(b.dataset.start));
      fitEmpty();
      return;
    }
    log.innerHTML = cur.messages.map((m, i) => m.role === 'user' ? `<div class="msg user"><div class="bubble">${esc(m.content)}</div></div>` : `<div class="msg bot" id="m${i}">${botHtml(m, i)}</div>`).join('');
    wire(log);
  }
  function homeMore() {
    const q = Object.fromEntries(tr(STARTERS, STARTERS_FR)), title = id => esc(SHORT[id] || id);
    return `<p class="ask-safe"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 4.5 6v5.5c0 4.4 3.2 8.2 7.5 9.5 4.3-1.3 7.5-5.1 7.5-9.5V6z"/><path d="m8.8 12 2.2 2.2 4.2-4.6"/></svg>${tr('Runs on this computer. Nothing you ask leaves it.', 'L’assistant fonctionne sur cet ordinateur. Vos questions restent ici.')}</p>
      <h2 class="ask-h">${tr('Start with what matters', 'Commencer par l’essentiel')}</h2>
      <div class="ask-cards">${HOME.map(([id, art]) => `<button class="ask-card" ${tcStyle(id)} data-start="${esc(q[id])}">
        <span class="ink-tile"><img src="/ui/ink-${art}.svg" alt="" width="44" height="44"></span><span class="ac-t"><b>${title(id)}</b><span>${esc(q[id])}</span></span>${ico('right', 'ac-go')}</button>`).join('')}</div>
      <div class="ask-learn-head"><h2 class="ask-h">${tr('Keep learning', 'Continuer à apprendre')}</h2><a href="#/library">${tr('All skills', 'Tous les savoir-faire')}</a></div>
      <div class="ask-learn">${LEARN.map(([id, art]) => `<a href="#/t/${id}" ${tcStyle(id)}><span class="ink-tile"><img src="/ui/ink-${art}.svg" alt="" width="44" height="44"></span><span><b>${title(id)}</b><small>${tr('Step-by-step guide', 'Guide par étapes')}</small></span></a>`).join('')}</div>`;
  }
  // The page itself never scrolls while a chat is empty: in a window too short for every suggestion (or with lines wrapped narrow beside
  // the chats column), the last ones go, a row at a time down to one row, then the note under them, the introduction and the mark.
  function fitEmpty() {
    const e = $('.chat-empty'); if (!e) return;
    const all = $$('.starter', e), extra = ['p.small', '.lead', '.ce-mark'].map(s => $(s, e)).filter(Boolean);
    [...all, ...extra].forEach(x => x.style.removeProperty('display'));
    const over = () => document.scrollingElement.scrollHeight > innerHeight;
    if (!over()) return;
    const shown = all.filter(x => x.offsetWidth);
    for (let k = shown.length; k > 2 && over(); k -= 2) shown.slice(k - 2, k).forEach(x => x.style.display = 'none');
    for (const x of extra) if (over()) x.style.display = 'none';
  }
  addEventListener('resize', () => { if ($('.chat-empty')) fitEmpty() });
  function updateBot(i) {
    const el = $('#m' + i); if (!el || !cur) return renderLog();
    const m = cur.messages[i], l = live[cur.id], running = l && l.running && i === cur.messages.length - 1;
    if (running && !m.error && !m.fallback) { patchStream(el, m); wire(el); return }
    el.innerHTML = botHtml(m, i); wire(el);
  }
  /* An answer being written changes many times a second. Rebuilding the whole message each time loaded every page thumbnail
     again (they blinked), started the spinner and the progress bar over, and dropped any text being selected. While it is
     written, only the parts that changed are touched. Finished answer paragraphs keep their nodes, so a selection in an
     earlier paragraph stays put while the last, still-growing block is updated. When the answer is done, the message is
     drawn once in full, as before. */
  const kid = (parent, cls) => [...parent.children].find(n => n.classList.contains(cls));
  // patch-answer:start
  // Put new HTML into el without replacing earlier block nodes whose markup has not changed, so a selection in a
  // finished paragraph stays put while the trailing, still-growing block is updated.
  const PATCH_DESCEND = new Set(['UL', 'OL', 'TABLE', 'THEAD', 'TBODY', 'TFOOT', 'DIV', 'BLOCKQUOTE']);
  function sameNode(a, b) {
    if (a.nodeType !== b.nodeType) return false;
    if (a.nodeType === 3) return a.nodeValue === b.nodeValue;
    if (a.nodeType !== 1) return false;
    return a.tagName === b.tagName && a.outerHTML === b.outerHTML;
  }
  function syncAttrs(a, b) {
    for (const at of [...b.attributes]) if (a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value);
    for (const at of [...a.attributes]) if (!b.hasAttribute(at.name)) a.removeAttribute(at.name);
  }
  function syncChildren(dst, src) {
    const want = [...src.childNodes];
    let i = 0;
    while (i < want.length) {
      const b = want[i], a = dst.childNodes[i];
      if (a && sameNode(a, b)) { i++; continue }
      if (a && b && a.nodeType === 1 && b.nodeType === 1 && a.tagName === b.tagName && PATCH_DESCEND.has(a.tagName)) {
        syncAttrs(a, b);
        syncChildren(a, b);
        i++;
        continue;
      }
      break;
    }
    while (dst.childNodes.length > i) dst.removeChild(dst.lastChild);
    for (; i < want.length; i++) dst.appendChild(want[i]);
  }
  function patchAnswer(el, html) {
    if (!html) { while (el.firstChild) el.removeChild(el.firstChild); el.lbHtml = ''; return }
    if (el.lbHtml === html) return;
    const tmp = el.ownerDocument.createElement('div');
    tmp.innerHTML = html;
    syncChildren(el, tmp);
    el.lbHtml = html;
  }
  // patch-answer:end
  // One part of the message: made when it first has something to show, removed when it has nothing (a reset clears the
  // draft), and its HTML set only when that HTML changed. The answer uses patchAnswer so finished paragraphs stay put.
  function region(parent, tag, cls, inner, place) {
    let n = kid(parent, cls);
    if (!inner) { if (n) n.remove(); return }
    if (!n) { n = parent.ownerDocument.createElement(tag); n.className = cls; place(n) }
    if (n.lbHtml !== inner) { n.innerHTML = inner; n.lbHtml = inner }
  }
  function patchStream(el, m) {
    const doc = el.ownerDocument, { at, pct } = stage(m);
    let work = kid(el, 'working');
    if (!work) {   // the same parts progress() writes, made here when the message has none yet
      work = doc.createElement('div'); work.className = 'working';
      const ol = doc.createElement('ol'); ol.className = 'wk-stages'; ol.setAttribute('aria-hidden', 'true');
      for (const t of stagesForLanguage()) { const li = doc.createElement('li'); li.textContent = t; ol.append(li) }
      const bar = doc.createElement('span'); bar.className = 'wk-bar'; bar.setAttribute('aria-hidden', 'true'); bar.append(doc.createElement('span'));
      work.append(doc.createElement('b'), ol, bar);
      el.prepend(work);
    }
    const label = esc(states()[m.state] || tr('Working…', 'En cours…')) + (m.state === 'starting' && m.pct != null ? ` ${m.pct}%` : ''), b = work.children[0];
    if (b.lbHtml !== label) { b.innerHTML = label; b.lbHtml = label }
    // The stage list and the bar keep their elements, so the spinner and the bar's sweep carry on.
    [...kid(work, 'wk-stages').children].forEach((li, k) => { const c = stageClass(k, at); if (li.className !== c) li.className = c });
    const bar = kid(work, 'wk-bar'), fill = bar.children[0], width = pct === null ? '' : pct + '%';
    bar.classList.toggle('run', pct === null);
    if (fill.style.width !== width) fill.style.width = width;
    region(work, 'ul', 'steps', (m.steps || []).map(s => `<li>${stepText(s)}</li>`).join(''), n => work.append(n));
    const html = m.content ? md(m.content, m) : '';
    let ans = kid(el, 'answer');
    if (!html) { if (ans) ans.remove() }
    else {
      if (!ans) { ans = doc.createElement('div'); ans.className = 'answer'; work.after(ans) }
      patchAnswer(ans, html);
    }

    const found = m.sources || [];
    region(el, 'div', 'prefound', found.length ? `<p class="small muted">${tr('Pages found so far — you can open them while the answer is written:', 'Vous pouvez déjà ouvrir les pages trouvées.')}</p>${srcCards(found.slice(0, 6), true)}` : '', n => el.append(n));
  }
  // sources-finish:start (app/tests/test_chat_steps.py)
  // After a normal `done` event, `cited` is the final list. If the user stops mid-stream,
  // `cited` is empty, so keep the sources already received.
  const sourcesForFinish = m => m.cited || (m.stopped ? (m.sources || []) : []) || [];
  // sources-finish:end
  function botHtml(m, i) {
    const l = live[cur.id], running = l && l.running && i === cur.messages.length - 1;
    const steps = (m.steps || []).map(s => `<li>${stepText(s)}</li>`).join('');
    const found = m.sources || [];
    let h = '';
    if (running) h += `<div class="working"><b>${esc(states()[m.state] || tr('Working…', 'En cours…'))}${m.state === 'starting' && m.pct != null ? ` ${m.pct}%` : ''}</b>${progress(m)}${steps ? `<ul class="steps">${steps}</ul>` : ''}</div>`;
    if (m.error) h += `<div class="ans-error">${ico('warn')}<div><b>${esc(m.error)}</b>${m.offline ? `<p>${tr('You can keep browsing and searching. Here are the pages that best match your question:', 'La recherche reste disponible. Voici les pages les plus pertinentes.')}</p>` : ''}</div></div>`;
    if (m.content) h += `<div class="answer">${md(m.content, m)}</div>`;
    if (running && found.length) h += `<div class="prefound"><p class="small muted">${tr('Pages found so far — you can open them while the answer is written:', 'Vous pouvez déjà ouvrir les pages trouvées.')}</p>${srcCards(found.slice(0, 6), true)}</div>`;
    if (m.fallback) h += srcFilter(m.fallback, m.srcType, i) + srcCards(m.fallback, true, m.srcType);
    if (!running && m.content) {
      const cited = sourcesForFinish(m);
      if ((m.invalid || []).length) h += `<p class="small" style="color:var(--stop)">${tr('The model referred to sources that don’t exist', 'L’IA a cité des sources inexistantes')} (${esc(m.invalid.join(', '))})${tr('; those markers were removed.', '. Ces renvois ont été supprimés.')}</p>`;
      h += `<div class="legend small"><span><span class="lg-c">1</span> ${tr('linked to a page or video', 'renvoi à une page ou une vidéo')}</span><span><span class="lg-u">${tr('dotted', 'pointillés')}</span> ${tr('the model’s own wording, not linked to a source', 'formulation de l’IA sans source associée')}</span></div>`;
      if (cited.length) h += `<h3 class="srch">Sources (${cited.length})</h3>${srcFilter(cited, m.srcType, i)}${srcCards(cited, false, m.srcType)}`;
      else h += `<p class="notice small">${tr('This answer has no linked sources. Treat it as unverified.', 'Cette réponse ne cite aucune source. Son contenu reste à vérifier.')}</p>`;
      const other = (m.consulted || []).filter(s => s.kind !== 'place');
      if (other.length) h += `<details class="also"><summary>${tr('Also looked at', 'Autres sources consultées')} (${other.length}, ${tr('not used', 'non citées')})</summary>${srcCards(other.slice(0, 10), true)}</details>`;
      if ((m.steps || []).length) h += `<details class="also"><summary>${tr('How it searched', 'Détail de la recherche')} (${m.steps.length} ${tr('step', 'étape')}${m.steps.length === 1 ? '' : 's'}${m.latency ? `, ${esc(m.latency.total_s)}${tr('s', ' s')}` : ''})</summary><ul class="steps">${steps}</ul></details>`;
      h += `<div class="ans-actions"><button class="btn plain" data-act="copy" data-i="${i}">${tr('Copy', 'Copier')}</button><button class="btn plain" data-act="save" data-i="${i}">${ico('save')}${tr('Save answer', 'Enregistrer la réponse')}</button><button class="btn plain" data-act="export">${tr('Export chat', 'Exporter la discussion')}</button>${i === cur.messages.length - 1 ? `<button class="btn plain" data-act="retry">${tr('Ask again', 'Reposer la question')}</button>` : ''}</div>`;
    }
    return h;
  }
  function stepText(s) {
    // s.args is the model's own tool call, as it sent it: use only plain text and numbers from it, never convert anything else.
    const plain = v => typeof v === 'string' || typeof v === 'number' ? v : '';
    const raw = s.args && typeof s.args === 'object' ? s.args : {}, r = s.summary || {};
    const a = { query: plain(raw.query), kind: plain(raw.kind), doc_id: plain(raw.doc_id), page: plain(raw.page), pages: raw.pages, article: plain(raw.article) };
    if (globalThis.document?.documentElement?.lang === 'fr') {
      const search = '« ' + esc(a.query) + ' »', title = esc(r.title || a.doc_id || a.article);
      const n = r.count ?? '…', plural = r.count === 1 ? '' : 's';
      if (s.name === 'search_library') return `Recherche de ${search} — ${esc(n)} passage${plural}`;
      if (s.name === 'read_pages') {
        const pages = (Array.isArray(a.pages) ? a.pages : [a.pages]).map(plain).filter(p => p !== '');
        return r.error ? 'Document introuvable' : `Lecture de ${title}, page${pages.length > 1 ? 's' : ''} ${esc(pages.join(', '))}`;
      }
      if (s.name === 'view_page') return r.error ? 'Page inaccessible' : `Consultation de l’image de ${title}, page ${esc(a.page)}`;
      if (s.name === 'get_timed_transcript') return r.error ? 'Transcription indisponible' : `Lecture de la transcription de ${title}`;
      if (s.name === 'lookup_place') return `Recherche de ${search} sur la carte hors ligne`;
      if (s.name === 'search_encyclopedia') return `Recherche de ${search} dans les encyclopédies — ${esc(n)} article${plural}`;
      if (s.name === 'read_encyclopedia') return r.error ? 'Article introuvable' : `Lecture de l’article « ${title} »`;
      if (s.name === 'found') return `${esc(s.count)} passage${s.count === 1 ? '' : 's'} en rapport avec votre question`;
    }
    if (s.name === 'search_library') return `Searched “${esc(a.query || '')}”${a.kind && a.kind !== 'any' ? ' (' + esc(a.kind) + 's)' : ''} — ${r.count ?? '…'} passage${r.count === 1 ? '' : 's'}`;
    if (s.name === 'read_pages') {
      const pages = (Array.isArray(a.pages) ? a.pages : [a.pages]).filter(p => typeof p === 'number' || typeof p === 'string');
      return r.error ? 'Tried to read an unknown document' : `Read ${esc(r.title || a.doc_id)}, page${pages.length > 1 ? 's' : ''} ${esc(pages.join(', '))}`;
    }
    if (s.name === 'view_page') return r.error ? 'Couldn’t view that page' : `Looked at the picture of ${esc(r.title || '')}, page ${esc(a.page)}`;
    if (s.name === 'get_timed_transcript') return r.error ? `No transcript for ${esc(r.title || 'that video')}` : `Read the transcript of ${esc(r.title || '')}`;
    if (s.name === 'lookup_place') return `Looked up “${esc(a.query || '')}” on the offline map`;
    if (s.name === 'search_encyclopedia') return `Searched the encyclopedias for “${esc(a.query || '')}” — ${r.count ?? '…'} article${r.count === 1 ? '' : 's'}`;
    if (s.name === 'read_encyclopedia') return r.error ? 'Tried to read an unknown encyclopedia article' : `Read the encyclopedia article “${esc(r.title || a.article)}”`;
    if (s.name === 'found') return `Matched ${s.count} passage${s.count === 1 ? '' : 's'} for your question`;
    return esc(s.name);
  }
  function srcHref(s) {
    if (s.kind === 'place') return `#/map?lat=${s.lat}&lon=${s.lon}&z=16&pin=${encodeURIComponent(s.title || s.name || tr('Place from the answer', 'Lieu cité dans la réponse'))}`;
    if (s.kind === 'video') return `#/watch/${encodeURIComponent(s.doc_id)}?${s.t != null ? 't=' + Math.floor(s.t) + '&' : ''}from=${encodeURIComponent(here())}`;
    if (s.kind === 'zim' || s.zim) {
      // s.path is already percent-encoded (encyclopedias.ui_path), as on the Encyclopedias page. A row without one
      // gets each part of its key encoded here: article names can hold ?, % and ".
      const path = typeof s.path === 'string' && s.path ? s.path.replace(/^\/?zim\//, '')
        : String(s.zim || s.doc_id || '').replace(/^\/?zim\//, '').split('/').map(encodeURIComponent).join('/');
      return `#/wiki/${path}?from=${encodeURIComponent(here())}`;
    }
    return `#/read/${encodeURIComponent(s.doc_id)}?${s.page ? 'p=' + s.page + '&' : ''}from=${encodeURIComponent(here())}`;
  }
  // What a source is, for the filter above an answer's sources: a page (manuals, PDFs, saved pages), a video, an encyclopedia article or a place on the map.
  const SRC_TYPES = [['page', 'Pages', 'Pages'], ['video', 'Videos', 'Vidéos'], ['wiki', 'Encyclopedias', 'Encyclopédies'], ['place', 'Places', 'Lieux']];
  const srcType = s => s.kind === 'video' ? 'video' : s.kind === 'zim' || s.zim ? 'wiki' : s.kind === 'place' ? 'place' : 'page';
  function srcCards(list, compact, type) {
    const fr = globalThis.document?.documentElement?.lang === 'fr';
    return `<div class="srccards ${compact ? 'compact' : ''}">${list.map(s => {
      let pv;
      if (s.kind === 'video') pv = `<span class="pv v">${s.thumb ? `<img loading="lazy" alt="" src="${fileUrl(s.thumb)}">` : ''}<span class="pg">${s.t != null ? clock(s.t) : fr ? 'vidéo' : 'video'}</span></span>`;
      else if (s.kind === 'pdf' && s.page) pv = `<span class="pv"><img loading="lazy" alt="" src="/api/page/${encodeURIComponent(s.doc_id)}/${s.page}.png?w=300" onerror="this.remove()"><span class="pg">p. ${s.page}</span></span>`;
      else pv = `<span class="pv w">${ico(s.kind === 'zim' || s.zim ? 'wiki' : s.kind === 'place' ? 'pin' : 'page')}</span>`;
      const where = s.kind === 'video' ? (s.t != null ? (fr ? 'à ' : 'at ') + clock(s.t) : '') : s.page ? `page ${s.page}${s.pages ? (fr ? ' sur ' : ' of ') + s.pages : ''}` : '';
      return `<a class="srccard" href="${esc(srcHref(s))}" id="src-${esc(s.key || '')}" data-type="${srcType(s)}"${type && srcType(s) !== type ? ' hidden' : ''}>${pv}<span class="sc-body">${s.key ? `<span class="sc-key">${esc(s.key.replace(/^S/, ''))}</span>` : ''}<b>${esc(s.title)}</b>
        <small>${esc(s.publisher || '')}${s.year ? ' · ' + esc(s.year) : ''}${where ? ' · ' + where : ''}${s.trust ? ' · ' + esc(s.trust) : ''}</small>
        ${!compact && s.excerpt ? `<span class="sc-ex">“${esc(s.excerpt.slice(0, 220))}${s.excerpt.length > 220 ? '…' : ''}”</span>` : ''}
        ${s.image ? `<span class="sc-tag">${fr ? 'schéma consulté' : 'diagram viewed'}</span>` : ''}</span></a>`;
    }).join('')}</div>`;
  }
  // Buttons that show one type of source at a time, with how many of each. Only when the sources are of two types or more.
  function srcFilter(list, type, i) {
    const n = {}; for (const s of list) n[srcType(s)] = (n[srcType(s)] || 0) + 1;
    const types = SRC_TYPES.filter(([t]) => n[t]);
    if (types.length < 2) return '';
    const fr = globalThis.document?.documentElement?.lang === 'fr';
    const on = type || '';
    const btn = (t, label, count) => `<button type="button" class="chip" data-type="${t}" aria-pressed="${t === on ? 'true' : 'false'}">${label} <small>${count}</small></button>`;
    return `<div class="srcfilter" role="group" aria-label="${fr ? 'Afficher les sources par type' : 'Show sources by type'}"${i != null ? ` data-i="${i}"` : ''}>${btn('', fr ? 'Toutes' : 'All', list.length)}${types.map(([t, en, label]) => btn(t, fr ? label : en, n[t])).join('')}</div>`;
  }
  // Show only the cards of one type (or all of them, for ''), in the cards that follow this filter.
  function showType(filter, type) {
    $$('button', filter).forEach(b => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
    const cards = filter.nextElementSibling;
    if (cards) $$('.srccard', cards).forEach(c => { c.hidden = !!type && c.dataset.type !== type });
    const m = cur && cur.messages[+filter.dataset.i];
    if (m) m.srcType = type;
  }

  /* markdown-lite with citation chips; sentences without a citation are marked as the model's own wording */
  function md(text, m) {
    const fr = globalThis.document?.documentElement?.lang === 'fr';
    const unlinked = fr ? 'Sans source associée' : 'Not linked to a source';
    // Recognise both languages even when a saved conversation is reopened in another language.
    const warnings = [
      ['reasoning', /(?:my )?own reasoning(?: \(not from the library\))?|raisonnement de l['’]ia(?: \(hors bibliothèque\))?|à partir de ses connaissances/i,
        'The model’s own reasoning — not from the library', 'Raisonnement de l’IA — hors bibliothèque'],
      ['missing', /not found in the library|absent de la bibliothèque|hors bibliothèque/i,
        'Not found in the library', 'Absent de la bibliothèque'],
      ['disagree', /sources disagree|(?:les )?sources divergent/i,
        'Sources disagree', 'Les sources divergent'],
    ];
    const keys = new Set((m.cited || m.sources || []).map(s => s.key));
    const cite = k => keys.has(k) || !m.cited ? `<a class="cite" href="#src-${k}" data-key="${k}" title="Source ${k}">${k.replace(/^S/, '')}</a>` : '';
    const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/(^|\W)\*(?!\s)(.+?)\*(?=\W|$)/g, '$1<em>$2</em>')
      .replace(/\[([SM]\d+)\]/g, (_, k) => cite(k));
    const lines = text.replace(/\r/g, '').split('\n');
    let out = '', list = null, section = 'main', table = null, before = '';
    const close = () => { if (list) { out += `</${list}>`; list = null } };
    // A table the model copied from a source. It counts as cited when a key is in it or in the line just before it, as the instructions ask.
    // Cells split on bare pipes only: "\|" is a pipe inside a cell.
    const cells = r => {
      const s = r.replace(/^\|/, '').replace(/(?<!\\)\|$/, ''), c = [];
      let cur = '';
      for (let i = 0; i < s.length; i++) {
        if (s[i] === '\\' && s[i + 1] === '|') { cur += '|'; i++ } else if (s[i] === '|') { c.push(cur.trim()); cur = '' } else cur += s[i];
      }
      c.push(cur.trim());
      return c;
    };
    const SEP = /^\|?(\s*:?-{2,}:?\s*\|)*\s*:?-{2,}:?\s*\|?$/;
    const flush = () => {
      if (!table) return;
      const head = table.length > 1 && SEP.test(table[1]) ? cells(table[0]) : null, rows = table.slice(head ? 2 : 0).filter(r => !SEP.test(r)).map(cells);
      const cited = section !== 'main' || m.running || /\[[SM]\d+\]/.test(table.join(' ') + ' ' + before);
      const no = cited ? '' : ` title="${unlinked}"`, width = head ? head.length : (rows[0] || []).length;
      // A row with more or fewer cells than the header would put numbers under the wrong heading, so show the lines as written.
      if (rows.some(r => r.length !== width)) out += `<p class="ans-raw${cited ? '' : ' uncited'}"${no}>${table.map(inline).join('<br>')}</p>`;
      else out += `<div class="ans-table${cited ? '' : ' uncited'}"${no}><table>${head ? `<thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join('')}</tr></thead>` : ''}<tbody>${rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
      table = null; before = '';  // a key before one table says nothing about the next
    };
    const mark = raw => {  // wrap sentences that carry no citation (main sections only)
      if (section !== 'main' || m.running) return inline(raw);
      return raw.split(/(?<=[.!?])\s+(?=[A-Z(“"])/).map(sn => /\[[SM]\d+\]/.test(sn) || sn.replace(/\*|_/g, '').trim().length < 28 || /:$/.test(sn.trim()) ? inline(sn) : `<span class="uncited" title="${unlinked}">${inline(sn)}</span>`).join(' ');
    };
    for (let ln of lines) {
      const t = ln.trim();
      if (/^\|.*\|$/.test(t)) { close(); (table = table || []).push(t); continue }
      flush();
      if (!t) { close(); before = ''; continue }
      before = t;
      const head = /^#{1,4}\s+(.*)$/.exec(t) || /^\*\*([^*]+:)\*\*$/.exec(t) || /^\*\*([^*]+)\*\*:?$/.exec(t);
      const hText = head ? head[1] : '';
      const warning = warnings.find(([, pattern]) => pattern.test(t));
      if (warning || head) {
        close();
        if (section !== 'main') out += '</div>';
        section = warning ? warning[0] : 'main';
        if (warning) {
          const [, pattern, en, translated] = warning;
          out += `<div class="sec-${section}"><h4>${fr ? translated : en}</h4>`;
          const title = t.replace(/^[#*\s]*/, ''), match = pattern.exec(title);
          const rest = match.index === 0 ? title.slice(match[0].length).replace(/^[:*\s]*/, '') : t;
          if (rest) out += `<p>${inline(rest)}</p>`;
          continue;
        }
        out += `<h4>${inline(hText.replace(/:$/, ''))}</h4>`; continue;
      }
      const ul = /^[-*•]\s+(.*)$/.exec(t), ol = /^(\d+)[.)]\s+(.*)$/.exec(t);
      if (ul || ol) {
        const want = ul ? 'ul' : 'ol';
        if (list !== want) { close(); out += `<${want}>`; list = want }
        out += `<li>${mark(ul ? ul[1] : ol[2])}</li>`; continue;
      }
      close(); out += `<p>${mark(t)}</p>`;
    }
    flush(); close();
    if (section !== 'main') out += '</div>';
    return out;
  }

  function wire(el) {
    $$('[data-act]', el).forEach(b => b.onclick = () => {
      const i = +b.dataset.i, m = cur.messages[i];
      if (b.dataset.act === 'copy') { navigator.clipboard?.writeText(plain(m)).then(() => toast(tr('Copied', 'Copié')), () => toast(tr('Couldn’t copy', 'Copie impossible'))) }
      if (b.dataset.act === 'save') {
        const q = cur.messages[i - 1]?.content || cur.title;
        toggleSave({ key: `a:${cur.id}:${i}`, title: tr('Answer: ', 'Réponse — ') + q.slice(0, 80), href: '#/ask/' + cur.id, sub: `${(m.cited || []).length} sources · ${new Date().toLocaleDateString()}` }, null);
      }
      if (b.dataset.act === 'export') exportChat(cur);
      if (b.dataset.act === 'retry') { const q = cur.messages[cur.messages.length - 2]?.content; cur.messages.splice(-2, 2); send(q) }
    });
    $$('.srcfilter button', el).forEach(b => b.onclick = () => { showType(b.parentNode, b.dataset.type); persist() });
    // citation chips scroll to their card instead of changing the route; a card the filter hides comes back with all the others
    $$('a.cite', el).forEach(a => a.onclick = e => { e.preventDefault(); const c = $('#src-' + a.dataset.key, el.closest('.msg') || el); if (c && c.hidden) { const f = c.parentNode.previousElementSibling; if (f && f.matches('.srcfilter')) { showType(f, ''); persist() } } if (c) { c.scrollIntoView({ block: 'center', behavior: 'smooth' }); c.classList.add('flash'); setTimeout(() => c.classList.remove('flash'), 1200) } });
    $$('.srcfilter', el).forEach(f => { const type = (cur && cur.messages[+f.dataset.i] && cur.messages[+f.dataset.i].srcType) || ''; if (type) showType(f, type) });
  }
  function plain(m) {
    const map = Object.fromEntries((m.cited || []).map(s => [s.key, s]));
    let t = m.content.replace(/\[([SM]\d+)\]/g, (_, k) => map[k] ? `[${k.replace(/^S/, '')}]` : '');
    if ((m.cited || []).length) t += '\n\nSources:\n' + m.cited.map(s => `[${s.key.replace(/^S/, '')}] ${s.title} — ${s.publisher || ''}${s.year ? ', ' + s.year : ''}${s.page ? ', page ' + s.page : ''}${s.t != null ? tr(', at ', ', à ') + clock(s.t) : ''}  ${location.origin}/${srcHref(s).replace(/&?from=[^&]*/, '')}`).join('\n');
    return t;
  }
  function exportChat(c) {
    const date = new Date().toLocaleString(french() ? 'fr-FR' : undefined);
    let md = `# ${c.title}\n\n` + tr(
      `Exported from Lastbook (offline library) on ${date}.\nAnswers were written by a local AI model from the library's documents. Check the linked pages; get trained help for anything serious.\n`,
      `Exporté de Lastbook (bibliothèque hors ligne) le ${date}.\nL’IA locale a rédigé ces réponses à partir des documents de la bibliothèque. Vérifiez les pages citées et demandez une aide qualifiée en cas de problème grave.\n`);
    for (const m of c.messages) md += m.role === 'user' ? `\n## Question\n\n${m.content}\n` : `\n## ${tr('Answer', 'Réponse')}\n\n${m.content ? plain(m) : tr('(no answer: ', '(sans réponse — ') + (m.error || tr('stopped', 'arrêt')) + ')'}\n`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown' }));
    a.download = `survival-chat-${new Date().toISOString().slice(0, 10)}.md`;
    document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove() }, 500);
    toast(tr('Saved as a file on this device', 'Fichier enregistré sur cet appareil.'));
  }
  // Earlier answers' [S#] keys only mean something inside their own turn; give the model readable references instead.
  function history_(c) {
    return c.messages.filter(m => m.content).map(m => {
      if (m.role !== 'assistant') return { role: m.role, content: m.content };
      const map = Object.fromEntries((m.cited || []).map(s => [s.key, s]));
      return { role: 'assistant', content: m.content.replace(/\[([SM]\d+)\]/g, (_, k) => map[k] ? `(${map[k].title}${map[k].page ? ', p. ' + map[k].page : ''}${map[k].t != null ? ', ' + clock(map[k].t) : ''})` : '') };
    });
  }

  /* -------------------------------------------------------------- send --- */
  async function send(text) {
    text = (text || '').trim();
    if (!text) return;
    if (!cur) {
      cur = { id: newId(), title: text.slice(0, 70), created: Date.now(), updated: Date.now(), messages: [], about: aboutCtx ? aboutCtx.about : null, aboutInfo: aboutCtx };
      chats.unshift(cur);
      history.replaceState(null, '', '#/ask/' + cur.id);
    }
    const c = cur;
    c.messages.push({ role: 'user', content: text });
    const m = { role: 'assistant', content: '', state: 'thinking', steps: [], sources: [], running: true };
    c.messages.push(m);
    c.updated = Date.now(); persist();
    const ta = $('#chatIn'); if (ta) { ta.value = ''; autosize() }
    renderSide(); renderCtx(); renderLog(); setBusy(true); scrollEnd(true);
    const idx = c.messages.length - 1, ctl = new AbortController();
    live[c.id] = { running: true, abort: () => ctl.abort() };
    // The view follows the end of the answer (see follow) until the reader moves it. Each redraw first reads where the
    // page is now: moved up from where it was left, the reader went back to read; moved down, it keeps following only
    // while the answer's end is still in view. A wheel or a key upward stops it at once, before the page has moved.
    let stick = true, left = null;
    const sc = document.scrollingElement;
    sc.style.overflowAnchor = 'none';   // so the browser does not move the page itself as the answer grows
    const up = e => { if (e.type === 'wheel' ? e.deltaY < 0 : /^(ArrowUp|PageUp|Home)$/.test(e.key) && !(e.target.closest && e.target.closest('textarea,input,select,[contenteditable]'))) stick = false };
    const seen = ['wheel', 'keydown'];
    seen.forEach(t => addEventListener(t, up, { passive: true }));
    const look = () => {
      const y = scrollY, shorter = y < left && y >= sc.scrollHeight - innerHeight - 1;   // the page got shorter, not the reader
      if (left != null && y !== left && !shorter) stick = y > left && following(idx);
      left = y;
      return stick ? answerEnd(idx) : null;
    };
    // what is above the answer can get shorter (the progress goes away when it is done): the answer's end stays where it was
    const keep = was => {
      if (stick) { const b = answerEnd(idx); if (was != null && b != null && b < was) scrollBy(0, b - was); follow(idx) }
      left = scrollY;
    };
    const redraw = throttle(() => { if (cur === c) { const was = look(); updateBot(idx); keep(was) } }, 80);
    try {
      const st = await getStatus();
      if (!st.online) throw Object.assign(new Error('offline'), { offline: true, why: st.local ? localLine(st.local)[1] : st.server && tr(`The model server at ${st.server.address} is not answering. Check that it is running.`, `Le serveur du modèle à l’adresse ${st.server.address} ne répond pas. Vérifiez qu’il est en marche.`) });
      const r = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ messages: history_(c).slice(0, -1).concat([{ role: 'user', content: text }]), about: c.about, lang: tr('en', 'fr') }), signal: ctl.signal });
      if (!r.ok || !r.body) throw new Error(tr('The server refused the question (', 'Le serveur a refusé la question (') + r.status + ').');
      const rd = r.body.getReader(), dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let k;
        while ((k = buf.indexOf('\n\n')) >= 0) {
          const chunk = buf.slice(0, k); buf = buf.slice(k + 2);
          if (!chunk.startsWith('data:')) continue;
          let ev; try { ev = JSON.parse(chunk.slice(5)) } catch { continue }
          onEvent(m, ev);
          redraw();
        }
      }
      if (m.running && !m.content && !m.error) m.error = tr('The answer stopped unexpectedly.', 'La réponse s’est interrompue de façon inattendue.');
      if (m.offline && !m.fallback) await fallback(m, text);   // the model went away: the matching pages, before the answer is saved and drawn
    } catch (e) {
      if (e.name === 'AbortError') { m.stopped = true; if (!m.content) m.error = tr('Stopped.', 'Réponse arrêtée.') }
      else if (e.offline || /model_unavailable/.test(e.message)) { m.offline = true; m.error = e.why || tr('The local assistant model isn’t running right now.', 'Le modèle de l’assistant local est arrêté.'); await fallback(m, text) }
      else m.error = e instanceof TypeError ? tr('The connection was lost before the answer finished.', 'La connexion a été interrompue pendant la réponse.') : e.message || tr('Something went wrong.', 'Une erreur s’est produite.');   // the browser's own words ("network error") say nothing to the person
    }
    seen.forEach(t => removeEventListener(t, up, { passive: true }));
    m.running = false; delete m.state;
    if (m.stopped && m.content) m.content += tr('\n\n(Stopped.)', '\n\n(Réponse arrêtée.)');
    // Stopped or cut off by an error, the `done` event never arrives, so `cited` would be empty and the finished view
    // would say the answer is unverified. Keep the sources already received.
    if (m.content && m.cited == null && (m.sources || []).length) m.cited = m.sources;
    live[c.id].running = false;
    if (!Object.values(live).some(l => l.running)) sc.style.overflowAnchor = '';   // another chat's answer may still be written
    c.updated = Date.now(); persist();
    if (cur === c) { const was = look(); updateBot(idx); setBusy(false); keep(was); const t = $('#chatIn'); if (t && matchMedia('(hover:hover)').matches) t.focus({ preventScroll: true }) }
  }
  function onEvent(m, ev) {
    if (ev.type === 'state') { m.state = ev.state; m.pct = ev.pct }
    else if (ev.type === 'found') m.steps.push({ name: 'found', count: ev.count });
    else if (ev.type === 'tool') { if (ev.phase === 'start') m.steps.push({ name: ev.name, args: ev.args }); else { const s = [...m.steps].reverse().find(x => x.name === ev.name && !x.summary); if (s) s.summary = ev.summary } m.state = 'searching' }
    else if (ev.type === 'sources') m.sources = ev.sources;
    else if (ev.type === 'delta') m.content += ev.text;
    else if (ev.type === 'reset') m.content = '';
    else if (ev.type === 'done') { m.content = ev.answer; m.cited = ev.sources; m.consulted = ev.consulted; m.invalid = ev.invalid; m.latency = ev.latency; m.content = m.content.replace(/\[([SM]\d+)\]/g, (x, k) => (ev.invalid || []).includes(k) ? '' : x) }
    else if (ev.type === 'error') {
      if (ev.error === 'model_unavailable') { m.offline = true; m.error = tr(ev.text, 'Le modèle de l’assistant local ne répond pas.') }
      else {
        m.error = tr(ev.text, ev.error === 'empty' ? 'L’IA n’a pas produit de réponse.' : 'Une erreur a interrompu la réponse de l’assistant.');
        if (ev.sources) m.fallback = ev.sources.slice(0, 8);
      }
    }
    else if (ev.type === 'stopped') m.stopped = true;
  }
  async function fallback(m, q) {
    // the server reads the first 200 characters only, and a whole long question would make the address too long to send
    try { const d = await api('/api/retrieve?q=' + encodeURIComponent([...q].slice(0, 200).join('')) + '&k=8'); m.fallback = d.results.map((r, i) => ({ ...r, key: '' })); if (!m.fallback.length) m.error += tr(' The library search also found nothing for this question.', ' La recherche dans la bibliothèque n’a donné aucun résultat.') }
    catch { m.fallback = []; m.error += tr(' The library search did not work either.', ' La recherche dans la bibliothèque a également échoué.') }
  }
  function stop() { if (cur && live[cur.id]) live[cur.id].abort() }
  function setBusy(on) {
    const b = $('#sendBtn'); if (!b) return;
    b.innerHTML = on ? '<span class="stopsq"></span>' : ico('up');
    b.setAttribute('aria-label', on ? tr('Stop the answer', 'Arrêter la réponse') : tr('Send', 'Envoyer'));
    b.classList.toggle('stop', on);
  }
  // While an answer is written, the view follows the end of the answer, not the end of the page: the sources come after
  // the answer, and following the page's end scrolled the answer out of view once they were drawn.
  function viewBottom() { const c = $('.composer'), t = c ? c.getBoundingClientRect().top : innerHeight; return t > 0 && t < innerHeight ? t : innerHeight }
  function answerEnd(i) { const el = $('#m' + i); if (!el) return null; return ($('.answer', el) || $('.working', el) || el).getBoundingClientRect().bottom }
  // the answer's end is in view, or just below the question box
  function following(i) { const b = answerEnd(i); return b != null && b > 0 && b < viewBottom() + 40 }
  function follow(i) { const b = answerEnd(i), v = viewBottom(); if (b != null && b > v) scrollTo(0, scrollY + b - v + 8) }
  function scrollEnd(force) {
    const near = innerHeight + scrollY > document.body.scrollHeight - 260;
    if (force || near) requestAnimationFrame(() => scrollTo(0, document.body.scrollHeight));
  }
  function throttle(f, ms) { let t = 0, p = null; return () => { const n = Date.now(); if (n - t > ms) { t = n; f() } else { clearTimeout(p); p = setTimeout(() => { t = Date.now(); f() }, ms) } } }

  return { page, count };
})();
