// Why do these two files travel together? The shortest path between them
// through the recorded history: prompts, tool calls, sessions and commits.
MATCH (a:File {path: 'hindsight/record.py'}), (b:File {path: 'README.md'})
MATCH p = shortestPath((a)-[:WROTE|TRIGGERED|COMMITTED|CHANGED|IN_SESSION*..8]-(b))
RETURN length(p) AS hops,
       [n IN nodes(p) | coalesce(n.path, substring(n.sha, 0, 7), n.tool, substring(n.text, 0, 60), substring(n.id, 0, 8))] AS through,
       [r IN relationships(p) | type(r)] AS edges;
