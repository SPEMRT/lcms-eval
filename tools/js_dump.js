// Python/JS eşdeğerlik kontrolü için: web/core.js ile seriyi değerlendirip JSON yazar.
// Kullanım: node tools/js_dump.js <metot.csv> <txt...>   (ortam: TYPES=cal,qc,...  REFMODE=spike_mean)
const path = require("path"), fs = require("fs");
const C = require(path.join(__dirname, "..", "web", "core.js"));
const m = C.loadMethod(fs.readFileSync(process.argv[2], "utf8"));
const srs = process.argv.slice(3).map((f) => C.evaluateSample(C.readLabSolutions(fs.readFileSync(f, "utf8"), path.basename(f)), m, C.DEFAULT_SETTINGS));
if (process.env.TYPES) process.env.TYPES.split(",").forEach((t, i) => { if (srs[i] && t) srs[i].sampleType = t; });
const st = Object.assign({}, C.DEFAULT_SETTINGS, process.env.REFMODE ? { ratio_reference_mode: process.env.REFMODE } : {});
srs.forEach((sr) => { if (sr.sampleType === "qc") sr.spikeConc = 0.05; });
if (process.env.OVERRIDE) { const tg = m.analytes.find((a) => !C.isIstd(a)); srs.forEach((sr) => { if (sr.sampleType === "cal" && sr.calConc) sr.concByAnalyte = { [tg.name]: 0.7 * sr.calConc }; }); }
C.refreshBatch(srs, st);
console.log(JSON.stringify(srs.map((sr) => ({ t: sr.sampleType, res: sr.results.map((r) => ({
  a: r.analyte.name,
  q: r.quant && [r.quant.area, r.quant.rt, r.quant.start, r.quant.end, r.quant.height, r.quant.tailing, r.qual ? r.qual.area : null],
  ratio: C.ratio(r), d: C.ionDecision(r), conc: r.conc, acc: r.calAccuracy, rec: r.recovery,
  cv: r.curve && [r.curve.a1, r.curve.a0, r.curve.r2, r.curve.n], st: C.status(r), fl: r.flags.map((x) => x.code).sort() })) }))));
