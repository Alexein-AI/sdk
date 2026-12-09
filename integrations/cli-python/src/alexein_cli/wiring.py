"""What `init` tells the developer to wire in once the file is written: the import, and the
lines that use it, for every framework but CrewAI (whose are `crews.py`'s). Text only; nothing
here touches the project.
"""

from __future__ import annotations

from alexein_cli import env


def next_steps(module: str, framework: str) -> str:
    if framework in _WIRED:
        lines = _WIRED[framework](module)
        return "\n".join([*lines, "", *_KEY])
    if framework == "openai-agents":
        return _openai_agents(module)
    return "\n".join(
        [
            "  Wire it in, where you build your graph:",
            "",
            f"    from {module} import MemoryContext, MemoryState, memory",
            "",
            "    builder = StateGraph(MemoryState, context_schema=MemoryContext)",
            '    builder.add_node("recall", memory.recall)',
            '    builder.add_node("remember", memory.remember)',
            '    builder.add_edge(START, "recall")',
            '    builder.add_edge("recall", "agent")    # your model node: memory.prompt(state)',
            '    builder.add_edge("agent", "remember")  # goes in its system prompt',
            "",
            "    # or let the model look things up itself (write=True: and save)",
            "    create_agent(model, tools=memory.tools(), context_schema=MemoryContext)",
            "",
            "  Run with the app user's id; the model never chooses it:",
            "",
            '    graph.invoke(inputs, config={"configurable": {"thread_id": "t-1"}},',
            '                 context={"user_id": "dana"})',
            "",
            f"  The key is {env.KEY} in .env. `langgraph dev` loads .env when",
            '  langgraph.json has "env": ".env"; a plain script loads it itself.',
            "  `alexein-cli doctor` checks it all.",
        ]
    )


def _openai_agents(module: str) -> str:
    return "\n".join(
        [
            "  Wire it in, where you run your agent:",
            "",
            f"    from {module} import MemoryContext, memory",
            "",
            '    agent = Agent(name="Assistant", tools=memory.tools())  # write=True: and save',
            "    result = await Runner.run(",
            "        agent,",
            "        message,",
            '        context=MemoryContext(user_id="dana"),  # the app user; never the model',
            "        run_config=RunConfig(call_model_input_filter=memory.recall),",
            "    )",
            "    await memory.remember(result)",
            "",
            f"  The key is {env.KEY} in .env; load it (python-dotenv) before the",
            "  first run. `alexein-cli doctor` checks it all.",
        ]
    )


# The last lines of every framework's but LangGraph's: where the key is, and the check.
_KEY = [
    f"  The key is {env.KEY} in .env; load it (python-dotenv) before the",
    "  first run. `alexein-cli doctor` checks it all.",
]


def _langchain(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent:",
        "",
        f"    from {module} import MemoryContext, memory",
        "",
        "    agent = create_agent(",
        "        model, tools=[...], middleware=[memory], context_schema=MemoryContext",
        "    )",
        "",
        "  Run with the app user's id; the model never chooses it:",
        "",
        '    agent.invoke(inputs, config={"configurable": {"thread_id": "t-1"}},',
        '                 context={"user_id": "dana"})',
    ]


def _google_adk(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent and runner:",
        "",
        f"    from {module} import memory",
        "",
        "    agent = LlmAgent(",
        '        name="assistant",',
        "        model=...,",
        "        before_model_callback=memory.recall,",
        "        after_agent_callback=memory.remember,",
        "        tools=memory.tools(),  # write=True: and save",
        "    )",
        '    runner = Runner(agent=agent, app_name="app", session_service=sessions,',
        "                    memory_service=memory)",
        "",
        "  Run the session with the app user's id; the model never chooses it:",
        "",
        '    runner.run_async(user_id="dana", session_id="conv-7", new_message=message)',
    ]


def _pydantic_ai(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent:",
        "",
        f"    from {module} import MemoryDeps, memory",
        "",
        "    agent = Agent(model, deps_type=MemoryDeps, capabilities=[memory])",
        "",
        "  Run with the app user's id; the model never chooses it:",
        "",
        '    await agent.run(prompt, deps=MemoryDeps(user_id="dana", session_id="conv-7"))',
    ]


def _llama_index(module: str) -> list[str]:
    return [
        "  Wire it in, where you make the agent's memory, with the app user's id;",
        "  the model never chooses it:",
        "",
        f"    from {module} import memory_block",
        "",
        '    block = memory_block("dana")',
        '    memory = Memory.from_defaults(session_id="conv-7", memory_blocks=[block])',
        "    agent = FunctionAgent(llm=llm, tools=block.tools())  # write=True: and save",
        "    await agent.run(message, memory=memory)",
    ]


def _agno(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent:",
        "",
        f"    from {module} import memory",
        "",
        "    agent = Agent(",
        "        model=...,",
        '        instructions=memory.instructions("You are a helpful assistant."),',
        "        tools=[memory.tools()],",
        "        pre_hooks=[memory.recall],",
        "        post_hooks=[memory.remember],",
        "    )",
        "",
        "  Run with the app user's id; the model never chooses it:",
        "",
        '    agent.run(message, user_id="dana", session_id="conv-7")',
    ]


def _strands(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent:",
        "",
        f"    from {module} import memory",
        "",
        "    agent = Agent(model=..., hooks=[memory], tools=memory.tools())",
        "",
        "  Run with the app user's id; the model never chooses it:",
        "",
        '    agent(message, invocation_state={"user_id": "dana"})',
    ]


def _agent_framework(module: str) -> list[str]:
    return [
        "  Wire it in, where you make your agent:",
        "",
        f"    from {module} import memory",
        "",
        "    agent = Agent(client, context_providers=[memory], tools=memory.tools())",
        "",
        "  Run each user's session with their id; the model never chooses it:",
        "",
        '    session = agent.create_session(session_id="conv-7")',
        '    session.state["user_id"] = "dana"',
        "    await agent.run(message, session=session)",
    ]


_WIRED = {
    "langchain": _langchain,
    "google-adk": _google_adk,
    "pydantic-ai": _pydantic_ai,
    "llama-index": _llama_index,
    "agno": _agno,
    "strands": _strands,
    "agent-framework": _agent_framework,
}
