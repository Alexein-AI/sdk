# 5. `connect` wires Codex with the plugins' own script and skill

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

When `connect` was written there was no Alexein plugin for Codex, so `connect` had to give it what a plugin carries.
Codex now has one, and a person may have it already. Codex allows a session-end hook at most 3 seconds and needs a name in
a skill file that Claude Code takes from the folder.

## Decision

`@alexein/cli connect` puts the plugins' hooks script and memory skill in the person's home folder, where they stay
after `npx` has cleaned its cache, and uses the script as the local memory server, so one sign-in serves both. Where the
Alexein plugin is there, `connect` adds nothing beside it, because each reply would be saved twice. A Codex with only part
of this, from an older version or a run that stopped, is finished or taken out. A key is not written into Codex's
settings.

## Where it applies

### `integrations/cli-js/hooks/alexein_hooks.mjs`

- `function host(id, name, options = {}) {`: One agent. `promptContext`: its prompt hook can add context to the model's input; where it cannot (Cursor, Copilot), the first search's results go with the next tool result instead. `lines`: its session start prints how Alexein is used; where it does not, an always-on rule in the plugin carries the lines (Cursor, Antigravity). `data`: the variables naming the plugin's data directory, first set wins. `client`: what the console's sign-in calls this agent (C1); none, no browser sign-in. `editContext`: where what memory holds about a file goes before its first edit - "pre" with the edit's own result (Claude Code's PreToolUse; OpenCode's plugin holds the edit back once with it instead), "post" with the result of the edit (Cursor, Copilot: their before-tool hooks cannot add context), "next" at the next model call (Antigravity's PreInvocation). `askCatch`: a reply can be sent back without the agent taking it as the person's words; Cursor submits it as their next message, which would be saved as theirs, so ALEXEIN_ASK_CATCH is ignored there. `commands`: what its own commands for this script's begin with (`/alexein:` of `/alexein:status`); without them, the script is named as a shell runs it. `away`: its person talks to it from elsewhere, so no browser is opened where it runs (`nearby`).
- `async function lookup(cfg, query, label = "recall") {`: One free search (not checked against the question, the API's default, so `answerable` comes back null), inside RECALL_BUDGET all told; null when it fails or is late, which is logged as `label` and never shown. The agent is never held past the budget.

### `integrations/cli-js/src/connect.ts`

- `export const hooksScript = (host: Host) =>`: Where `connect` keeps it for the agents it wires without a plugin: a place that outlives npx's.
- `const skillText = () =>`: The shipped skill with the `name` Codex needs (the plugin names it by its folder).
- `const CODEX_EVENTS: [string, string, string | undefined, number][] = [`: Event, action, matcher, and the seconds Codex gives the hook: SessionEnd allows at most 3, so its send is handed off at once (as the plugins' SessionEnd does, in 2).
- `interface CodexHas {`: What Codex holds of Alexein, read the same way by alexein-cli (Python): the Alexein AI plugin, whose server `codex mcp list` names `alexein-ai`; the `alexein` server `connect` adds; and the hooks this CLI adds beside it.
- `plugin: /^\s*(?:\S*[:@/])?alexein-ai(\s|$)/m.test(listed),`: Named `alexein-ai`, maybe after the plugin's own prefix; not `alexein-ai-dev`, a server of the person's own.
- `present: (host) => {`: The plugin, or both the server and the hooks: a Codex with one alone (connect 0.5.0's server, alexein-cli's, or a run cut short) is finished by `connect`, which replaces the server with the hooks script's own.
- `if (o.url && !host.env.ALEXEIN_API_URL)`: The hooks reach Alexein where the script is told to: with another server address, there too.
- `keyDocs: '${DOCS}/codex#with-a-personal-key-for-scripts-and-ci',`: Without a key: Alexein's hooks, and the memory tools as the hooks script's own server, so one sign-in serves both. With one: nothing, as a key goes in Codex's settings by hand.

### `integrations/cli-js/test/connect.test.ts`

- `expect(written.hooks.SessionEnd[0].hooks[0].timeout).toBe(2);`: Codex allows SessionEnd at most 3 seconds.

### `integrations/cli-python/src/alexein_cli/connect.py`

- `plugin=re.search(r"^\s*(?:\S*[:@/])?alexein-ai(\s|$)", listed, re.MULTILINE) is not None,`: Named `alexein-ai`, maybe after the plugin's own prefix; not `alexein-ai-dev`, a server of the person's own.
- `present=lambda host: (has := codex_has(host)).plugin or has.server,`: The plugin, or the server: `@alexein/cli`'s hooks alone (its run cut short, or its server taken out) are taken out by `--remove`.
