"""Agentic RAG: the model decides what to look up, looks at the result, and decides again.

An agent is a loop around a model: think, use a tool, read the result, think again. The for-loop below is the whole trick,
and its limit is the most important line in the file.
"""

import json
import os

from kit import LIBRARY, nearest, need_model
from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

need_model()


@tool
def search(query: str) -> str:
    """Search contracts, policies and manuals."""
    texts = [f"{document}, page {page}. {text}" for document, page, text in LIBRARY]
    return "\n".join(texts[i] for i in nearest(query, texts, k=2))


@tool
def get_invoice(number: str) -> str:
    """Get one invoice by its number."""
    return json.dumps({"number": "INV-3001", "supplier": "Calder Freight", "item": "Road haulage", "miles": 1000, "price_per_mile": 2.75, "total": 2750})


TOOLS = {t.name: t for t in (search, get_invoice)}
chat = init_chat_model(os.environ["MODEL"]).bind_tools(list(TOOLS.values()))
question = "Is invoice INV-3001 billed at the contract price, and who can approve it?"
messages = [SystemMessage("Use the tools. Answer in two sentences."), HumanMessage(question)]
print(question)

for step in range(6):                                  # without a limit, a confused agent spends your money all night
    reply = chat.invoke(messages)
    messages.append(reply)
    if not reply.tool_calls:
        print("\n->", reply.text)
        break
    for call in reply.tool_calls:
        print(f"  step {step + 1}: {call['name']}({', '.join(map(str, call['args'].values()))})")
        messages.append(ToolMessage(TOOLS[call["name"]].invoke(call["args"]), tool_call_id=call["id"]))
else:
    print("\n-> Stopped: too many steps.")
