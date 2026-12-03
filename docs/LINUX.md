# File Conversion Tool for Linux

The Linux desktop edition includes the Qt file converter, PDF Editor, and `fct-cli`. Conversions,
PDF edits, and ID card layout run locally. The download is a source archive with a user-local
installer. Installation downloads the Python dependencies once.

## Install on Linux

Use a glibc-based 64-bit desktop distribution with Python 3.10 or newer. The commands below suit
Ubuntu 22.04 or newer and Debian 12 or newer on x86-64. Availability on ARM depends on your
distribution's glibc and the Python wheels available for your architecture.

Install the Qt runtime libraries and Python virtual environment support from your distribution. A
standard desktop may already have many of these packages.

```sh
sudo apt update
sudo apt install python3 python3-venv fontconfig fonts-dejavu-core libegl1 libgl1 \
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-render-util0 libxcb-xkb1 libxcb-xinerama0
```

Place the extracted folder wherever you want to keep the app and run the installer as your normal
user. It registers **File Conversion Tool** and **File Conversion Tool PDF Editor** in the
application menu. The PDF Editor is also available under **Open With** for PDFs.

```sh
tar -xzf FileConversionTool-1.5.0-linux-source.tar.gz
cd FileConversionTool-1.5.0-linux-source
python3 install.py
```

To install from a repository checkout, run `python3 packaging/linux/install.py` from the repository.
Add `--no-desktop` to either command for a terminal-only setup. The installer creates `.venv-linux`
in the application folder. Run it again after moving the folder to refresh the menu entries.

## Run from a terminal

```sh
./.venv-linux/bin/python run_gui.py
./.venv-linux/bin/python run_pdfeditor.py document.pdf
./.venv-linux/bin/python run_cli.py convert picture.jpg --to pdf
```

On a Wayland session, if Qt cannot start its Wayland plugin, try `QT_QPA_PLATFORM=xcb` with
XWayland enabled. See [Qt's Linux platform plugin requirements](https://doc.qt.io/qtforpython-6/overviews/qtdoc-linux-requirements.html)
for library names on other distributions.

## Optional features

- Install LibreOffice Writer, Calc and Impress for higher-fidelity Office conversions and more
  legacy formats. The **Settings** dialog identifies the engines available. Built-in converters
  handle supported Office routes when LibreOffice is absent.
- The media converter uses the FFmpeg executable from `imageio-ffmpeg` or the distro package.
  Set `FCT_FFMPEG` to the path of an alternate FFmpeg executable if you need specific codecs.
- Install fonts such as `fonts-noto-cjk` or your document's original fonts for improved text
  rendering and PDF font substitution. Use `fontconfig` to make installed fonts discoverable.
- For a physical scanner, save each side with a Linux scanning application, then choose or drop
  those images into **ID card copy**. The Windows WIA scan button is available on Windows.

Settings go under `${XDG_CONFIG_HOME:-$HOME/.config}/FileConversionTool` and logs under
`${XDG_STATE_HOME:-$HOME/.local/state}/FileConversionTool/logs`. Run `python3 install.py --uninstall`
from the installed folder to unregister the menu entries, then remove the extracted folder if
desired. Converted files and user settings remain in their respective locations.

## Build the download

From the repository root, run `python3 packaging/linux/build_source.py` (or
`python packaging/linux/build_source.py` on Windows). It writes the source archive and SHA-256
checksum into `dist/`. Upload both files when publishing this Linux release.
