FROM python:3.12-slim

WORKDIR /app

# Copy project metadata first for better layer caching
COPY pyproject.toml .
COPY src/ ./src/

# Install the package and its dependencies from pyproject.toml
RUN pip install --no-cache-dir .

EXPOSE 8080

CMD ["python", "-m", "src.server"]
