// The Android recorder (app/android, "NAMMA Capture") on the website: what it does and where to get it.
//
// The address below is the APK of the GitHub release app-v1.0.23 (the signed build of 15 Dec 2026, android-app.yml run 49536019809): one tap,
// no GitHub account. For a newer build: make a new release with its APK, then put the new address here and deploy the site, or set it
// as APK_URL in the site's Space (Settings > Variables, no deploy). Making a tag also starts the workflow namma-pano-exp.yml, which stops
// by itself. A link to an Actions page works too: the button and the steps then say what to do there. Only https; none: "coming soon".
import { h, icon, extLink, safeUrl } from './ui.js';
import { hf } from './api/hf.js';

const APK_URL = 'https://github.com/RazyAnas/NAMMA/releases/download/app-v1.0.23/namma-capture-1.0.23.apk';
const onGitHub = (url) => /^https:\/\/github\.com\/[^?#]*\/actions\//.test(url || '');

export function apkUrl() {
  return safeUrl(String(hf.variables().APK_URL || '').trim()) || safeUrl(APK_URL);
}

export const APP_DOES = [
  ['It locks the picture', 'Exposure, colour and focus stay the same for the whole video.'],
  ['It talks you through it', 'Lap by lap: along the walls, the floor, the ceiling, the furniture.'],
  ['It checks the video', 'Right after you stop, it says whether the take is good enough.'],
];

/** The download button, or, as long as there is no address, its place. */
export function appButton(cls = 'btn btn--primary') {
  const url = apkUrl();
  if (url && /\.apk$/i.test(url.split(/[?#]/)[0])) return h('a', { class: cls, href: url, rel: 'noopener noreferrer' }, icon('phone', 20), 'Download the app');   // a file: the page stays, no empty tab
  return url ? extLink(url, { class: cls }, icon('phone', 20), onGitHub(url) ? 'Get the app on GitHub' : 'Download the app')
    : h('span', { class: `${cls} btn--soon`, 'aria-disabled': 'true' }, icon('phone', 20), 'Download coming soon');
}

/** How to get from that button to an app on the phone. */
export function appSteps() {
  const url = apkUrl();
  if (!url) return null;
  const last = 'Open it on your phone and allow the installation. The app is called namma-latest.';
  return onGitHub(url) ? ['Sign in to GitHub (free). It asks for that before a download.', 'Under "Artifacts", press namma-capture-apk.', 'Unzip it: inside is capture-release.apk.', last] : [last];
}
