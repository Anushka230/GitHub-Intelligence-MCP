import importlib

# same server as 01 (same tools), we only change how it is reached
calculator = importlib.import_module("01_calculator_server")

if __name__ == "__main__":
    # 127.0.0.1 = only this computer can connect
    # the server now waits at http://127.0.0.1:8000/mcp
    calculator.mcp.run(transport="streamable-http", host="127.0.0.1", port=8000)
