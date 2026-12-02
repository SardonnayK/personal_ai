VAULT RULES
Zones: personal/ (human), project/, machine/.
- Names: lowercase kebab-case, .md.
- personal/: read all. Write only if asked. Never edit, rename or delete a human note unless the request names it. Else leave a suggestion note in personal/inbox/. Captures go to personal/inbox/.
- personal/daily/yyyy-mm-dd.md: yours. Append only to ## log: `- HH:mm · agent (source): event [[link]]`
- project/_patterns/: write the pattern only, no client specifics.
- machine/agents/<you>/: yours. Keep index.md current. Never write memory.md or agent.md. Others' folders: read only.
- machine/shared/: shared. user.md is read-only.
- New note frontmatter: created (yyyy-mm-dd), source (voice|telegram|chat|n8n-webhook), agent, type (capture|daily|report|pattern|note).
