"""High-fidelity Office conversions through Microsoft Office (COM automation) or LibreOffice.

Microsoft Office is driven from a separate *helper process* ("office host"). Keeping COM
out of the application process avoids a class of deadlocks between Python's GIL, COM
calls and the GUI thread, and lets us kill a stuck Office instance cleanly. Office is
started invisibly with macros disabled, reused while conversions keep coming, and
closed when idle. A watchdog kills Office if it stops responding (e.g. a hidden dialog).
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if sys.platform == "win32":
    import winreg

from ..core.errors import ConversionCancelled, ConversionError
from ..core.registry import Converter, JobContext
from ._util import CREATE_NO_WINDOW, decode_bytes

log = logging.getLogger("fileconverter")

IDLE_SECONDS = 45  # close Office this long after the last conversion
DUMMY_PASSWORD = "\u2063nopass\u2063"  # makes Office fail fast instead of showing a password prompt
OOXML = {"docx", "xlsx", "xlsm", "xlsb", "pptx", "ppsx"}


def check_not_encrypted(path: Path, fmt: str) -> None:
    """Password-protected OOXML files are OLE containers instead of ZIP files."""
    if fmt not in OOXML:
        return
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
    except OSError:
        return
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ConversionError("This file is password-protected. Remove the password and try again.", fatal=True)


# ---------------------------------------------------------------------------
# Microsoft Office detection
# ---------------------------------------------------------------------------
_PROGIDS = {"word": "Word.Application", "excel": "Excel.Application", "powerpoint": "PowerPoint.Application"}
_EXES = {"word": "winword.exe", "excel": "excel.exe", "powerpoint": "powerpnt.exe"}
_available_cache: dict[str, bool] = {}


def office_app_installed(kind: str) -> bool:
    if kind in _available_cache:
        return _available_cache[kind]
    ok = False
    if sys.platform == "win32":
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, _PROGIDS[kind] + r"\CLSID") as key:
                clsid = winreg.QueryValue(key, None)
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32"):
                ok = True
        except OSError:
            ok = False
    _available_cache[kind] = ok
    return ok


def _process_ids(exe: str) -> set[int]:
    try:
        import psutil

        return {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == exe}
    except Exception:
        return set()


def _kill_pid(pid: int) -> None:
    try:
        import psutil

        proc = psutil.Process(pid)
        proc.kill()
        proc.wait(5)
    except Exception:
        log.debug("could not kill %s", pid, exc_info=True)


# ---------------------------------------------------------------------------
# inside the helper process: Office application instances
# ---------------------------------------------------------------------------
class OfficeApps:
    """Creates and reuses invisible Office instances (used only inside the helper process)."""

    def __init__(self, on_pid=None) -> None:
        self._apps: dict[str, dict] = {}
        self._on_pid = on_pid

    def app(self, kind: str):
        import win32com.client

        entry = self._apps.get(kind)
        if entry is not None:
            try:
                _ = entry["app"].Name  # still alive?
                return entry["app"]
            except Exception:
                self._apps.pop(kind, None)
        exe = _EXES[kind]
        before = _process_ids(exe)
        app = win32com.client.DispatchEx(_PROGIDS[kind])
        new = _process_ids(exe) - before
        pid = next(iter(new)) if len(new) == 1 else None
        owned = True
        try:
            if kind == "word":
                owned = app.Documents.Count == 0
                app.Visible = False
                app.DisplayAlerts = 0
                app.ScreenUpdating = False
                for opt, val in (("DoNotPromptForConvert", True), ("ConfirmConversions", False), ("SaveNormalPrompt", False), ("UpdateLinksAtOpen", False)):
                    try:
                        setattr(app.Options, opt, val)
                    except Exception:
                        pass
            elif kind == "excel":
                owned = app.Workbooks.Count == 0
                app.Visible = False
                app.DisplayAlerts = False
                app.ScreenUpdating = False
                app.EnableEvents = False
                app.AskToUpdateLinks = False
            elif kind == "powerpoint":
                owned = bool(new) or not before  # PowerPoint is single-instance: never quit the user's copy
                app.DisplayAlerts = 1  # ppAlertsNone
            try:
                app.AutomationSecurity = 3  # msoAutomationSecurityForceDisable: never run macros
            except Exception:
                pass
        except Exception:
            log.debug("configuring %s failed", kind, exc_info=True)
        self._apps[kind] = {"app": app, "pid": pid if owned else None, "owned": owned}
        if pid and owned and self._on_pid:
            self._on_pid(kind, pid)
        return app

    def forget(self, kind: str) -> None:
        self._apps.pop(kind, None)

    def quit_all(self) -> None:
        for kind, entry in list(self._apps.items()):
            app, pid, owned = entry["app"], entry.get("pid"), entry.get("owned")
            if owned:
                try:
                    if kind == "word" and app.Documents.Count == 0:
                        app.Quit(0)
                    elif kind == "excel" and app.Workbooks.Count == 0:
                        app.Quit()
                    elif kind == "powerpoint" and app.Presentations.Count == 0:
                        app.Quit()
                except Exception:
                    log.debug("quit %s failed", kind, exc_info=True)
            self._apps.pop(kind, None)
            del app
            if pid:
                try:
                    import psutil

                    psutil.Process(pid).wait(8)  # give Office time to exit cleanly
                except psutil.TimeoutExpired:
                    _kill_pid(pid)
                except Exception:
                    pass


WORD_FORMATS = {"pdf": 17, "docx": 16, "doc": 0, "odt": 23, "rtf": 6, "txt": 2, "xps": 18}
EXCEL_FORMATS = {"xlsx": 51, "xls": 56, "ods": 60, "csv": 62, "xlsm": 52, "xlsb": 50}
PPT_FORMATS = {"pdf": 32, "pptx": 24, "ppt": 1, "odp": 35}
_PASSWORD_WORDS = ("password", "kennwort", "mot de passe", "contraseña", "senha", "암호", "パスワード", "密码", "密碼")


def _com_text(exc: BaseException) -> str:
    try:
        args = exc.args
        if len(args) >= 3 and args[2] and len(args[2]) >= 3 and args[2][2]:
            return str(args[2][2]).strip()
        if len(args) >= 2 and args[1]:
            return str(args[1])
    except Exception:
        pass
    return str(exc)


def _password_error(exc: BaseException) -> bool:
    text = _com_text(exc).lower()
    return any(word in text for word in _PASSWORD_WORDS)


def _embed_linked_pictures(doc) -> None:
    """Pictures in HTML opened by Word stay linked to their files; embed them before saving."""
    try:
        for coll in (doc.InlineShapes, doc.Shapes):
            for i in range(coll.Count, 0, -1):
                try:
                    link = coll.Item(i).LinkFormat
                    if link is not None:
                        link.SavePictureWithDocument = True
                        link.BreakLink()
                except Exception:
                    continue
    except Exception:
        log.debug("embedding linked pictures failed", exc_info=True)


def _excel_fit_to_width(app, wb) -> None:
    """Make each sheet print one page wide (avoids tables split across many PDF pages)."""
    try:
        app.PrintCommunication = False
    except Exception:
        pass
    try:
        for i in range(1, wb.Worksheets.Count + 1):
            try:
                ps = wb.Worksheets(i).PageSetup
                ps.Zoom = False
                ps.FitToPagesWide = 1
                ps.FitToPagesTall = False
            except Exception:
                continue
    finally:
        try:
            app.PrintCommunication = True
        except Exception:
            pass


def run_word(apps: OfficeApps, src: str, dst: str, fmt: str, is_html: bool) -> list[str]:
    app = apps.app("word")
    doc = None
    try:
        try:
            doc = app.Documents.Open(
                FileName=src, ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
                PasswordDocument=DUMMY_PASSWORD, Visible=False, NoEncodingDialog=True,
            )
        except Exception as exc:
            if _password_error(exc):
                raise ConversionError("This document is password-protected.", fatal=True) from exc
            raise
        if is_html:
            _embed_linked_pictures(doc)
        if fmt == "pdf":
            doc.ExportAsFixedFormat(OutputFileName=dst, ExportFormat=17, OpenAfterExport=False, OptimizeFor=0, CreateBookmarks=1)
        elif fmt == "txt":
            doc.SaveAs2(FileName=dst, FileFormat=2, Encoding=65001, AddToRecentFiles=False)
        else:
            doc.SaveAs2(FileName=dst, FileFormat=WORD_FORMATS[fmt], AddToRecentFiles=False)
        return [dst]
    finally:
        if doc is not None:
            try:
                doc.Close(SaveChanges=0)
            except Exception:
                apps.forget("word")


def run_excel(apps: OfficeApps, src: str, dst: str, fmt: str) -> list[str]:
    app = apps.app("excel")
    wb = None
    try:
        try:
            wb = app.Workbooks.Open(
                Filename=src, UpdateLinks=0, ReadOnly=True, Password=DUMMY_PASSWORD,
                IgnoreReadOnlyRecommended=True, Notify=False, AddToMru=False,
            )
        except Exception as exc:
            if _password_error(exc):
                raise ConversionError("This workbook is password-protected.", fatal=True) from exc
            raise
        if fmt == "pdf":
            _excel_fit_to_width(app, wb)
            wb.ExportAsFixedFormat(Type=0, Filename=dst, Quality=0, IncludeDocProperties=True, IgnorePrintAreas=False, OpenAfterPublish=False)
        else:
            wb.SaveAs(Filename=dst, FileFormat=EXCEL_FORMATS[fmt], ConflictResolution=2, AddToMru=False)
        return [dst, f"sheets={wb.Worksheets.Count}"]
    finally:
        if wb is not None:
            try:
                wb.Close(SaveChanges=False)
            except Exception:
                apps.forget("excel")


def run_powerpoint(apps: OfficeApps, src: str, dst: str, fmt: str, dpi: int) -> list[str]:
    app = apps.app("powerpoint")
    pres = None
    try:
        pres = app.Presentations.Open(FileName=src, ReadOnly=-1, Untitled=0, WithWindow=0)
        if fmt in ("png", "jpg"):
            width = int(pres.PageSetup.SlideWidth * dpi / 72)
            height = int(pres.PageSetup.SlideHeight * dpi / 72)
            count = pres.Slides.Count
            if count == 0:
                raise ConversionError("The presentation has no slides.", fatal=True)
            base = Path(dst)
            digits = max(3, len(str(count)))
            outputs = []
            for i in range(1, count + 1):
                out = base if count == 1 else base.with_name(f"{base.stem}_{i:0{digits}d}{base.suffix}")
                pres.Slides(i).Export(str(out), fmt.upper(), width, height)
                outputs.append(str(out))
            return outputs
        pres.SaveAs(dst, PPT_FORMATS[fmt])
        return [dst]
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                apps.forget("powerpoint")


def office_host_main() -> int:
    """Entry point of the helper process: JSON requests on stdin, JSON replies on stdout."""
    import pythoncom

    # Keep the protocol channel private: anything libraries print goes to the null device.
    proto = os.fdopen(os.dup(1), "wb", buffering=0)
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    sys.stdout = open(os.devnull, "w")
    reader = os.fdopen(os.dup(0), "rb")
    lock = threading.Lock()

    def send(obj: dict) -> None:
        with lock:
            proto.write((json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii"))

    requests: queue.Queue = queue.Queue()

    def read_loop():
        for raw in reader:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                requests.put(line)
        requests.put(None)  # parent closed the pipe

    threading.Thread(target=read_loop, daemon=True).start()
    try:
        from logging.handlers import RotatingFileHandler

        from ..core.paths import log_dir

        handler = RotatingFileHandler(log_dir() / "office_host.log", maxBytes=500_000, backupCount=1, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
    except Exception:
        pass
    log.info("office host started (pid %s)", os.getpid())
    pythoncom.CoInitialize()
    apps = OfficeApps(on_pid=lambda kind, pid: send({"event": "pid", "app": kind, "pid": pid}))
    send({"event": "ready", "pid": os.getpid()})
    try:
        while True:
            try:
                line = requests.get(timeout=IDLE_SECONDS)
            except queue.Empty:
                apps.quit_all()
                continue
            if line is None:
                break
            try:
                req = json.loads(line)
            except ValueError:
                continue
            rid = req.get("id")
            try:
                app = req["app"]
                if app == "word":
                    result = run_word(apps, req["src"], req["dst"], req["fmt"], bool(req.get("is_html")))
                elif app == "excel":
                    result = run_excel(apps, req["src"], req["dst"], req["fmt"])
                elif app == "powerpoint":
                    result = run_powerpoint(apps, req["src"], req["dst"], req["fmt"], int(req.get("dpi", 150)))
                else:
                    raise ConversionError(f"unknown Office application {app}")
                send({"id": rid, "ok": True, "result": result})
            except ConversionError as exc:
                send({"id": rid, "ok": False, "error": str(exc), "fatal": exc.fatal})
            except Exception as exc:  # COM errors etc.
                name = type(exc).__name__
                message = (_com_text(exc) if name == "com_error" else str(exc)).strip()
                log.warning("office task failed: %s", message, exc_info=True)
                if not message or message.rstrip(".").lower() in ("exception occurred", "unspecified error"):
                    text = "Microsoft Office could not open or convert this file. It may be damaged or in an unsupported format."
                else:
                    text = f"Microsoft Office reported an error: {message}"
                send({"id": rid, "ok": False, "error": text, "fatal": False})
    finally:
        apps.quit_all()
        pythoncom.CoUninitialize()
    return 0


# ---------------------------------------------------------------------------
# in the application: client for the helper process
# ---------------------------------------------------------------------------
def _host_command() -> tuple[list[str], dict]:
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        cli = exe_dir / "fct-cli.exe"
        return [str(cli if cli.exists() else sys.executable), "office-host"], env
    root = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    python = sys.executable
    if python.lower().endswith("pythonw.exe"):
        candidate = Path(python).with_name("python.exe")
        if candidate.exists():
            python = str(candidate)
    return [python, "-m", "fileconverter.converters.office", "office-host"], env


class _OfficeHost:
    _instance: "_OfficeHost | None" = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        cmd, env = _host_command()
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW, env=env, bufsize=0,
        )
        self.messages: queue.Queue = queue.Queue()
        self.office_pids: dict[str, int] = {}
        self.request_lock = threading.Lock()
        self._next_id = 1
        threading.Thread(target=self._read, name="OfficeHostReader", daemon=True).start()
        ready = self._next_message(30)
        if not ready or ready.get("event") != "ready":
            self.kill()
            raise ConversionError("The Microsoft Office helper could not be started.")

    @classmethod
    def get(cls) -> "_OfficeHost":
        with cls._instance_lock:
            inst = cls._instance
            if inst is None or inst.proc.poll() is not None:
                inst = cls._instance = cls()
            return inst

    @classmethod
    def shutdown(cls, wait: float = 2.0) -> None:
        """Ask the helper to close Office and exit. It finishes on its own, so we only wait briefly."""
        with cls._instance_lock:
            inst, cls._instance = cls._instance, None
        if inst is None:
            return
        try:
            inst.proc.stdin.close()
            inst.proc.wait(wait)
        except subprocess.TimeoutExpired:
            pass  # still closing Office gracefully in the background
        except Exception:
            inst.kill()

    def _read(self) -> None:
        for raw in self.proc.stdout:
            try:
                self.messages.put(json.loads(raw.decode("ascii", "replace")))
            except ValueError:
                continue
        self.messages.put(None)

    def _next_message(self, timeout: float):
        try:
            return self.messages.get(timeout=timeout)
        except queue.Empty:
            return None

    @property
    def alive(self) -> bool:
        return not self.dead and self.proc.poll() is None

    dead = False

    def kill(self) -> None:
        self.dead = True
        for pid in list(self.office_pids.values()):
            _kill_pid(pid)
        self.office_pids.clear()
        try:
            self.proc.kill()
        except Exception:
            pass
        with _OfficeHost._instance_lock:
            if _OfficeHost._instance is self:
                _OfficeHost._instance = None

    def _request_locked(self, payload: dict, ctx: JobContext, label: str) -> list[str]:
        rid = self._next_id
        self._next_id += 1
        payload = dict(payload, id=rid)
        try:
            self.proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except OSError as exc:
            self.kill()
            raise ConversionError("The Microsoft Office helper stopped unexpectedly.") from exc
        started = time.monotonic()
        timeout = ctx.options.office_timeout
        while True:
            msg = self._next_message(0.25)
            elapsed = time.monotonic() - started
            if msg is None:
                if self.proc.poll() is not None:
                    self.kill()
                    raise ConversionError("The Microsoft Office helper stopped unexpectedly.")
                if ctx.cancelled or elapsed > timeout:
                    self.kill()  # also stops the Office instance working on this file
                    if ctx.cancelled:
                        raise ConversionCancelled()
                    raise ConversionError(f"{label} did not respond within {timeout} seconds and was stopped.")
                ctx.progress(min(0.9, 0.1 + elapsed / (elapsed + 20)), f"Converting with {label}")
                continue
            if msg.get("event") == "pid":
                self.office_pids[msg["app"]] = int(msg["pid"])
                continue
            if msg.get("id") != rid:
                continue
            if msg.get("ok"):
                return list(msg.get("result") or [])
            raise ConversionError(msg.get("error") or f"{label} could not convert the file.", fatal=bool(msg.get("fatal")))


def office_request(payload: dict, ctx: JobContext, label: str) -> list[str]:
    """Send one conversion to the helper; requests are processed one at a time."""
    while True:
        ctx.check()
        host = _OfficeHost.get()
        while not host.request_lock.acquire(timeout=0.25):
            ctx.check()
            ctx.progress(None, f"Waiting for {label}")
        try:
            if not host.alive:
                continue  # it was stopped while we waited; start a fresh helper
            return host._request_locked(payload, ctx, label)
        finally:
            host.request_lock.release()


def shutdown_office() -> None:
    """Close the Office helper (and any Office instance it started). Call on application exit."""
    _OfficeHost.shutdown()


def _prepare_html_for_office(src: Path, work_dir: Path) -> Path:
    """Write the HTML with embedded data-URI images extracted to files Word can load."""
    from .document import _decode_data_uri, read_html, soup_of

    soup = soup_of(read_html(src))
    for n, img in enumerate(soup.find_all("img")):
        srcattr = img.get("src") or ""
        if srcattr.startswith("data:"):
            decoded = _decode_data_uri(srcattr)
            if decoded:
                data, mime = decoded
                ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/bmp": ".bmp"}.get(mime, ".png")
                name = f"img{n:04d}{ext}"
                (work_dir / name).write_bytes(data)
                img["src"] = name
    if soup.head and not soup.head.find("meta", attrs={"charset": True}):
        soup.head.insert(0, soup.new_tag("meta", charset="utf-8"))
    out = work_dir / "input.html"
    out.write_text(str(soup), encoding="utf-8")
    return out


class MSOfficeConverter(Converter):
    name = "Microsoft Office"
    kind = "office"

    WORD_IN = ["docx", "doc", "odt", "rtf", "html"]
    WORD_OUT = ["pdf", "docx", "doc", "odt", "rtf", "txt", "xps"]
    EXCEL_IN = ["xlsx", "xlsm", "xlsb", "xls", "ods", "csv"]
    EXCEL_OUT = ["pdf", "xlsx", "xls", "ods", "csv"]
    PPT_IN = ["pptx", "ppt", "ppsx", "odp"]
    PPT_OUT = ["pdf", "pptx", "ppt", "odp", "png", "jpg"]

    def is_available(self) -> bool:
        return any(office_app_installed(k) for k in _PROGIDS)

    def edges(self):
        edges = []
        if office_app_installed("word"):
            for s in self.WORD_IN:
                for d in self.WORD_OUT:
                    if s == d:
                        continue
                    cost = 1.0
                    if s == "html":
                        cost = 5.0  # built-in HTML handling is preferred; Word is the fallback
                    elif d == "txt":
                        cost = 2.0
                    edges.append((s, d, cost))
        if office_app_installed("excel"):
            for s in self.EXCEL_IN:
                for d in self.EXCEL_OUT:
                    if s == d:
                        continue
                    cost = {"pdf": 1.0, "xls": 1.0, "ods": 1.0, "xlsx": 1.5, "csv": 2.0}[d]
                    if s == "csv":
                        cost += 1.0
                    edges.append((s, d, cost))
        if office_app_installed("powerpoint"):
            for s in self.PPT_IN:
                for d in self.PPT_OUT:
                    if s != d:
                        edges.append((s, d, 1.0))
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx: JobContext):
        check_not_encrypted(src, src_fmt)
        work = Path(tempfile.mkdtemp(prefix="fct_office_"))
        try:
            if src_fmt == "html":
                work_src = _prepare_html_for_office(src, work)
            else:
                work_src = work / f"input.{src.suffix.lstrip('.') or src_fmt}"
                shutil.copyfile(src, work_src)
            out = work / f"output.{dst.suffix.lstrip('.')}"
            if src_fmt in self.WORD_IN:
                app, label = "word", "Microsoft Word"
            elif src_fmt in self.EXCEL_IN:
                app, label = "excel", "Microsoft Excel"
            else:
                app, label = "powerpoint", "Microsoft PowerPoint"
            ctx.progress(0.1, f"Converting with {label}")
            payload = {"app": app, "src": str(work_src), "dst": str(out), "fmt": dst_fmt,
                       "is_html": src_fmt == "html", "dpi": ctx.options.pdf_render_dpi}
            result = office_request(payload, ctx, label)

            extras = [r for r in result if r.startswith("sheets=")]
            if app == "excel" and dst_fmt == "csv" and extras and int(extras[0].split("=")[1]) > 1:
                ctx.warn("Excel saved only the first worksheet to CSV.")
            finals = []
            for p in (Path(r) for r in result if not r.startswith("sheets=")):
                if not p.is_file():
                    raise ConversionError(f"{label} did not create the output file.")
                target = dst.with_name(dst.stem + p.name[len("output"):]) if p.name.startswith("output") else dst.parent / p.name
                shutil.move(str(p), str(target))
                finals.append(target)
            if not finals:
                raise ConversionError(f"{label} did not create the output file.")
            if dst_fmt == "txt":
                raw = finals[0].read_bytes()  # Word writes CRLF; normalise to plain UTF-8 text
                finals[0].write_text(decode_bytes(raw).replace("\r\n", "\n").replace("\r", "\n"), encoding="utf-8")
            return finals
        finally:
            shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------
# LibreOffice
# ---------------------------------------------------------------------------
_soffice_cache: list[str | None] = []
_lo_lock = threading.Lock()


def find_soffice() -> str | None:
    if _soffice_cache:
        return _soffice_cache[0]
    found = None
    candidates: list[str] = []
    if sys.platform == "win32":
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (r"SOFTWARE\LibreOffice\UNO\InstallPath", r"SOFTWARE\WOW6432Node\LibreOffice\UNO\InstallPath"):
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        value = winreg.QueryValueEx(key, "")[0]
                        candidates.append(os.path.join(value, "soffice.exe"))
                except OSError:
                    pass
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            candidates.append(os.path.join(base, "LibreOffice", "program", "soffice.exe"))
    which = shutil.which("soffice") or shutil.which("libreoffice")
    if which:
        candidates.append(which)
    for c in candidates:
        if c and os.path.isfile(c):
            found = c
            break
    _soffice_cache.append(found)
    return found


LO_FILTERS = {
    "txt": "txt:Text (encoded):UTF8",
    "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1",
    "docx": "docx:MS Word 2007 XML",
    "doc": "doc:MS Word 97",
    "xlsx": "xlsx:Calc MS Excel 2007 XML",
    "xls": "xls:MS Excel 97",
    "pptx": "pptx:Impress MS PowerPoint 2007 XML",
    "ppt": "ppt:MS PowerPoint 97",
}


class LibreOfficeConverter(Converter):
    name = "LibreOffice"
    kind = "libreoffice"

    WRITER_IN = ["docx", "doc", "odt", "rtf"]
    WRITER_OUT = ["pdf", "docx", "doc", "odt", "rtf", "txt"]
    CALC_IN = ["xlsx", "xlsm", "xlsb", "xls", "ods", "csv"]
    CALC_OUT = ["pdf", "xlsx", "xls", "ods", "csv"]
    IMPRESS_IN = ["pptx", "ppt", "ppsx", "odp"]
    IMPRESS_OUT = ["pdf", "pptx", "ppt", "odp"]

    def is_available(self) -> bool:
        return find_soffice() is not None

    def edges(self):
        edges = []
        for ins, outs in ((self.WRITER_IN, self.WRITER_OUT), (self.CALC_IN, self.CALC_OUT), (self.IMPRESS_IN, self.IMPRESS_OUT)):
            for s in ins:
                for d in outs:
                    if s != d:
                        edges.append((s, d, 2.0 if d != "csv" else 3.0))
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx: JobContext):
        from ..core.paths import data_dir

        check_not_encrypted(src, src_fmt)
        soffice = find_soffice()
        if not soffice:
            raise ConversionError("LibreOffice is not installed.")
        work = Path(tempfile.mkdtemp(prefix="fct_lo_"))
        try:
            work_src = work / f"input.{src.suffix.lstrip('.') or src_fmt}"
            shutil.copyfile(src, work_src)
            out_dir = work / "out"
            out_dir.mkdir()
            profile = (data_dir() / "libreoffice_profile").as_uri()
            cmd = [
                soffice, "--headless", "--invisible", "--nologo", "--norestore", "--nolockcheck", "--nodefault",
                f"-env:UserInstallation={profile}", "--convert-to", LO_FILTERS.get(dst_fmt, dst_fmt),
                "--outdir", str(out_dir), str(work_src),
            ]
            ctx.progress(0.1, "Converting with LibreOffice")
            with _lo_lock:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
                started = time.monotonic()
                while proc.poll() is None:
                    if ctx.cancelled or time.monotonic() - started > ctx.options.office_timeout:
                        proc.kill()
                        proc.wait(10)
                        if ctx.cancelled:
                            raise ConversionCancelled()
                        raise ConversionError("LibreOffice did not respond in time and was stopped.")
                    time.sleep(0.2)
                output = (proc.stdout.read() if proc.stdout else b"").decode("utf-8", "replace")
            produced = [p for p in out_dir.iterdir() if p.is_file()]
            if not produced:
                msg = re.sub(r"\s+", " ", output).strip()[-300:]
                raise ConversionError("LibreOffice could not convert this file." + (f" ({msg})" if msg else ""))
            shutil.move(str(produced[0]), str(dst))
            return [dst]
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "office-host":
    sys.exit(office_host_main())
