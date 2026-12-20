<!-- BEGIN:orchestratr -->
## Orchestratr: shared project coordination

content-automator is built by several people and agents at once. Orchestratr keeps the work from colliding. Use its MCP tools (server `orchestratr`) or the `orx` CLI:

- At the start of every session, call `get_project_context`.
- Never edit files outside a claimed task. Claim one with `claim_task` (or ask the human which one). Work in the task's worktree, on its `orx/...` branch.
- Before editing a path outside your lease, call `declare_files` with that path or glob.
- Call `check_conflicts` before each batch of commits and before finishing. If it reports an overlap or conflict, read who else is working there and adapt; resolve conflicts on your branch, never on `main`.
- When you change a shared interface (module exports, RemoteEvent or RemoteFunction names, a database schema, an API route), call `record_contract_change`.
- Use `log_progress` for a one-line status the team can see.
- Finish with `request_merge`. Never commit or push to `main` directly.
<!-- END:orchestratr -->
