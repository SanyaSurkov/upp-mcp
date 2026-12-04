import argparse
from pathlib import Path

from .server import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="UPP MCP stdio server")
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    serve(config_path=args.config)


if __name__ == "__main__":
    main()
