"""`python -m fileconverter` starts the desktop app; `python -m fileconverter convert ...` uses the CLI."""

import sys

if len(sys.argv) > 1 and sys.argv[1] in ("convert", "formats", "info", "--help", "-h"):
    from .cli import main as cli_main

    sys.exit(cli_main())
else:
    from .gui.app import run

    run()
