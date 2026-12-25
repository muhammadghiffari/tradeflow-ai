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
from ...db import psycopg_url, session_scope
from ..declaration import service as declaration
from ..jobs import Job
from ..review import service as review
from . import service


class State(TypedDict):
    batch_id: str
    review_id: str  # from the approval on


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

    The other worker can still finish between this look and the write, a few milliseconds. That is harmless:
    run_submission() sets the place itself, and the submission looks at the tables only."""
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        latest = _flow.compile(checkpointer=saver).get_state(_config(state["batch_id"]))
    if not {"extract", "check"} & set(latest.next):
        raise _Late


def _config(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}


def _submit(state: State) -> None:
    declaration.submit(uuid.UUID(state["review_id"]))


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


def run_submission(session: Session, job: Job) -> None:
    """The `submit` job: go on after the approval, in a thread of its own for each approval, so that a cancelled one
    that runs at the same moment cannot take its place. Runs again for every new attempt, so the flow is first put to
    the stop before `submit`; whether anything is sent is decided in the tables (D12)."""
    review_id = job.payload["review_id"]
    with session_scope() as own:  # closed before customs is called
        batch_id = str(review.get(own, uuid.UUID(review_id)).batch_id)
    config = _config(f"{batch_id}:{review_id}")
    with PostgresSaver.from_conn_string(psycopg_url(settings.DATABASE_URL)) as saver:
        graph = _flow.compile(checkpointer=saver)
        graph.update_state(config, {"batch_id": batch_id, "review_id": review_id}, as_node="check")
        graph.invoke(None, config, durability="sync")
