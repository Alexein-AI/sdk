# pyright: reportMissingImports=false
# CrewAI and the OpenAI Agents SDK are never installed together (see pyproject.toml).
"""The `memory.py` that `alexein-cli init crewai` writes, run inside real CrewAI crews - CrewAI's
own classes, with a stand-in model - against a recorded memory API: its settings reach the client
and `alexein.crewai`, and the memory and `whose` it wires recall, save and keep users apart as
the docs say."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from conftest import STRICT, Answer, load_memory_file, ok, route

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
pytest.importorskip("crewai")

from alexein import AlexeinError, AuthenticationError
from crewai import Agent, Crew, Task
from crewai.llms.base_llm import BaseLLM
from pydantic import Field

SEARCHED = {
    "query": "q",
    "answerable": True,
    "notes": [],
    "memories": [
        {"type": "known", "text": "Dana lives in Lisbon."},
        {"type": "fact", "ref": "mem_f1", "text": "Dana moved to Lisbon.", "source": "mem_e1"},
        {
            "type": "excerpt",
            "ref": "mem_e1",
            "text": "Dana: I moved to Lisbon.",
            "date": "2026-10-01T09:30:00Z",
        },
    ],
}


class Stand(BaseLLM):
    """A model that answers from a list (or the same line), and keeps every prompt it was shown.
    An answer that is an exception is raised instead."""

    answers: list[Any] = Field(default_factory=list)
    prompts: list[str] = Field(default_factory=list)

    def call(self, messages: Any, *args: Any, **kwargs: Any) -> str:
        shown = (
            messages
            if isinstance(messages, str)
            else "\n".join(str(m.get("content")) for m in messages)
        )
        self.prompts.append(shown)
        answer = self.answers.pop(0) if self.answers else "Final Answer: Lisbon it is."
        if isinstance(answer, Exception):
            raise answer
        return answer

    def supports_function_calling(self) -> bool:
        return False


def stand(*answers: Any) -> Stand:
    return Stand(model="stand-in", answers=list(answers), prompts=[])


class Recorder:
    """What the memory API was sent, by route and app user; and a request's text, for matching."""

    def __init__(self, answer: Answer) -> None:
        self.sent: list[tuple[str, str, Any]] = []
        self.answer = answer
        self.timeouts: list[float | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.sent.append((route(request), request.headers.get("x-alexein-user", ""), body))
        return self.answer(request)

    def routes(self, user: str | None = None) -> list[str]:
        return [r for r, a, _ in self.sent if user is None or a == user]


def answering(request: httpx.Request) -> httpx.Response:
    name = route(request)
    if name == "me":
        return ok({"kind": "key", "org": "o", "project": "p", "writes": True})
    if name == "search":
        return ok(SEARCHED)
    if name == "add":
        items = json.loads(request.content)["items"]
        added = [{"id": i.get("id", ""), "status": "queued"} for i in items]
        return ok({"items": added, "waiting": len(items)}, status=202)
    return ok()


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answering, **given: Any
) -> tuple[ModuleType, Recorder]:
    """The file as `init crewai` writes it, imported fresh, its client answered by `answer`."""
    recorder = Recorder(answer)
    module, recorded = load_memory_file(tmp_path, monkeypatch, "crewai", recorder, **given)
    recorder.timeouts = recorded.timeouts
    return module, recorder


def crew_of(module: ModuleType, llm: Stand, *, memory: Any = None) -> Crew:
    planner = Agent(role="Travel planner", goal="Plan trips", backstory="Plans trips.", llm=llm)
    task = Task(description="Plan a weekend in {city}.", expected_output="A plan.", agent=planner)
    return Crew(
        agents=[planner],
        tasks=[task],
        memory=module.alexein_memory if memory is None else memory,
        before_kickoff_callbacks=[module.whose],
    )


# -------------------------------------------------------------------------------- the file --


def test_the_settings_reach_the_client_and_the_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch, fast=False)
    memory = module.alexein_memory
    assert (memory.fast, memory.max_chars, memory.strict) == (False, 4000, False)
    assert memory.timeout == module.TIMEOUT
    crew_of(module, stand()).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert recorder.timeouts == [module.TIMEOUT]  # the client, made on first use
    searches = [b for r, _, b in recorder.sent if r == "search"]
    assert searches and all(b["fast"] is False for b in searches)


def test_importing_needs_no_key_and_kickoff_says_how_to_set_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch, key=None)
    llm = stand()
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        crew_of(module, llm).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert llm.prompts == [] and recorder.sent == []


def test_whose_is_a_module_level_function(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CrewAI's checkpoints keep only module-level callbacks, never a bound method."""
    module, _ = load(tmp_path, monkeypatch)
    assert module.whose.__module__ == module.__name__
    assert module.whose.__qualname__ == "whose"


# ---------------------------------------------------------------------------------- recall --


def test_a_task_recalls_the_users_memory_into_its_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    llm = stand()
    crew_of(module, llm).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    searches = [(a, b) for r, a, b in recorder.sent if r == "search"]
    assert searches and searches[0][0] == "dana"
    assert searches[0][1]["query"].startswith("Plan a weekend in Porto.")
    assert "Dana lives in Lisbon." in llm.prompts[0]


def test_recall_returns_at_most_the_limit_best_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch)
    module.whose({"user_id": "dana"})
    matches = module.alexein_memory.recall("where", limit=2)
    assert [m.record.content for m in matches] == ["Dana lives in Lisbon.", "Dana moved to Lisbon."]
    assert matches[0].score >= matches[1].score


def test_a_user_with_no_memory_yet_recalls_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def none_yet(request: httpx.Request) -> httpx.Response:
        if route(request) == "me":
            return answering(request)
        return ok({"detail": "no memory"}, status=404)

    module, _ = load(tmp_path, monkeypatch, none_yet)
    module.whose({"user_id": "new"})
    assert module.alexein_memory.recall("anything") == []


def test_one_huge_line_is_cut_to_max_chars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def huge(request: httpx.Request) -> httpx.Response:
        if route(request) == "search":
            return ok({"query": "q", "memories": [{"type": "known", "text": "x" * 10_000}]})
        return answering(request)

    module, _ = load(tmp_path, monkeypatch, huge)
    module.whose({"user_id": "dana"})
    (match,) = module.alexein_memory.recall("anything")
    assert len(match.record.content) == module.MAX_CHARS


# ------------------------------------------------------------------------------------ save --


def test_a_tasks_result_is_saved_under_the_user_with_the_agents_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    crew_of(module, stand()).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    adds = [(a, b) for r, a, b in recorder.sent if r == "add"]
    assert len(adds) == 1 and adds[0][0] == "dana"
    (item,) = adds[0][1]["items"]
    assert item["kind"] == "note" and item["author"] == "Travel planner"
    assert "Lisbon it is." in item["text"] and item["session"] and item["id"]


def test_one_kickoff_is_one_session_and_the_next_is_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    crew = crew_of(module, stand())
    crew.kickoff(inputs={"user_id": "dana", "city": "Porto"})
    crew.kickoff(inputs={"user_id": "dana", "city": "Porto"})
    sessions = [b["items"][0]["session"] for r, _, b in recorder.sent if r == "add"]
    assert len(sessions) == 2 and sessions[0] != sessions[1]


def test_an_empty_result_saves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CrewAI itself refuses a task whose answer is empty, so this is the file's own rule: a
    task that found nothing is not sent to memory."""
    module, recorder = load(tmp_path, monkeypatch)
    memory_ = module.alexein_memory
    blank = "Task: Plan a weekend.\nAgent: Travel planner\nExpected result: A plan.\nResult:   "
    assert memory_.extract_memories(blank) == []
    assert memory_.extract_memories(blank.rstrip() + " Porto.") != []
    # an answer that itself ends with "Result:" is still an answer
    assert memory_.extract_memories(blank.rstrip() + " The report.\nResult:") != []
    module.whose({"user_id": "dana"})
    memory_.remember_many(["", "  "], agent_role="Travel planner")
    assert "add" not in recorder.routes()


def test_remember_returns_a_record_the_save_tool_can_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    module.whose({"user_id": "dana"})
    record = module.alexein_memory.remember("Prefers trains.")
    assert record is not None and record.content == "Prefers trains."
    assert hasattr(record, "scope") and hasattr(record, "importance")
    assert recorder.routes("dana")[-1] == "add"


# ------------------------------------------------------------------------- whose memory --


@pytest.mark.parametrize("inputs", [{}, {"user_id": ""}, {"user_id": None}])
def test_a_run_without_a_user_stops_before_any_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inputs: dict[str, Any]
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    llm = stand()
    with pytest.raises(ValueError, match='inputs=\\{"user_id"'):
        crew_of(module, llm).kickoff(inputs={"city": "Porto", **inputs})
    assert llm.prompts == [] and recorder.sent == []


def test_a_wrong_key_stops_the_run_at_kickoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, lambda r: ok({"detail": "bad key"}, status=401))
    llm = stand()
    with pytest.raises(AuthenticationError):
        crew_of(module, llm).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert llm.prompts == []


def test_the_key_is_checked_once_per_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    crew = crew_of(module, stand())
    crew.kickoff(inputs={"user_id": "dana", "city": "Porto"})
    crew.kickoff(inputs={"user_id": "sam", "city": "Faro"})
    assert recorder.routes().count("me") == 1


def test_a_failed_run_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    with pytest.raises(RuntimeError):
        crew_of(module, stand(*[RuntimeError("model down")] * 20)).kickoff(
            inputs={"user_id": "dana", "city": "Porto"}
        )
    recorder.sent.clear()
    crew_of(module, stand()).kickoff(inputs={"user_id": "sam", "city": "Faro"})
    assert {a for r, a, _ in recorder.sent if r != "me"} == {"sam"}


def test_a_crew_without_whose_never_uses_the_last_runs_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A second crew on the same memory that skips the hook must not read or save as the
    user the first crew's run named: a wrong user is worse than no memory."""
    module, recorder = load(tmp_path, monkeypatch)
    crew_of(module, stand(), memory=module.alexein_memory).kickoff(
        inputs={"user_id": "dana", "city": "Porto"}
    )
    recorder.sent.clear()
    hookless = crew_of(module, stand(), memory=module.alexein_memory)
    hookless.before_kickoff_callbacks = []
    out = hookless.kickoff(inputs={"user_id": "sam", "city": "Faro"})
    assert getattr(out, "raw", None) == "Lisbon it is."
    assert recorder.sent == []
    assert any("whose" in r.message for r in caplog.records)


def test_memory_with_no_hook_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """CrewAI swallows memory's errors, so the file logs a memory left unwired itself."""
    module, recorder = load(tmp_path, monkeypatch)
    hookless = crew_of(module, stand())
    hookless.before_kickoff_callbacks = []
    hookless.kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert recorder.sent == []
    assert any("whose" in r.message for r in caplog.records)


# Ids the API refuses, now that an app user id may be up to 128 printable ASCII characters
# (an email, "dana smith" and "-dana" are fine): a space at either end, past 128, and a letter
# outside ASCII.
@pytest.mark.parametrize("user_id", [" dana", "d" * 129, "dänä"])
def test_a_user_id_memory_cannot_hold_stops_at_kickoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, user_id: str
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    llm = stand()
    with pytest.raises(ValueError, match="not a usable app user id"):
        crew_of(module, llm).kickoff(inputs={"user_id": user_id, "city": "Porto"})
    assert llm.prompts == [] and recorder.sent == []
    with pytest.raises(ValueError, match="not a usable app user id"):
        module.alexein_memory.tools(user_id)


def test_recall_takes_arguments_a_newer_crewai_may_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch)
    module.whose({"user_id": "dana"})
    assert module.alexein_memory.recall("where", limit=1, some_new_option=True) != []


def test_strict_stops_the_run_when_memory_is_down_at_kickoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CrewAI swallows what recall and saves raise, so kickoff is where STRICT can stop a run."""
    down = lambda r: ok({"detail": "rebuilding"}, status=503)  # noqa: E731
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    llm = stand()
    with pytest.raises(AlexeinError):
        crew_of(module, llm).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert llm.prompts == []


def test_one_memory_shared_by_runs_for_different_users_keeps_them_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A JSON crew's memory is one module-level object for every run; it holds no user."""
    module, recorder = load(tmp_path, monkeypatch)
    for user, city in (("dana", "Porto"), ("sam", "Faro")):
        crew_of(module, stand(), memory=module.alexein_memory).kickoff(
            inputs={"user_id": user, "city": city}
        )
    for sent_to, account, body in recorder.sent:
        if sent_to in ("search", "add"):
            text = json.dumps(body)
            assert ("Porto" in text) == (account == "dana") and ("Faro" in text) == (
                account == "sam"
            )


def test_concurrent_runs_never_mix_users(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    pairs = {"ann": "Porto", "ben": "Faro", "cy": "Braga", "di": "Evora"}
    crew = crew_of(module, stand())

    async def all_at_once() -> None:
        await crew.kickoff_for_each_async(
            inputs=[{"user_id": u, "city": c} for u, c in pairs.items()]
        )

    asyncio.run(all_at_once())
    seen = [(a, json.dumps(b)) for r, a, b in recorder.sent if r in ("search", "add")]
    assert {a for a, _ in seen} == set(pairs)
    for account, text in seen:
        assert pairs[account] in text, (account, text)
        assert all(city not in text for user, city in pairs.items() if user != account)


# ------------------------------------------------------------------------- memory down --


def test_memory_down_lets_the_crew_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    module, _ = load(tmp_path, monkeypatch, lambda r: ok({"detail": "rebuilding"}, status=503))
    out = crew_of(module, stand()).kickoff(inputs={"user_id": "dana", "city": "Porto"})
    assert getattr(out, "raw", None) == "Lisbon it is."
    assert any("unavailable" in r.message for r in caplog.records)


# ------------------------------------------------------------------------------- tools --


def test_tools_bind_the_user_in_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    tools = {t.name: t for t in module.alexein_memory.tools("dana", write=True)}
    assert set(tools) == {"memory_search", "memory_open", "memory_add"}
    for each in tools.values():
        assert "user" not in json.dumps(each.args_schema.model_json_schema()).lower()
    assert "Dana lives in Lisbon." in tools["memory_search"].run(query="home")
    assert tools["memory_add"].run(text="Prefers trains.") == "Saved."
    assert {a for _, a, _ in recorder.sent} == {"dana"}
    assert [t.name for t in module.alexein_memory.tools("dana")] == ["memory_search", "memory_open"]


def test_save_result_saves_a_finished_crews_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorder = load(tmp_path, monkeypatch)
    planner = Agent(
        role="Travel planner",
        goal="Plan trips",
        backstory="Plans trips.",
        llm=stand(),
        tools=module.alexein_memory.tools("dana"),
    )
    task = Task(description="Plan a weekend in {city}.", expected_output="A plan.", agent=planner)
    out = Crew(agents=[planner], tasks=[task]).kickoff(inputs={"city": "Porto"})
    module.alexein_memory.save_result("dana", out)
    (add,) = [(a, b) for r, a, b in recorder.sent if r == "add"]
    assert add[0] == "dana" and add[1]["items"][0]["text"] == "Lisbon it is."


def test_native_async_runs_never_mix_users(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`akickoff` runs on the event loop rather than a thread; each run still keeps its user."""
    module, recorder = load(tmp_path, monkeypatch)
    pairs = {"ann": "Porto", "ben": "Faro"}

    async def both() -> None:
        crews = [crew_of(module, stand(), memory=module.alexein_memory) for _ in pairs]
        await asyncio.gather(
            *(
                c.akickoff(inputs={"user_id": u, "city": city})
                for c, (u, city) in zip(crews, pairs.items(), strict=True)
            )
        )

    asyncio.run(both())
    seen = [(a, json.dumps(b)) for r, a, b in recorder.sent if r in ("search", "add")]
    assert {a for a, _ in seen} == set(pairs)
    for account, text in seen:
        assert pairs[account] in text and all(
            c not in text for u, c in pairs.items() if u != account
        )
