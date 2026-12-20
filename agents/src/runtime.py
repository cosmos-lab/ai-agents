from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from src.config import (
    DATABASE_URL,
    POSTGRES_POOL_MAX_SIZE,
)
from src.logging_config import logger
from src.graphs.workflow import build_graph


postgres_pool: AsyncConnectionPool | None = None
checkpointer: AsyncPostgresSaver | None = None
incident_graph = None


def get_graph():
    if incident_graph is None:
        raise RuntimeError(
            "Incident graph is not initialized"
        )

    return incident_graph


def get_thread_config(
    thread_id: str,
) -> dict[str, Any]:
    return {
        "configurable": {
            "thread_id": thread_id,
        }
    }


async def initialize_runtime():
    global postgres_pool
    global checkpointer
    global incident_graph

    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is required for persistent "
            "LangGraph checkpointing."
        )

    async with await AsyncConnection.connect(
        DATABASE_URL,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as connection:
        migration_checkpointer = AsyncPostgresSaver(
            connection
        )
        await migration_checkpointer.setup()

    logger.info(
        "LangGraph PostgreSQL migrations completed successfully"
    )

    postgres_pool = AsyncConnectionPool(
        conninfo=DATABASE_URL,
        min_size=1,
        max_size=POSTGRES_POOL_MAX_SIZE,
        open=False,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
        },
    )

    await postgres_pool.open(wait=True)

    checkpointer = AsyncPostgresSaver(postgres_pool)

    incident_graph = build_graph(checkpointer)

    logger.info(
        "Multi-agent LangGraph initialized with PostgreSQL checkpointing"
    )


async def shutdown_runtime():
    global postgres_pool
    global checkpointer
    global incident_graph

    incident_graph = None
    checkpointer = None

    if postgres_pool is not None:
        await postgres_pool.close()
        postgres_pool = None

    logger.info("LangGraph runtime shut down")


