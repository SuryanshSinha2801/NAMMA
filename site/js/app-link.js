// The Android recorder (app/android, "NAMMA Capture") on the website: what it does and where to get it.
//
// TO PUT THE DOWNLOAD ONLINE, do one of these:
//   1. on huggingface.co open the site's Space > Settings > Variables and add APK_URL = https://... (no new deploy needed), or
//   2. paste the address between the quotes below and deploy the site.
// Until then the button says that the download is coming. Only https addresses are used. The APK itself is built by
// .github/workflows/android-app.yml and lies in a private dataset, so it first has to be put somewhere public.
import { h, icon, extLink, safeUrl } from './ui.js';
import { hf } from './api/hf.js';

const APK_URL = '';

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
  return url ? extLink(url, { class: cls }, icon('phone', 20), 'Download the app')
    : h('span', { class: `${cls} btn--soon`, 'aria-disabled': 'true' }, icon('phone', 20), 'Download coming soon');
}
