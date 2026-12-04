from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .bsl import bsl_status, build_bsl_symbol_index
from .config import UppConfig
from .form_modules import new_building_dir, run_extraction
from .source import GenerationStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UPP MCP source index utilities")
    parser.add_argument("--config", type=Path, default=os.environ.get("UPP_MCP_CONFIG"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("extract")
    build_parser = commands.add_parser("build")
    build_parser.add_argument("--building", type=Path, required=True)
    resume_parser = commands.add_parser("resume")
    resume_parser.add_argument("--generation", required=True)
    status_parser = commands.add_parser("status")
    status_parser.add_argument("--deep", action="store_true")
    commands.add_parser("bsl-index")
    commands.add_parser("bsl-status")
    args = parser.parse_args(argv)
    if args.config is None:
        parser.error("pass --config or set UPP_MCP_CONFIG")
    config = UppConfig.load(args.config)
    if not config.source_configured:
        result = {
            "ok": False,
            "code": "source_not_configured",
            "error": "Configure source_dump, source_work and gyrfalcon",
        }
    elif args.command == "extract":
        building = new_building_dir(config.source_work)
        result = run_extraction(config, building)
        result["building_dir"] = str(building)
    elif args.command == "build":
        ref = GenerationStore(config.source_work).build(config, args.building)
        result = {"ok": True, "generation_id": ref.generation_id, "root": str(ref.root)}
    elif args.command == "resume":
        ref = GenerationStore(config.source_work).resume(config, args.generation)
        result = {"ok": True, "generation_id": ref.generation_id, "root": str(ref.root)}
    elif args.command == "bsl-index":
        if not config.bsl_configured:
            result = {
                "ok": False,
                "code": "bsl_not_configured",
                "error": "Configure bsl_executable and bsl_platform_path",
            }
        else:
            try:
                result = build_bsl_symbol_index(config)
            except (ValueError, OSError, RuntimeError) as exc:
                result = {"ok": False, "code": "bsl_index_failed", "error": str(exc)}
    elif args.command == "bsl-status":
        if not config.bsl_configured:
            result = {"ok": False, "code": "bsl_not_configured"}
        else:
            result = bsl_status(config)
    else:
        result = GenerationStore(config.source_work).status(config, deep=args.deep)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
