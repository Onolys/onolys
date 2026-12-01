"""Command line tools for preparing MITI reference datasets."""

import argparse
import re
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="onolys-eval", description="Prepare evaluation datasets for MITI 4.2.1."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("fetch", "Download a reference dataset to the local cache."),
        ("convert", "Convert a reference dataset into transcript and gold JSON."),
        ("upload", "Upload a converted dataset to the private bucket."),
    ):
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument("dataset", help="Dataset identifier")
        command.add_argument("--cache", type=Path, help="Cache directory (outside git)")
        if name == "convert":
            command.add_argument("--session", help="Convert only this session")
            command.add_argument("--dump", action="store_true", help="Print the parsed table")
            command.add_argument("--allow-warnings", action="store_true")

    args = parser.parse_args(argv)
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.dataset) is None:
        parser.error("Invalid dataset identifier")
    if args.command == "convert":
        from .convert import convert_dataset

        try:
            return convert_dataset(
                args.dataset, args.cache, args.session, dump=args.dump, allow_warnings=args.allow_warnings
            )
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))

    from .manifest import load_manifest

    manifest_path = Path(__file__).resolve().parents[3] / "datasets" / args.dataset / "manifest.yaml"
    try:
        manifest = load_manifest(manifest_path)
        if args.command == "upload":
            from .upload import upload_dataset

            count = upload_dataset(manifest, args.cache)
            print(f"{args.dataset}: uploaded {count} objects to the private datasets bucket")
        else:
            from .fetch import fetch_dataset

            raw = fetch_dataset(manifest, args.cache)
            print(f"{args.dataset}: reference assets cached in {raw}")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0
