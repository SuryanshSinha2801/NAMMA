// The video check off the main thread: one small preview frame in, one sample out; the full report at STOP.
importScripts('quality.js');
let extractor = new self.NQ.Extractor();
let samples = [];
self.onmessage = (e) => {
  const m = e.data;
  if (m.type === 'reset') { extractor = new self.NQ.Extractor(); samples = []; return; }
  if (m.type === 'frame') {
    const s = extractor.add(m.t, m.luma, m.w, m.h, m.turn, m.el, m.steps);
    samples.push(s);
    self.postMessage({ type: 'sample', luma: s.luma, sharp: s.sharp, t: m.now });
    return;
  }
  if (m.type === 'score') {
    const report = self.NQ.score(samples, m.locked, m.lockNote || '');
    self.postMessage({ type: 'report', report, words: self.NQ.words(report), rows: samples.map(self.NQ.sampleJson), columns: self.NQ.COLUMNS });
  }
};
