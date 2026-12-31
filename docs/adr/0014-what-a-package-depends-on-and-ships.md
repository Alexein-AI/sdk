# 14. A package brings one dependency or none, and runs wherever its users do

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The clients go into other people's applications, where each dependency can conflict with one that is already there.
The same TypeScript code runs in Node.js, at the edge and in browsers, and these do not have the same globals. A
person may also import the client and an integration together and compare their classes.

## Decision

The Python client needs only `httpx`, and the TypeScript client and the n8n node need nothing. A framework is imported
only by the module that is for it, and tests and examples stay out of the source distributions. The TypeScript package
gives ESM and CommonJS with types and keeps the client in a chunk that every entry shares, so an error class is the
same class everywhere. Environment variables and the User- Agent are used only where the platform has them. The n8n
node is written as code, because a declarative node cannot send many items as one request or follow pages.

## Where it applies

### `integrations/livekit/pyproject.toml`

- `[tool.uv.sources]`: In this repository the client is the one beside it, so a change to both is tested together; a build from PyPI meets the dependency above from PyPI.
- `[tool.hatch.build.targets.sdist]`: The source distribution holds what the wheel is built from and the pages a user reads: no tests, e2e runs, examples, lock file or CONTRIBUTING.md. pyproject.toml and PKG-INFO are always added.

### `integrations/n8n/nodes/Alexein/Alexein.node.ts`

- `export class Alexein implements INodeType {`: Programmatic rather than declarative: Add sends every input item for one app user as one request of up to 500 items, Search builds a context string from the whole answer, and Return All follows `next` from page to page. None maps onto one declarative request per item.

### `integrations/n8n/test/names.test.mjs`

- `for (const word of ['passage', 'record', 'tree', 'lineage', 'end user', 'tw' + 'in']) {`: The old product name is spelt in two, so a grep of this package for it finds nothing.

### `python/pyproject.toml`

- `dependencies = ["httpx>=0.27,<1"]`: httpx alone: sync and async over one pool, timeouts and a mock transport for tests.
- `[project.optional-dependencies]`: The integrations' frameworks, each only for the module that needs it: `import alexein` never imports one.
- `[tool.hatch.build.targets.sdist]`: The sdist holds what a customer needs: the package, its README, CHANGELOG and LICENSE. Hatchling always adds pyproject.toml and .gitignore.

### `python/src/alexein/_http.py`

- `_INTEGRATION = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")`: What `integration=` may add to the User-Agent: one short token, so the request log can count requests by where they came from (`alexein-python/0.3.0 langgraph`).

### `typescript/src/settings.ts`

- `export function environment(name: string): string | undefined {`: A variable from `process.env`, where there is one: edge runtimes and browsers have none.

### `typescript/src/transport.ts`

- `const SETS_USER_AGENT = typeof (globalThis as { document?: unknown }).document === "undefi`: Browsers refuse a User-Agent set by a page; everywhere else it is the caller's to set.

### `typescript/tsup.config.ts`

- `export default defineConfig({`: ESM and CommonJS, each with its types, so `import` and `require` both work, for the client and each integration. `splitting` puts the client in a chunk the entries share, in both formats, so `@alexein/sdk` and `@alexein/sdk/langgraph` hand out the same classes (`instanceof` holds across them). The frameworks are peer dependencies, never bundled. No source maps: they would carry the whole TypeScript source into the package, and the output is not minified, so a stack trace reads as it is.
