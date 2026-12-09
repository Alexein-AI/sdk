"""A LangChain agent that remembers each user across conversations.

pip install "alexein[langchain]" langchain-openai
ALEXEIN_API_KEY=ax_... OPENAI_API_KEY=sk-... python examples/langchain_agent.py
"""

from __future__ import annotations

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage

from alexein.langchain import AlexeinMiddleware, MemoryContext

agent = create_agent(
    "openai:gpt-4.1-mini",
    system_prompt="You are a helpful assistant.",
    middleware=[AlexeinMiddleware(write=True)],
    context_schema=MemoryContext,
)

if __name__ == "__main__":
    # Two conversations: the second remembers what the first was told.
    for thread, said in (
        ("example-1", "I moved to Lisbon last month."),
        ("example-2", "Where do I live now?"),
    ):
        out = agent.invoke(
            {"messages": [HumanMessage(said)]},
            config={"configurable": {"thread_id": thread}},
            context={"user_id": "example-dana"},
        )
        print(f"> {said}\n{out['messages'][-1].text}\n")
