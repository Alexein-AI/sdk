# 1. Packages are published from a tag, with no stored token

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A token kept for publishing can leak and be used to publish a false package. PyPI and npm can trust a named workflow in
this repository instead. n8n requires a provenance statement for a community node that it verifies. npm's trusted
publishing needs npm 11.5.1 or later, which Node 22 does not bring.

## Decision

Each package has a workflow that runs on a tag with that package's own prefix and publishes through trusted publishing.
A tag must match the version in the package. The clients are released before the packages that depend on them, and a
release stops when it would depend on a client from a local folder. The lock file is checked as well as the version,
because an install can leave a local folder in it. A manual run publishes nothing to the main registries.

## Where it applies

### `.github/workflows/cli-js-release.yml`

- `name: cli-js-release`: Publishes @alexein/cli (integrations/cli-js/) to npm when a tag like cli-js-v0.3.0 is pushed, with provenance, through npm's trusted publisher (npm package settings, repository Alexein-AI/sdk, workflow cli-js-release.yml, environment npm). That needs npm 11.5.1 or later, hence lts/*. Release @alexein/sdk (typescript-v*) first and depend on it by version: `prepublishOnly` refuses a `file:` dependency. A manual run (workflow_dispatch) checks and packs, and publishes nothing.
- `- name: '@alexein/sdk comes from npm, by version'`: Both: package.json asks for a version, and the lockfile - which `npm ci` follows exactly - resolves it from the registry. `npm install` after changing package.json keeps a lock entry that still satisfies the range, so the folder could stay pinned (cli-js-v0.3.0's first run).

### `.github/workflows/cli-python-release.yml`

- `name: cli-python-release`: Publishes alexein-cli (integrations/cli-python/) to PyPI when a tag like cli-python-v0.3.0 is pushed, through PyPI trusted publishing: no token is stored anywhere. Before the first release, on pypi.org add a pending publisher for project `alexein-cli`, owner `Alexein-AI`, repository `sdk`, workflow `cli-python-release.yml`, environment `pypi`. A manual run (workflow_dispatch) publishes to TestPyPI instead. Release `alexein` (python-v*) first: the wheel built here is installed from PyPI alone before it is published, so a release whose `alexein` is not out yet stops here.

### `.github/workflows/livekit-release.yml`

- `name: livekit-release`: Publishes alexein-livekit (integrations/livekit/) to PyPI when a tag like livekit-v0.3.0 is pushed, through PyPI trusted publishing: no token is stored anywhere. Before the first release, on pypi.org add a pending publisher for project `alexein-livekit`, owner `Alexein-AI`, repository `sdk`, workflow `livekit-release.yml`, environment `pypi`. A manual run (workflow_dispatch) publishes to TestPyPI instead. Release `alexein` (python-v*) first: the wheel built here is installed from PyPI alone before it is published, so a release whose `alexein` is not out yet stops here.

### `.github/workflows/n8n-publish.yml`

- `name: n8n publish`: Publishes integrations/n8n to npm as @alexein/n8n-nodes-alexein, with a provenance statement, which n8n requires of every community node it verifies (from 1 May 2026). Runs on a tag n8n-v<version>, such as n8n-v0.3.0, that matches integrations/n8n/package.json. One-time setup, on npmjs.com, for package @alexein/n8n-nodes-alexein: Settings > Trusted Publishers > GitHub Actions, owner Alexein-AI, repository sdk, workflow n8n-publish.yml. A trusted publisher can only be added once the package exists, so the first release uses an npm token instead (the `npm` environment's NPM_TOKEN secret): see integrations/n8n/TESTING-AND-PUBLISHING.md, C2.

### `.github/workflows/python-release.yml`

- `name: python-release`: Publishes alexein (python/) to PyPI when a tag like python-v0.3.0 is pushed, through PyPI trusted publishing: no token is stored anywhere. Before the first release, on pypi.org add a pending publisher for project `alexein`, owner `Alexein-AI`, repository `sdk`, workflow `python-release.yml`, environment `pypi`. A manual run (workflow_dispatch) publishes to TestPyPI instead.

### `.github/workflows/typescript-release.yml`

- `name: typescript-release`: Publishes @alexein/sdk to npm when a tag like typescript-v0.3.0 is pushed, with provenance, through npm's trusted publisher (npm package settings, repository Alexein-AI/sdk, workflow typescript-release.yml, environment npm). That needs npm 11.5.1 or later: Node 22's npm 10 has no token to log in with (typescript-v0.3.1's first run). A manual run (workflow_dispatch) checks and packs, and publishes nothing.
