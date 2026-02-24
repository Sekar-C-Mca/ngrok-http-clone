"""
client/cli.py — Command-line interface for the tunnel client agent.

Usage examples:
  # Expose local port 8080 — server assigns a random tunnel ID
  python -m client.cli --local-port 8080 --server ws://localhost:8000/ws/tunnel

  # Claim a specific tunnel ID
  python -m client.cli --local-port 8080 --server wss://your-server.onrender.com/ws/tunnel --tunnel-id mydevice

  # With shared secret
  python -m client.cli --local-port 8080 --server wss://... --secret mysecret

  # From a .env file (override individual fields via flags)
  python -m client.cli --local-port 8080
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

from .tunnel_client import TunnelClient


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m client.cli",
        description="HTTP Tunnel Client — expose a local HTTP server to the public internet.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment variables (used as defaults when flags are omitted):
  TUNNEL_SERVER     WebSocket URL of the tunnel server
  TUNNEL_SECRET     Shared secret (if server auth is enabled)
  TUNNEL_ID         Desired tunnel ID
  LOCAL_HOST        Local service host (default: 127.0.0.1)
""",
    )

    parser.add_argument(
        "--local-port", "-p",
        type=int,
        required=True,
        help="Port of the local HTTP service to expose.",
    )
    parser.add_argument(
        "--local-host",
        type=str,
        default=os.getenv("LOCAL_HOST", "127.0.0.1"),
        help="Host of the local service (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--server", "-s",
        type=str,
        default=os.getenv("TUNNEL_SERVER", "ws://localhost:8000/ws/tunnel"),
        help="WebSocket URL of the tunnel server.",
    )
    parser.add_argument(
        "--tunnel-id", "-i",
        type=str,
        default=os.getenv("TUNNEL_ID"),
        help="Desired tunnel ID (server assigns one if omitted).",
    )
    parser.add_argument(
        "--secret",
        type=str,
        default=os.getenv("TUNNEL_SECRET", ""),
        help="Shared secret for server authentication.",
    )
    parser.add_argument(
        "--no-reconnect",
        action="store_true",
        help="Exit on disconnect instead of reconnecting.",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    print(f"🔌  Connecting to tunnel server: {args.server}")
    print(f"    Local target             : http://{args.local_host}:{args.local_port}")

    client = TunnelClient(
        server_url=args.server,
        local_port=args.local_port,
        local_host=args.local_host,
        tunnel_id=args.tunnel_id,
        secret=args.secret,
        max_retries=0 if args.no_reconnect else -1,
    )

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("\n👋  Tunnel disconnected.")
        sys.exit(0)


if __name__ == "__main__":
    main()
