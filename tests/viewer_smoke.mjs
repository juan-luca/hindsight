// Smoke test for the live page's engine path, without a browser:
//   node tests/viewer_smoke.mjs <dir of an unpacked @relate/relate-wasm>
// Loads graph/graph.json into Relate-WASM exactly as viewer/index.html does and
// runs every question the page offers. Exits 1 on the first failure.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const pkg = process.argv[2];
if (!pkg) { console.error('usage: node tests/viewer_smoke.mjs <relate-wasm package dir>'); process.exit(2); }

const wasm = await import(pathToFileURL(path.join(pkg, 'relate.js')).href);
wasm.initSync({ module: fs.readFileSync(path.join(pkg, 'relate_bg.wasm')) });
const { loadGraph, run, QUESTIONS } = await import(pathToFileURL(path.join(root, 'viewer/relate-load.js')).href);

const g = JSON.parse(fs.readFileSync(path.join(root, 'graph/graph.json'), 'utf8'));
const db = new wasm.RelateDb();
const t0 = Date.now();
const loaded = loadGraph(db, g);
const nodes = run(db, 'MATCH (n) RETURN count(n) AS n').rows[0].n;
const rels = run(db, 'MATCH ()-[r]->() RETURN count(r) AS n').rows[0].n;
console.log(`loaded ${nodes} nodes, ${rels} relationships in ${Date.now() - t0} ms`);
let failed = nodes !== loaded.nodes || rels !== loaded.relationships;

const first = (label, key) => run(db, `MATCH (t:ToolCall)-[:${label === 'File' ? 'WROTE' : 'COMMITTED'}]->(x:${label}) RETURN x.${key} AS v LIMIT 1`).rows[0].v;
const params = { path: first('File', 'path'), sha: first('Commit', 'sha').slice(0, 7), q: 'token github' };
for (const q of QUESTIONS) {
  try {
    const out = run(db, q.cypher, q.param ? { [q.param.name]: params[q.param.name] } : null);
    console.log(`${out.rows.length ? 'ok  ' : 'EMPTY'} ${q.key}: ${out.rows.length} rows`);
    if (!out.rows.length) failed = true;
  } catch (err) {
    console.log(`FAIL ${q.key}: ${err.message}`);
    failed = true;
  }
}
process.exit(failed ? 1 : 0);
