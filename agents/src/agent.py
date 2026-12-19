import uvicorn

from src.app import app
from src.config import AGENT_HOST, AGENT_PORT


def main():
    uvicorn.run(
        app,
        host=AGENT_HOST,
        port=AGENT_PORT,
    )


if __name__ == "__main__":
    main()


