"""Entry script for the desktop application (also used by PyInstaller)."""

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from fileconverter.gui.app import run

    run()
