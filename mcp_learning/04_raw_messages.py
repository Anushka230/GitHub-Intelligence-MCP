import json
import subprocess
import sys
from pathlib import Path

SERVER_FILE = Path(__file__).parent / "01_calculator_server.py"

# start the server ourselves, no MCP library on this side
proc = subprocess.Popen(
    [sys.executable, str(SERVER_FILE)],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,  # the server's logs go here, we don't need them
    text=True,
    encoding="utf-8",
)


def send(message, wait_for_reply=True):
    # one JSON message per line
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
    print("CLIENT -> SERVER")
    print(json.dumps(message, indent=2))
    if wait_for_reply:
        reply = json.loads(proc.stdout.readline())
        print("SERVER -> CLIENT")
        print(json.dumps(reply, indent=2))
    print("-" * 60)


# 1. handshake: client says hello, server answers with what it supports
send({
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "raw-client", "version": "0.1"},
    },
})

# 2. a notification has no "id", so the server sends no reply
send({"jsonrpc": "2.0", "method": "notifications/initialized"}, wait_for_reply=False)

# 3. ask what tools exist
send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})

# 4. call a tool
send({
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {"name": "add", "arguments": {"a": 2, "b": 3}},
})

# 5. call it wrongly
send({
    "jsonrpc": "2.0",
    "id": 4,
    "method": "tools/call",
    "params": {"name": "add", "arguments": {"a": 2}},
})

proc.stdin.close()  # closing stdin is how the client tells the server to stop
proc.wait(timeout=10)
