"""Entry script for the PDF Editor (also used by PyInstaller)."""

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from fileconverter.pdfeditor.app import run

    run()
