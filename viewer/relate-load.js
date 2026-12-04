// Loads the committed Relate snapshot (graph/graph.json) into an in-memory
// Relate database running as WebAssembly, and holds the questions the live
// page asks it. Shared by viewer/index.html and tests/viewer_smoke.mjs.
//
// Every node keeps its snapshot id in `_nid`, so a query result can be mapped
// back to the node drawn on screen.

export const RELATE_WASM = 'https://cdn.jsdelivr.net/npm/@relate/relate-wasm@1.0.1/relate.js';

const BATCH = 250;

export function run(db, query, params) {
  const out = JSON.parse(db.execute(query, params ? JSON.stringify(params) : null));
  if (out.error) throw new Error(out.error);
  return out;
}

export function loadGraph(db, g) {
  const labelOf = new Map();
  const byLabel = {};
  for (const n of g.nodes) {
    const label = n.labels[0];
    labelOf.set(n.id, label);
    (byLabel[label] = byLabel[label] || []).push(n);
  }
  for (const [label, nodes] of Object.entries(byLabel)) {
    for (let i = 0; i < nodes.length; i += BATCH) {
      const rows = nodes.slice(i, i + BATCH).map(n => {
        const p = Object.assign({}, n.properties);
        const e = p.embedding || null;
        delete p.embedding;
        return { nid: n.id, p, e };
      });
      const dim = rows[0].e ? rows[0].e.length : 0;
      run(db,
        'UNWIND $rows AS r CREATE (n:`' + label + '`) SET n = r.p, n._nid = r.nid' +
        (dim ? ', n.embedding = vector(r.e, ' + dim + ', FLOAT32)' : ''),
        { rows });
    }
    run(db, 'CREATE INDEX IF NOT EXISTS FOR (n:`' + label + '`) ON (n._nid)');
  }

  const groups = {};
  for (const r of g.relationships) {
    const key = r.type + '|' + labelOf.get(r.start_node) + '|' + labelOf.get(r.end_node);
    (groups[key] = groups[key] || []).push(r);
  }
  for (const [key, rels] of Object.entries(groups)) {
    const [type, from, to] = key.split('|');
    for (let i = 0; i < rels.length; i += BATCH) {
      const rows = rels.slice(i, i + BATCH)
        .map(r => ({ s: r.start_node, e: r.end_node, p: r.properties || {} }));
      run(db,
        'UNWIND $rows AS r MATCH (a:`' + from + '` {_nid: r.s}), (b:`' + to + '` {_nid: r.e}) ' +
        'CREATE (a)-[x:`' + type + '`]->(b) SET x = r.p',
        { rows });
    }
  }

  for (const index of g.indexes || []) {
    const label = index.labels[0];
    if (index.type === 'FULLTEXT') {
      // The snapshot spells it "text,answer#FULLTEXT#prompt_text".
      const props = String(index.properties[0]).split('#')[0].split(',');
      run(db,
        'CREATE FULLTEXT INDEX ' + index.name + ' IF NOT EXISTS FOR (n:`' + label + '`) ON EACH [' +
        props.map(p => 'n.`' + p + '`').join(', ') + ']');
      continue;
    }
    if (index.type !== 'VECTOR') continue;
    const sample = (byLabel[label] || []).find(n => n.properties.embedding);
    if (!sample) continue;
    run(db,
      'CREATE VECTOR INDEX ' + index.name + ' IF NOT EXISTS FOR (n:`' + label + '`) ON (n.embedding) ' +
      'OPTIONS {indexConfig: {`vector.dimensions`: ' + sample.properties.embedding.length +
      ", `vector.similarity_function`: 'cosine'}}");
  }
  return { nodes: g.nodes.length, relationships: g.relationships.length };
}

// Columns whose name starts with "_" carry snapshot node ids: the page hides
// them from the table and lights those nodes up in the drawing.
export const QUESTIONS = [
  {
    key: 'why',
    title: 'Why does this file exist?',
    hint: 'git blame says who. The graph walks back to the prompt.',
    param: { name: 'path', from: 'files' },
    cypher:
`MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->(f:File {path: $path})
MATCH (t)-[:IN_SESSION]->(s:Session)
OPTIONAL MATCH (c:Commit)-[:CHANGED]->(f)
RETURN substring(s.id, 0, 8) AS session, substring(t.ts, 0, 16) AS at, t.tool AS tool,
       substring(p.text, 0, 160) AS because,
       collect(DISTINCT substring(c.sha, 0, 7))[..4] AS commits,
       p._nid AS _p, t._nid AS _t, f._nid AS _f, collect(DISTINCT c._nid) AS _c
ORDER BY at`,
  },
  {
    key: 'commit',
    title: 'Which conversation made this commit?',
    hint: 'The commit is linked to the exact tool call that ran git commit.',
    param: { name: 'sha', from: 'commits' },
    cypher:
`MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:COMMITTED]->(c:Commit)
WHERE c.sha STARTS WITH $sha
MATCH (t)-[:IN_SESSION]->(s:Session)
RETURN substring(s.id, 0, 8) AS session, substring(t.ts, 0, 16) AS at, c.message AS commit,
       substring(p.text, 0, 160) AS asked,
       substring(t.command, 0, 90) AS tool_call,
       p._nid AS _p, t._nid AS _t, c._nid AS _c, s._nid AS _s`,
  },
  {
    key: 'cost',
    title: 'What did each file cost?',
    hint: "Tokens from the agent's own transcripts, priced in dollars.",
    cypher:
`MATCH (s:Session)-[r:SPENT]->(f:File)
RETURN f.path AS file, sum(r.tokens_out) AS out_tokens,
       round(sum(r.usd) * 100) / 100 AS usd_estimate,
       count(DISTINCT s) AS sessions, f._nid AS _f
ORDER BY usd_estimate DESC LIMIT 12`,
  },
  {
    key: 'seen',
    title: 'Have we seen this error before?',
    hint: 'Vector search over stored embeddings, inside the same graph; past errors that were fixed come first. No model, no key.',
    cypher:
`MATCH (e:Episode)
CALL db.index.vector.queryNodes('episode_embedding', 5, e.embedding)
YIELD node AS before, score
WITH e, before, score
WHERE before.ts < e.ts AND score >= 0.7
OPTIONAL MATCH (before)-[:FIXED_BY]->(fix:ToolCall)
WITH e, before, score, fix,
     CASE WHEN coalesce(fix.command, before.fix_detail, '') = '' THEN 2
          WHEN substring(before.id, 0, 8) = substring(e.id, 0, 8) THEN 1
          ELSE 0 END AS useful
RETURN substring(e.signature, 0, 70) AS error_now,
       substring(before.id, 0, 8) AS seen_in_session,
       round(score * 100) / 100 AS score,
       substring(coalesce(fix.command, before.fix_detail), 0, 70) AS what_fixed_it,
       e._nid AS _e, before._nid AS _b, fix._nid AS _x
ORDER BY useful, score DESC LIMIT 12`,
  },
  {
    key: 'secret',
    title: 'The token that never got committed',
    hint: 'A real GitHub token was pasted mid-session. This is what reached the repo.',
    cypher:
`MATCH (p:Prompt)-[:IN_SESSION]->(s:Session)
WHERE p.text CONTAINS '[REDACTED'
RETURN substring(s.id, 0, 8) AS session, substring(p.ts, 0, 16) AS at,
       substring(p.text, 0, 220) AS what_was_recorded, p._nid AS _p, s._nid AS _s`,
  },
  {
    key: 'search',
    title: 'Search the conversations',
    hint: 'Full-text search over what was asked and answered, joined to what came out of it.',
    param: { name: 'q', from: 'text', initial: 'token github' },
    cypher:
`CALL db.index.fulltext.queryNodes('prompt_text', $q)
YIELD node AS p, score
MATCH (p)-[:IN_SESSION]->(s:Session)
OPTIONAL MATCH (p)-[:TRIGGERED]->(:ToolCall)-[:WROTE]->(f:File)
OPTIONAL MATCH (p)-[:TRIGGERED]->(:ToolCall)-[:COMMITTED]->(c:Commit)
RETURN round(score * 100) / 100 AS score, substring(s.id, 0, 8) AS session,
       substring(p.text, 0, 160) AS asked, count(DISTINCT f) AS files_written,
       collect(DISTINCT substring(c.sha, 0, 7))[..4] AS commits,
       p._nid AS _p, collect(DISTINCT f._nid) AS _f, collect(DISTINCT c._nid) AS _c
ORDER BY score DESC LIMIT 6`,
  },
  {
    key: 'link',
    title: 'How is this file tied to the recorder?',
    hint: 'The shortest path from a file to the recorder (hindsight/record.py) through prompts, calls, sessions and commits.',
    param: { name: 'path', from: 'files' },
    cypher:
`MATCH (a:File {path: $path}), (b:File {path: 'hindsight/record.py'})
WHERE a <> b
MATCH p = shortestPath((a)-[:WROTE|TRIGGERED|COMMITTED|CHANGED|IN_SESSION*..8]-(b))
RETURN length(p) AS hops,
       [n IN nodes(p) | coalesce(n.path, substring(n.sha, 0, 7), n.tool, substring(n.text, 0, 60), substring(n.id, 0, 8))] AS through,
       [r IN relationships(p) | type(r)] AS edges,
       [n IN nodes(p) | n._nid] AS _n`,
  },
  {
    key: 'loop',
    title: 'When did the agent ask its own past?',
    hint: 'Every MCP self-query is recorded too: the question and the Cypher it sent.',
    cypher:
`MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:IN_SESSION]->(s:Session)
WHERE t.tool STARTS WITH 'mcp__hindsight__'
RETURN substring(s.id, 0, 8) AS session, substring(t.ts, 0, 16) AS at,
       substring(p.text, 0, 90) AS human_asked,
       substring(t.command, 0, 110) AS cypher_the_agent_sent,
       p._nid AS _p, t._nid AS _t
ORDER BY at`,
  },
];
