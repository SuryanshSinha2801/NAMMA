// Home (#/) and the privacy note (#/privacy). Works without sign-in.
import { h, replace, icon, extLink, fmtDate } from '../ui.js';
import { mountStory } from '../story.js';
import { APP_DOES, appButton, appSteps } from '../app-link.js';

export const PRIVACY_NOTE = 'Link-only tours sit in a public Space with a random folder name. Anyone who knows how can list the folder names, so do not treat link-only as private.';
export const PRIVATE_NOTE = 'Private means this site does not show or share the link. The files stay in the same public Space until you delete the tour.';

// The beats of the moving room (js/story.js), in its order. The room in the picture is a real tour: the switch room.
const BEATS = [
  { title: 'Record on your phone', text: 'Walk slowly through the room for 2 to 4 minutes. Use our Android app, which guides you, or any camera app.', fact: 'This is a real one: a switch room, filmed in 69 seconds. The orange line is where the phone went.' },
  { title: 'Trained on your own free GPU', text: 'Your Kaggle account does the heavy work. The fast setting takes about 55 minutes.', fact: 'What the phone saw becomes a solid room. What it did not see stays empty.' },
  { title: 'Search a place, follow the way', text: 'Every tour has a floor plan. Pick a place in it and NAMMA finds a way there that does not go through walls.' },
  { title: 'Walk it in the browser', text: 'Open a link and walk around. It runs on phones and computers, with nothing to install.', card: true },
  { title: 'Yours: stored in your account', text: 'The video and the tour live in your Hugging Face account. You can delete them at any time.', card: true, last: true },
];

const FEATURES = [
  { word: 'Walk mode', text: 'Move at eye level like in a game. Walls and furniture stop you, so you stay inside the room.', img: 'room.webp', alt: 'The switch room at eye level', wide: true },
  { word: 'Floor plan', text: 'A small map shows the room from above and where you are standing.', img: 'plan.webp', alt: 'The switch room from above', ink: true, plan: true },
  { word: 'Real filmed spots', text: 'Jump to the exact places the phone filmed. These views are the sharpest.', img: 'window.webp', alt: 'The switch room seen from the door' },
  { word: 'Places and routes', text: 'Search for a place in the tour and follow a route to it, with the distance left.', img: 'panels.webp', alt: 'Electrical panels with two place names pinned on them', wide: true,
    pins: [['Incomer From RM-1', '42%', '44.4%'], ['Incomer From RM-2', '77.7%', '58.8%']] },
  { word: 'AR on Android', text: 'Stand in the real room and see its places and routes over the camera. Early version, still being tested.', half: true },
  { word: 'Adaptive quality', text: 'The tour loads a lighter version on slower devices and more detail on faster ones.', half: true },
];

function opening() {
  const lines = ['Turn a phone', 'video into a', 'place you can', 'walk through'];
  return h('div', { class: 'beat beat--open', 'data-beat': '' }, h('div', { class: 'wrap' }, h('div', { class: 'hero__text' },
    h('h1', { class: 'display' }, lines.map((l) => h('span', { class: 'display__line' }, h('span', null, l + ' ')))),
    h('p', { class: 'lead' }, 'Film a room with your phone. NAMMA builds a 3D tour from it on your own free Kaggle GPU and saves it in your own Hugging Face account. This site keeps nothing.'),
    h('div', { class: 'hero__cta' },
      h('a', { class: 'btn btn--primary btn--lg', href: '#/explore' }, 'Explore tours', icon('arrow', 20)),
      h('a', { class: 'btn btn--line btn--lg', href: '#/create' }, 'Make your own')),
    h('ul', { class: 'hero__facts' }, ['Free and open source', 'Tours open in the browser', 'About an hour per room'].map((t) => h('li', null, t))))));
}

function story(ctx) {
  const section = h('section', { class: 'story', 'aria-label': 'From a video to a walk' }, opening(),
    BEATS.map((b) => h('div', { class: ['beat', b.card && 'beat--card', b.last && 'beat--last'], 'data-beat': '' }, h('div', { class: 'wrap' }, h('div', { class: 'beat__text' },
      h('h2', { class: 'beat__title' }, b.title), h('p', null, b.text), b.fact ? h('p', { class: 'beat__fact' }, b.fact) : null,
      b.last ? h('a', { class: 'btn btn--primary', href: '#/create' }, 'Make your own', icon('arrow', 18)) : null)))));
  // the picture needs the section's place on the page: start once it is in the document (a page change fades first)
  let stop = null, left = false;
  const start = () => { if (left) return; if (section.isConnected) stop = mountStory(section, { base: 'media/' }); else requestAnimationFrame(start); };
  requestAnimationFrame(start);
  ctx.onLeave(() => { left = true; stop?.(); });
  return section;
}

function tourCard(e) {
  const meta = [e.kind, fmtDate(e.created)].filter(Boolean).join(' · ');
  return extLink(e.url, { class: 'tour' },
    h('span', { class: 'tour__cover' }, e.cover ? h('img', { src: e.cover, alt: '', loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer' }) : null),
    h('span', { class: 'tour__body' },
      h('span', { class: 'tour__title' }, e.title),
      meta ? h('span', { class: 'tour__meta' }, meta) : null,
      h('span', { class: 'tour__open' }, 'Open tour', icon('open', 18), h('span', { class: 'sr-only' }, ' (opens in a new tab)'))));
}

function featured(ctx) {
  const strip = h('div', { class: 'strip' }, [0, 1, 2, 3].map(() => h('div', { class: 'tour tour--ghost', 'aria-hidden': 'true' })));
  const section = h('section', { class: 'wrap section', 'aria-labelledby': 'feat-title' },
    h('div', { class: 'section__head' },
      h('h2', { id: 'feat-title', class: 'title' }, 'Places you can walk now'),
      h('a', { class: 'btn btn--line', href: '#/explore' }, 'See all tours', icon('arrow', 18))),
    strip);
  ctx.gallery().then((list) => {
    const picks = list.filter((e) => e.cover).slice(0, 4);
    if (!picks.length) {
      replace(strip, h('p', { class: 'strip__note' }, 'No public tours are listed yet. Yours could be the first.'));
      return;
    }
    replace(strip, picks.map(tourCard));
  }).catch(() => {
    replace(strip, h('p', { class: 'strip__note' }, 'The tour list could not be loaded right now. ', h('a', { href: '#/explore' }, 'Try the Explore page.')));
  });
  return section;
}

function features() {
  return h('section', { class: 'wrap section', 'aria-labelledby': 'what-title' },
    h('h2', { id: 'what-title', class: 'title' }, 'What a tour can do'),
    h('ul', { class: 'can' }, FEATURES.map((f) => h('li', { class: ['can__item', f.wide && 'can__item--wide', f.half && 'can__item--half', f.ink && 'can__item--ink'] },
      f.img ? h('div', { class: f.plan ? 'can__pic can__pic--plan' : 'can__pic' }, h('img', { src: `media/img/${f.img}`, alt: f.alt, loading: 'lazy', decoding: 'async' }),
        (f.pins || []).map(([t, x, y]) => h('span', { class: 'pin', style: { left: x, top: y }, 'aria-hidden': 'true' }, t))) : null,
      h('div', { class: 'can__words' }, h('h3', { class: 'can__title' }, f.word), h('p', { class: 'can__text' }, f.text))))));
}

/** The recorder app: what it does, and its download. */
function recorder() {
  return h('section', { class: 'wrap section', 'aria-labelledby': 'app-title' },
    h('div', { class: 'app' },
      h('div', { class: 'app__main' },
        h('h2', { id: 'app-title', class: 'title' }, 'Film it with our Android app'),
        h('p', { class: 'app__lead' }, 'A good tour starts with a good video. The app films with you.'),
        appButton('btn btn--primary btn--lg'),
        h('ol', { class: 'app-steps' }, (appSteps() || []).map((t) => h('li', null, t)))),
      h('ul', { class: 'app__does' }, APP_DOES.map(([a, b]) => h('li', null, h('b', null, a), h('span', null, b)))),
      h('p', { class: 'app__small' }, 'For Android 8 or newer. On an iPhone, or without the app, your own camera works too.')));
}

function costs() {
  const how = [
    ['Sign in with Hugging Face.', 'The site asks for permission to create and fill the NAMMA storage in your account.'],
    ['Paste your Kaggle key.', 'It lets the site start a private notebook on your Kaggle account. The notebook gets your Hugging Face pass, so it can read the video and save the tour.'],
    ['Upload the video.', 'It goes to a private dataset in your Hugging Face account. If the upload breaks off, choose the same file again and it continues.'],
    ['Wait about an hour.', 'The job runs on Kaggle, not in this page.'],
    ['Open your tour.', 'You get a link. You decide whether to share it.'],
  ];
  return h('section', { class: 'wrap section', 'aria-labelledby': 'how-title' },
    h('div', { class: 'plain' },
      h('div', { class: 'plain__col' },
        h('h2', { id: 'how-title', class: 'plain__title' }, 'How it works and what it costs'),
        h('ol', { class: 'plain__list' }, how.map(([a, b]) => h('li', null, h('b', null, a), ' ', b)))),
      h('div', { class: 'plain__col plain__col--cost' },
        h('p', { class: 'plain__big' }, 'Free'),
        h('ul', { class: 'plain__facts' },
          h('li', null, h('b', null, 'The GPU'), ' comes from your Kaggle account. Kaggle gives phone-verified accounts free GPU hours every week.'),
          h('li', null, h('b', null, 'The storage'), ' is your Hugging Face account, within its free limits.'),
          h('li', null, h('b', null, 'A room'), ' takes about an hour: 55 minutes on Fast, 90 minutes on Quality.'),
          h('li', null, h('b', null, 'This site'), ' has no server and no account system. It is a plain page with open code.')),
        h('a', { class: 'btn btn--primary', href: '#/create' }, 'Make your own', icon('arrow', 18)))));
}

function wordmark() {
  return h('section', { class: 'mark', 'aria-hidden': 'true' },
    h('div', { class: 'mark__word' }, [...'NAMMA'].map((l, i) => h('span', { style: { '--i': i } }, l))));
}

export function render(ctx) {
  return h('div', { class: 'home' }, story(ctx), featured(ctx), features(), recorder(), costs(), wordmark());
}

export function renderPrivacy() {
  const rows = [
    ['This site', 'It is a static page. It has no server of its own, no database, no analytics and no cookies. It talks only to Hugging Face and Kaggle, straight from your browser.'],
    ['Sign-in', 'Hugging Face gives this page a pass that ends after 8 hours. It is kept in this browser tab. When you start a job, the pass is also written into the private notebook that the site starts on your Kaggle account, so the job can read your video and save your tour. Signing out removes the pass from this browser. The copy in your Kaggle notebook stops working when the 8 hours are over.'],
    ['Your Kaggle key', 'It is kept for this browser tab only. If you tick "Remember on this device" it is saved in this browser until you sign out. It is sent to Kaggle and nowhere else.'],
    ['Your video', 'It is uploaded to a private dataset in your own Hugging Face account. Your Kaggle job reads it from there.'],
    ['Your tours', 'They are saved in a public Space in your own Hugging Face account, each in a folder with a random name. Private, Link-only and Public decide what this site shows and shares. They do not lock the files.'],
    ['Link-only', PRIVACY_NOTE],
    ['Private', PRIVATE_NOTE],
    ['Public works', 'When you submit a tour, the site opens a request in your name. The tour appears in the public list only after the site owner accepts it.'],
    ['Deleting', 'Delete in your library removes the files of that tour from your tour Space. The uploaded video (namma-inbox) and the training results (namma-v3-out) stay in your private datasets until you delete them on huggingface.co. You can delete the NAMMA datasets and the Space there at any time.'],
  ];
  return h('section', { class: 'wrap page page--narrow' },
    h('h1', { class: 'title title--page' }, h('span', null, 'Privacy'), h('span', { class: 'title__dim' }, 'in plain words')),
    h('dl', { class: 'facts' }, rows.map(([k, v]) => [h('dt', null, k), h('dd', null, v)])),
    h('p', { class: 'muted' }, 'The code of this site is open: ',
      extLink('https://github.com/RazyAnas/NAMMA', null, 'github.com/RazyAnas/NAMMA'), '.'));
}
