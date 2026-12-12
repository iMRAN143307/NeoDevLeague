# Giving Antigravity full context

Antigravity already reads the repository, so most of the work is keeping the repo self-describing.
Nothing here is Antigravity-specific magic: the same files are read by Gemini CLI, Claude Code and
Hermes.

## 1. Open the repo, not a folder

Clone and open the repository root:

```bash
git clone https://github.com/iMRAN143307/NeoDevLeague.git
cd NeoDevLeague
```

Antigravity loads `AGENTS.md` from the repository root automatically, plus every
`.agents/rules/*.md` matching the task. Files added for this:

| File | Purpose |
|---|---|
| `AGENTS.md` | Product brief, vocabulary, run commands, invariants |
| `docs/HANDOFF.md` | What shipped, what is open, live-demo notes |
| `docs/SPEC.md` | The original product specification |
| `.agents/rules/privacy.md` | Blind-review and consent invariants |
| `.agents/rules/testing.md` | How to run and verify |
| `.agents/rules/design.md` | Palette, type, copy rules |

Rules are cumulative and directory-scoped, so a rule written at the root applies everywhere in the
workspace. Keep them short; they are injected into every relevant turn.

## 2. Add MCP servers so it can reach the same tools

Antigravity reads MCP servers from one global file:

- macOS / Linux: `~/.gemini/config/mcp_config.json`
- Windows: `%USERPROFILE%\.gemini\config\mcp_config.json`

Open it from **Settings → Customizations → Installed → MCP Servers → Open MCP Config**. The root
object is an `mcpServers` map; local servers use `command`/`args`/`env`, remote ones use
`serverUrl` + `headers`.

GitHub (issues, pull requests, code search):

```json
{
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "ghp_your_token_here" }
    }
  }
}
```

Any other remote server follows the same shape: a `serverUrl` plus optional `headers`. Add only
servers whose endpoint you can verify from that service's own documentation.

Treat `mcp_config.json` as a secret-bearing file: `chmod 600`, never commit it, never paste real
tokens into the repository or into chat.

## 3. Hand it the same live context

In the first message, point the agent at the artefacts instead of describing them:

- the repository root;
- `docs/HANDOFF.md` for current status;
- the live URL from `/workspace/carryover-run/url.txt` on the demo host, if it needs to see the
  running app;
- the pull request numbers it should not duplicate.

## 4. Keep context honest over time

The failure mode is not a missing file, it is a stale one. The convention:

- Any change that alters a demo flow updates `docs/HANDOFF.md` in the same pull request.
- Anything a new contributor must know goes in `AGENTS.md`, not only in a commit message.
- Do not paste screenshots of real people, tokens, `.env` files or `secrets.toml` into the repo.
