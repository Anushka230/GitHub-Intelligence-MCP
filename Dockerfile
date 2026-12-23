# GitHub Intelligence MCP server (stdio) and the Ollama chat client.
#   docker build -t github-intelligence-mcp .
#   docker run -i --rm -e GITHUB_TOKEN github-intelligence-mcp          # the MCP server
#   docker run -it --rm github-intelligence-mcp chat.py                 # the chat client
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# the server only reads from GitHub, it needs no root rights
RUN useradd --create-home --uid 10001 app
WORKDIR /app

# dependencies first, so this layer is cached until requirements.txt changes
COPY requirements.txt .
RUN pip install -r requirements.txt

# .dockerignore lets only the files below into the build context, so .env never gets in
COPY server.py chat.py github_client.py models.py ./
COPY tools ./tools
COPY mcp_client ./mcp_client
COPY ai_engine ./ai_engine
COPY backend ./backend

USER app

# the token is NOT part of the image, pass it at run time: -e GITHUB_TOKEN
ENTRYPOINT ["python"]
CMD ["server.py"]
