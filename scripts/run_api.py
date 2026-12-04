"""Start the RepoPilot API (binds to localhost by default).

Usage:  python scripts/run_api.py [--host 127.0.0.1] [--port 8000]
OpenAPI docs: http://127.0.0.1:8000/docs
"""

import argparse

import uvicorn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    uvicorn.run("repopilot.api.app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
