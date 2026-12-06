# Spec: src/groundwork/__main__.py — `python -m groundwork`

argparse: `--port` (int, default 8787), `--no-browser` (flag), `--data` (path, optional; sets
GROUNDWORK_DATA before importing store).
1. If something already listens on 127.0.0.1:port (socket connect succeeds): open the browser at
   http://127.0.0.1:<port>/ (unless --no-browser), print a one-line note and exit 0.
2. Otherwise build `create_app()` and, unless --no-browser, start a `threading.Timer(1.5, webbrowser.open, [url])`.
3. `uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")`.
Configure logging at INFO with a short format before starting.
