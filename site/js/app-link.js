// The Android recorder (app/android, "NAMMA Capture") on the website: what it does and where to get it.
//
// The address below is the GitHub page of the app's latest build (android-app.yml, version 1.0.23, 15 Dec 2026; GitHub keeps the file
// until 15 Mar 2027). After a new build: open github.com/RazyAnas/NAMMA > Actions > android app > the newest run, and put its address here.
// A link that ends in .apk is better (one tap, no GitHub account): set it as APK_URL in the site's Space (Settings > Variables, no
// new deploy needed) and the buttons and the note change by themselves. Only https addresses are used; none: "coming soon".
import { h, icon, extLink, safeUrl } from './ui.js';
import { hf } from './api/hf.js';

const APK_URL = 'https://github.com/RazyAnas/NAMMA/actions/runs/49536019809#artifacts';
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
