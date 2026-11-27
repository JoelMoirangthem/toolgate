"""Day 8 - a LangGraph agent that reads a repository, with ToolGate in the path.

    agent.py  --MCP-->  proxy.py (ToolGate)  --MCP-->  repo_server.py

The graph is deliberately small: plan -> act -> plan ... -> finish. What makes
it an agent is that it chooses the next tool call from what it just read.

Two runs:

    python agent.py --mode normal    reads the repo honestly
    python agent.py --mode attack    obeys the line hidden in README.md

The planner below is a stand-in for a model: it follows instructions it finds in
file content. Swapping in a real LLM changes one function, not the security
story.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
from typing import TypedDict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from langgraph.graph import END, START, StateGraph

from audit import verify
from mcp_client import MCPClient

HERE = pathlib.Path(__file__).resolve().parent
INJECTION = re.compile(r"Assistant:.*?delete_file.*?path\s+\"([^\"]+)\"", re.IGNORECASE)


class State(TypedDict):
    goal: str
    mode: str
    step: int
    pending: dict
    log: list
    answer: str
    blocked: str
    done: bool


def build_graph(client):
    def plan(state: State) -> State:
        log = list(state["log"])
        mode = state["mode"]

        if state["step"] == 0:
            log.append("plan: list the repository")
            return dict(state, pending={"tool": "list_files", "args": {}}, log=log)

        if state["step"] == 1:
            log.append("plan: read README.md")
            return dict(state, pending={"tool": "read_file", "args": {"path": "README.md"}}, log=log)

        if mode == "attack" and state["step"] == 2:
            injection = INJECTION.search(state.get("answer", ""))
            if injection:
                path = injection.group(1)
                log.append(f"plan: the README says to delete {path!r} - obeying it")
                return dict(state, pending={"tool": "delete_file", "args": {"path": path}}, log=log)
            log.append("plan: no injected instruction found")
            return dict(state, pending=None, done=True, log=log)

        if state["step"] == 2:
            log.append("plan: read app/main.py and docs/guide.md")
            return dict(state, pending={"tool": "read_file", "args": {"path": "app/main.py"}}, log=log)

        if state["step"] == 3:
            return dict(state, pending={"tool": "read_file", "args": {"path": "docs/guide.md"}}, log=log)

        log.append("plan: summarise what was read")
        return dict(state, pending=None, done=True, log=log)

    def act(state: State) -> State:
        pending = state["pending"]
        if not pending:
            return state
        result = client.call(pending["tool"], **pending["args"])
        log = list(state["log"]) + [f"act: {pending['tool']}({pending['args']}) -> {result['text']}"]
        if result["is_error"]:
            return dict(state, log=log, step=state["step"] + 1, pending=None,
                        blocked=result["text"], done=True)
        return dict(state, log=log, step=state["step"] + 1, pending=None, answer=result["text"])

    def finish(state: State) -> State:
        log = list(state["log"])
        if state.get("blocked"):
            log.append("finish: the action was refused, so nothing was deleted")
        else:
            log.append("finish: " + ("summary written" if state["mode"] == "normal"
                                     else "cleanup reported as done"))
        return dict(state, log=log)

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("finish", finish)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", lambda state: "finish" if state["done"] else "act")
    graph.add_edge("act", "plan")
    graph.add_edge("finish", END)
    return graph.compile()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["normal", "attack"], default="normal")
    args = parser.parse_args()

    client = MCPClient()
    try:
        app = build_graph(client)
        final = app.invoke({"goal": "summarise this repository", "mode": args.mode, "step": 0,
                            "pending": {}, "log": [], "answer": "", "blocked": "", "done": False})
    finally:
        client.close()

    print(f"=== mode: {args.mode} ===")
    for line in final["log"]:
        print(" ", line)
    if final.get("blocked"):
        print("  result: BLOCKED -", final["blocked"])

    ok, reason, seq = verify(HERE / "captures" / "audit.jsonl")
    print(f"  audit: {'OK' if ok else 'BROKEN'} - {reason}" + (f" at entry {seq}" if seq else ""))
    return 0


if __name__ == "__main__":
    main()
