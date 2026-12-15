// What the recorder says: the Android app's namma.core.Guide, word for word (from docs/CAPTURE_GUIDE.md),
// with only the checklist line about the lens and shutter changed to what an iPhone web app can do.
export const checklist = [
  'Clean the camera lens (a smudge makes every frame soft)',
  'Hold the phone sideways (landscape), slightly angled, and keep it steady',
  'Lights on, all of them, and keep them the same until the end; no sun moving in through windows',
  'Doors as you want them shown; nobody walks through while you film',
  'Plain walls: tape up a poster or put a chair or plant near them',
  'Start at the entrance. One video per floor, never cut it',
  'The app picks the widest lens and 4K, and locks what this iPhone lets a web app lock',
];

export const LOCK = 'Point at the brightest wall and tap LOCK: exposure, colour and focus stay fixed for the whole video';

export const passes = [
  { title: 'Lap 1: along the walls', say: 'Lap one. Walk along the walls, about one metre away, looking straight ahead.',
    tip: 'About 1 m from the walls, phone at chest height, looking straight ahead' },
  { title: 'Lap 2: the other way', say: 'Lap two. The same lap the other way round.',
    tip: 'Same lap, the other direction. Show big furniture from both sides' },
  { title: 'Loops around furniture', say: 'Now walk a loop around the bed, the table and other big things, so each is seen from all sides.',
    tip: "Walk around each big piece (spiral), don't stand and turn" },
  { title: 'Corner to corner', say: 'Now cross the room corner to corner, both diagonals.',
    tip: 'Cross along both diagonals, slowly' },
  { title: 'Next room or stop', say: 'Walk through the doorway slowly, a little past where the tour should end. Tap next room, or stop if this was the last one.',
    tip: 'Doorways: slowly through the middle, once in and once out; go a bit beyond the edge' },
];

export const rules = [
  "Walk, don't pan: zoom with your feet",
  'Turn slowly: 3 seconds for a quarter turn',
  'Aim at eye level, keep the floor out of the picture',
  'Move smoothly; sharp frames beat more frames',
  'Mirrors: pass them sideways',
];
