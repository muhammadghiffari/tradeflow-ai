"""The flow of one batch: extract -> check -> (a person reviews) -> submit.

The checkpoint in PostgreSQL holds only the batch id and the place in the flow; the data is in the tables (D12).
"""

import uuid
from contextlib import suppress
from typing import TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ...config import settings
from ...db import psycopg_url
from ..jobs import Job
from . import service


class State(TypedDict):
    batch_id: str


class _Late(Exception):  # noqa: N818
    """Another worker already brought this batch to a person."""


def _extract(state: State) -> None:
    service.read_batch(uuid.UUID(state["batch_id"]))
    _stop_when_late(state)


def _check(state: State) -> None:
    service.check_batch(uuid.UUID(state["batch_id"]))
    _stop_when_late(state)


def _stop_when_late(state: State) -> None:
    """After a lost lease two workers run the same flow. A checkpoint of the slower one would become the latest one and
    put the flow back before `submit`, so it ends without writing.

    shortcut: the other worker can still finish between this look and the write, a few milliseconds; submission has to
    check the batch status itself (Task 8)."""
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        latest = _flow.compile(checkpointer=saver).get_state(_config(state["batch_id"]))
    if not {"extract", "check"} & set(latest.next):
        raise _Late


def _config(batch_id: str) -> dict:
    return {"configurable": {"thread_id": batch_id}}


def _submit(state: State) -> None:
    raise NotImplementedError("submission comes with Task 8")


_flow = StateGraph(State)
_flow.add_node("extract", _extract)
_flow.add_node("check", _check)
_flow.add_node("submit", _submit)
_flow.add_edge(START, "extract")
_flow.add_edge("extract", "check")
_flow.add_edge("check", "submit")
_flow.add_edge("submit", END)


def run_to_review(session: Session, job: Job) -> None:
    """The `extract` job: run until the stop before `submit`, or go on where a crash left it. Never runs `submit`."""
    batch_id = job.payload["batch_id"]
    config = _config(batch_id)
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        graph = _flow.compile(checkpointer=saver, interrupt_before=["submit"])
        state = graph.get_state(config)
        with suppress(_Late):
            if not state.values:
                graph.invoke({"batch_id": batch_id}, config, durability="sync")
            elif state.next and "submit" not in state.next:
                graph.invoke(None, config, durability="sync")
