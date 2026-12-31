# 26. A release is rehearsed on private registries before it is published

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A published version cannot be replaced. The commands in the documentation, such as `npx @alexein/cli`, take a package
from a public registry, so they cannot be tried for a new version until it is there. A test that runs in a developer's
own shell can also use that person's keys and spend money.

## Decision

Private npm and PyPI registries run on the developer's own computer, and the packages are built and published to them.
Alexein's packages are taken only from there, so a package with the same name on a public registry is never picked up
by mistake. The steps get no key, address or registry from the shell, and the caches for these packages are cleared at
each publish. Dependencies by path are replaced with versions, as in the real release. The checks send a User-Agent of
their own, because the API refuses the default one of a standard library.

## Where it applies

### `scripts/release-rehearsal/docker-compose.yml`

- `name: alexein-rehearsal`: A private npm registry and a private PyPI, on this machine only, to publish Alexein's packages to before they are published for real - so the docs' own commands (uvx alexein-cli ..., npx @alexein/cli ...) can be followed word for word. Nothing here talks to npmjs.org or pypi.org on our packages' behalf: they are published here and only here. Everything else is fetched from the real registries as usual. docker compose up -d start docker compose down -v stop, and forget everything published
- `command: ["run", "-p", "8080", "-P", ".", "-a", ".", "--overwrite", "/data/packages"]`: -P . -a . : no password to upload or read; it listens on 127.0.0.1 only.

### `scripts/release-rehearsal/env.sh`

- `here="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"`: Source this in ONE terminal to use the rehearsal's registries there and nowhere else: source scripts/release-rehearsal/env.sh npx and uvx then fetch Alexein's packages (@alexein/*, alexein, alexein-cli, alexein-livekit) from this machine, and everything else from npmjs.org and pypi.org as usual. Its caches are its own, under .cache/ here, so nothing it downloads lingers in your usual ones. Do not put this in a shell profile. Close the terminal to undo it.
- `export UV_INDEX="rehearsal=http://localhost:8070/simple/"`: uv: our index first, and a package it has (alexein, alexein-cli, alexein-livekit) is taken only from there.

### `scripts/release-rehearsal/publish.sh`

- `set -euo pipefail`: Build the packages from this repository and publish them to the rehearsal's registries - and only there: every publish names its registry, and no real credentials are used or needed. scripts/release-rehearsal/publish.sh npm: @alexein/sdk (typescript/) and @alexein/cli (integrations/cli-js/). PyPI: alexein (python/), alexein-cli (integrations/cli-python/) and alexein-livekit (integrations/livekit/). Publishing again replaces what is there (both registries overwrite a version), so a rerun takes the tree's state.
- `staged="$work/cli-js"`: The tree depends on the client by path, for development; what is published depends on it by version, as the release does.
- `py_publish() { uv publish --publish-url "$pypi_upload" --username rehearsal --password reh`: --- PyPI: wheels and sdists, uploaded with uv. A path in [tool.uv.sources] is for development only: the built metadata names `alexein` by version. --------------------------------------------
- `UV_CACHE_DIR="$here/.cache/uv" uv cache clean alexein alexein-cli alexein-livekit >/dev/nu`: uvx, uv and npx keep what they fetched by version, and a version published again is the same version: forget ours, so the next rehearsal (or env.sh terminal) takes what was just published.

### `scripts/release-rehearsal/rehearse.py`

- `for name in list(self.env):`: Nothing of this shell's reaches the steps: no key or address of Alexein's, no registry, no virtual environment, and no model provider's key, so a stand-in can never be bypassed into a real, paid call.
- `named = re.search(r"from ([\w.]+) import MemoryContext", step.output)`: Where it went is uv's layout's to decide (`uv init` makes a src/ package since 0.12): the module is the one the printed wiring imports.
- `headers = {"User-Agent": "alexein-release-rehearsal"}`: A User-Agent of its own: api.alexein.ai refuses urllib's default with a 403, as it would any client that does not say what it is.

### `scripts/release-rehearsal/verdaccio.yaml`

- `storage: /verdaccio/storage`: The rehearsal's npm registry. Our packages (the @alexein scope) live here and nowhere else - never fetched from npmjs.org, so a package of the same name published there by anyone cannot be picked up by mistake. Every other package is fetched from npmjs.org and cached.
