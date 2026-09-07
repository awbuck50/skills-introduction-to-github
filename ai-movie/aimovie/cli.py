"""Command line: aimovie <stage|run|status|budget> --project path/to/movie.yaml"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import load_config
from .project import Project
from .stages import ORDER
from . import stages


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aimovie", description=__doc__)
    p.add_argument("--project", "-p", default="movie.yaml", help="path to movie.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def stage_args(sp):
        sp.add_argument("--scenes", help="scene selection, e.g. 1-3,7 (default: all)")
        sp.add_argument("--force", action="store_true", help="regenerate even if output exists")
        sp.add_argument("--workers", type=int, help="parallel generations (default from config)")
        sp.add_argument("--limit", type=int, help="stop after N items (smoke tests)")

    for name in ORDER:
        stage_args(sub.add_parser(name, help=getattr(stages, name).__doc__.splitlines()[0]))
    run = sub.add_parser("run", help="run every stage in order")
    stage_args(run)
    run.add_argument("--from", dest="start", choices=ORDER, default=ORDER[0])
    run.add_argument("--to", dest="stop", choices=ORDER, default=ORDER[-1])
    sub.add_parser("status", help="what exists on disk and what it has cost")
    sub.add_parser("budget", help="estimate cost and time before generating")
    clean = sub.add_parser("clean", help="delete generated media (keeps the screenplay) so a run "
                                         "with different providers starts fresh")
    clean.add_argument("--from", dest="start", choices=ORDER[1:], default="breakdown",
                       help="first stage to delete (default: breakdown; develop is never deleted)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(message)s", datefmt="%H:%M:%S")
    project = Project(load_config(Path(args.project)))
    kw = {k: getattr(args, k, None) for k in ("scenes", "force", "workers", "limit")}

    if args.command == "status":
        print(json.dumps(project.status(), indent=2))
        return 0
    if args.command == "budget":
        from .budget import estimate
        print(json.dumps(estimate(project), indent=2))
        return 0
    if args.command == "clean":
        import shutil
        for name in ORDER[ORDER.index(args.start):]:
            shutil.rmtree(project.stage_dir(name), ignore_errors=True)
            print(f"removed {project.stage_dir(name)}")
        if args.start == "breakdown":
            project.ledger.path.unlink(missing_ok=True)
            print(f"removed {project.ledger.path}")
        return 0
    if args.command == "run":
        names = ORDER[ORDER.index(args.start): ORDER.index(args.stop) + 1]
    else:
        names = [args.command]
    for name in names:
        logging.getLogger("aimovie").info("=== %s ===", name)
        try:
            getattr(stages, name).run(project, **kw)
        except Exception as e:  # noqa: BLE001
            logging.getLogger("aimovie").error("%s stopped: %s", name, e)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
