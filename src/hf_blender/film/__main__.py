"""`python -m hf_blender.film init|check|preview|estimate|render`: the film commands without the main CLI."""

import argparse
import sys

from ..cli import add_goal_arguments
from ..render import RenderError
from ..spec import UserError
from .cli import add_film_commands


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m hf_blender")
    add_film_commands(parser.add_subparsers(required=True), add_goal_arguments)
    args = parser.parse_args(["film", *sys.argv[1:]])
    try:
        return args.run(args) or 0
    except (UserError, RenderError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
