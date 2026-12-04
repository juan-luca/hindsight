// Full-text search over what the human asked and what the agent answered,
// joined to what came out of each conversation: the files it wrote and the
// commits it shipped. The index lives in the same store as the graph.
CALL db.index.fulltext.queryNodes('prompt_text', 'token github')
YIELD node AS p, score
MATCH (p)-[:IN_SESSION]->(s:Session)
OPTIONAL MATCH (p)-[:TRIGGERED]->(:ToolCall)-[:WROTE]->(f:File)
OPTIONAL MATCH (p)-[:TRIGGERED]->(:ToolCall)-[:COMMITTED]->(c:Commit)
RETURN round(score * 100) / 100 AS score,
       substring(s.id, 0, 8) AS session,
       substring(p.text, 0, 90) AS asked,
       count(DISTINCT f) AS files_written,
       collect(DISTINCT substring(c.sha, 0, 7))[..4] AS commits
ORDER BY score DESC
LIMIT 5;
