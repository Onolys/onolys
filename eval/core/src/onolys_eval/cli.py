"""Command line tools for preparing MITI reference datasets."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .contracts import Identifier


def main(argv: Sequence[str] | None = None) -> int:
    """Validate command-line arguments and dispatch dataset fetch, conversion, or upload."""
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
    try:
        TypeAdapter(Identifier).validate_python(args.dataset)
    except ValidationError:
        parser.error("Invalid dataset identifier")
    if args.command == "convert":
        from .convert import convert_dataset

        try:
            return convert_dataset(
                args.dataset, args.cache, args.session, dump=args.dump, allow_warnings=args.allow_warnings
            )
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))

    from .convert import manifest_path_for
    from .manifest import load_manifest

    manifest_path = manifest_path_for(args.dataset)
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
