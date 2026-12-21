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


async def acquire_thread_lock(
    thread_id: str,
) -> AsyncConnection | None:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required")

    connection = await AsyncConnection.connect(
        DATABASE_URL,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    )

    try:
        cursor = await connection.execute(
            """
            SELECT pg_try_advisory_lock(
                hashtextextended(%s, 0)
            ) AS acquired
            """,
            (thread_id,),
        )

        result = await cursor.fetchone()

        if not result or not result["acquired"]:
            await connection.close()
            return None

        return connection

    except Exception:
        await connection.close()
        raise


async def release_thread_lock(
    connection: AsyncConnection | None,
    thread_id: str,
):
    if connection is None:
        return

    try:
        await connection.execute(
            """
            SELECT pg_advisory_unlock(
                hashtextextended(%s, 0)
            )
            """,
            (thread_id,),
        )
    except Exception:
        logger.exception(
            "Could not release PostgreSQL workflow lock: %s",
            thread_id,
        )
    finally:
        try:
            await connection.close()
        except Exception:
            logger.exception(
                "Could not close workflow lock connection: %s",
                thread_id,
            )


async def is_thread_locked(
    thread_id: str,
) -> bool:
    connection = await acquire_thread_lock(thread_id)

    if connection is None:
        return True

    await release_thread_lock(
        connection,
        thread_id,
    )

    return False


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
