"""Entry script for the command-line tool (also used by PyInstaller)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from fileconverter.cli import main

    sys.exit(main())
