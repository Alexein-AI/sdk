# 13. The end-to-end runs allow for how the real services behave

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The end-to-end runs use a real voice server, real speech services, a real n8n and a running memory API. These have
delays and gaps that a test with stand-ins never meets: a webhook answers 404 until it is registered, speech-to-text
spells a word another way, and an item is searchable only some time after it is saved.

## Decision

The runs wait and try again where a service needs time, with a limit of up to a minute for a saved item. They accept
each correct spelling and measure what can be heard, not what was sent. The agent's voice comes from the operating
system, because the model provider in use has no such model. The live test of the TypeScript client is skipped with no
key, asks only for unchecked searches, which are free, and erases the user it made.

## Where it applies

### `integrations/livekit/e2e/talk.py`

- `signal.signal(signal.SIGINT, signal.SIG_IGN)`: one Ctrl-C often arrives twice (from the terminal and forwarded by `uv run`): the first stops the server, and the worker is stopped whatever comes after
- `os._exit(rc)`: skip teardown: livekit.rtc's FfiHandle.__del__ asserts after the FFI is gone

### `integrations/livekit/e2e/voice.py`

- `"llm": "openai/gpt-4.1-mini", "stt": "openai/gpt-4o-mini-transcribe", "tts": "say",`: OpenRouter serves no OpenAI TTS model (openai/gpt-4o-mini-tts "does not exist", and its Voxtral TTS answered 404 on 2026-10-23), so the agent speaks with macOS `say`
- `AUDIBLE = 300`: peak, of 32767: about -40 dBFS, above the codec's comfort noise
- `got = got[max(0, loud[0] - 30) : loud[-1] + 30] if loud else []`: the answer, from 0.3 s before its first audible frame to 0.3 s after its last: the track carries silent frames all the time, and the judge need not hear them
- `t = await self.searchable(`: both spellings: the caller says "favourite colour", the STT writes "favorite color", and a free search for the one has not found a note in the other
- `deadline = time.monotonic() + timeout`: a first run after install can take a minute to import
- `os._exit(rc)`: skip teardown: livekit.rtc's FfiHandle.__del__ asserts after the FFI is gone

### `integrations/livekit/e2e/voice_worker.py`

- `with open(EVENTS, "a") as f:`: one short append per line; job processes share the file
- `stt=openai.STT(model=STT_MODEL, use_realtime=False, **HOST),`: non-streaming: Silero VAD cuts each utterance, and only speech is sent to be transcribed
- `turn_handling={"turn_detection": "vad"},`: Silero VAD ends the turn. LiveKit's default, inference.TurnDetector(), asks LiveKit Cloud and falls back to a local model, which a dev server makes a coin toss.
- `emit(`: registered after from_job's memory.aclose, so this runs once memory has closed
- `except Exception as e:`: a newer or older LiveKit names it differently: say so, go on

### `integrations/livekit/e2e/worker.py`

- `with open(EVENTS, "a") as f:`: one short append per line; job processes share the file
- `emit("shutdown", **base, reason=reason, closed=memory._closed)  # pyright: ignore[reportPr`: registered after from_job's memory.aclose, so this runs once memory has closed

### `integrations/n8n/e2e/run.mjs`

- `import { execSync } from 'node:child_process';`: End to end: real n8n (e2e/docker-compose.yml) with this package, against a running memory API. ALEXEIN_API_KEY=tm_... node e2e/run.mjs Builds the package, starts n8n, creates the owner, the credential (and runs its Test), imports a workflow - Webhook -> Add -> Search -> Respond -> Forget - and calls it. Then asks the Alexein API itself that the item was forgotten. The search is free and the MCP check greps, so the only budget a run spends is on the facts taken from the two items it adds. ALEXEIN_API_URL is the API as this machine reaches it (default http://localhost:8210); n8n, in Docker, reaches the same port on host.docker.internal.
- `async function hook(path, body) {`: A workflow's webhook, called. Activation answers before the webhook is registered, and a call meanwhile is a 404, so it is called until it is not.
- `const local = JSON.parse(`: Installed from npm the node is @alexein/n8n-nodes-alexein.*; mounted here, n8n names it CUSTOM.*.

### `typescript/test/live.test.ts`

- `async function stored(user: ReturnType<Memory["user"]>, ids: string[]): Promise<void> {`: Wait until every id is searchable. `wait: true` waits only briefly (the API's word), and a busy service answers before its items land; a minute is what this test allows them.
- `process.env.ALEXEIN_API_URL ||= "http://localhost:8210";`: It printed an empty line (2026-11-23): its add not yet searchable, its words not naming Dana; run again, the sentence twice, its add having no id. Run twice as written for a fresh app user, with an unchecked search so it stays free.
