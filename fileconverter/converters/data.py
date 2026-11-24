"""Spreadsheet and structured-data conversions: CSV, TSV, XLSX, XLS, ODS, JSON, XML, YAML, HTML/Markdown tables."""

from __future__ import annotations

import csv
import datetime as dt
import html as html_lib
import io
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..core.errors import ConversionError
from ..core.registry import Converter, JobContext
from ._util import html_document, infer_scalar, read_text, safe_sheet_title, write_text

log = logging.getLogger("fileconverter")

TABULAR_IN = ["csv", "tsv", "xlsx", "xlsm", "xls", "ods"]
TREE_FORMATS = ["json", "xml", "yaml"]
TABLE_OUT = ["csv", "tsv", "xlsx", "ods", "html", "md", "json", "xml", "yaml"]


@dataclass
class Sheet:
    name: str
    rows: list[list] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any(any(v not in (None, "") for v in row) for row in self.rows)


# ---------------------------------------------------------------------------
# value helpers
# ---------------------------------------------------------------------------
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$")


def infer_cell(value):
    """Type inference for text sources (CSV/TSV) going into typed spreadsheets."""
    if not isinstance(value, str):
        return value
    v = infer_scalar(value)
    if v is not value:
        return v
    s = value.strip()
    try:
        if _ISO_DATE.match(s):
            return dt.date.fromisoformat(s)
        if _ISO_DATETIME.match(s):
            return dt.datetime.fromisoformat(s.replace(" ", "T"))
    except ValueError:
        pass
    if s in ("TRUE", "FALSE", "true", "false", "True", "False"):
        return s.lower() == "true"
    return value


def cell_text(value) -> str:
    """Render a cell for text formats (CSV, HTML, Markdown)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return format(value, ".15g")
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def json_value(value):
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return int(value)
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    return value


def _trim(rows: list[list]) -> list[list]:
    """Remove trailing empty cells and rows."""
    out = []
    for row in rows:
        r = list(row)
        while r and r[-1] in (None, ""):
            r.pop()
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


# ---------------------------------------------------------------------------
# readers
# ---------------------------------------------------------------------------
csv.field_size_limit(2**31 - 1)


def read_csv(path: Path, delimiter: str | None) -> list[Sheet]:
    text = read_text(path).replace("\x00", "")
    if delimiter is None:
        sample = text[:65536]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = [row for row in reader]
    return [Sheet(path.stem if path.stem != "file" else "Sheet1", _trim(rows))]


def read_xlsx(path: Path) -> list[Sheet]:
    from openpyxl import load_workbook

    from .office import check_not_encrypted

    check_not_encrypted(path, "xlsx")
    try:
        wb = load_workbook(str(path), read_only=True, data_only=True)
    except Exception as exc:
        raise ConversionError("The Excel file could not be read. It may be damaged.", fatal=True) from exc
    try:
        sheets = []
        for ws in wb.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            sheets.append(Sheet(ws.title, _trim(rows)))
        return sheets
    finally:
        wb.close()


def read_xls(path: Path) -> list[Sheet]:
    import xlrd

    try:
        book = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:
        msg = str(exc).lower()
        if "encrypt" in msg or "password" in msg:
            raise ConversionError("This workbook is password-protected.", fatal=True) from exc
        raise ConversionError("The Excel 97-2003 file could not be read. It may be damaged.", fatal=True) from exc
    sheets = []
    try:
        for sh in book.sheets():
            rows = []
            for r in range(sh.nrows):
                row = []
                for cell in sh.row(r):
                    t, v = cell.ctype, cell.value
                    if t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        row.append(None)
                    elif t == xlrd.XL_CELL_NUMBER:
                        row.append(int(v) if float(v).is_integer() and abs(v) < 1e15 else v)
                    elif t == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate_as_datetime(v, book.datemode))
                        except Exception:
                            row.append(v)
                    elif t == xlrd.XL_CELL_BOOLEAN:
                        row.append(bool(v))
                    elif t == xlrd.XL_CELL_ERROR:
                        row.append(xlrd.error_text_from_code.get(v, "#ERROR"))
                    else:
                        row.append(v)
                rows.append(row)
            sheets.append(Sheet(sh.name, _trim(rows)))
    finally:
        book.release_resources()
    return sheets


def read_ods(path: Path) -> list[Sheet]:
    from odf import teletype
    from odf.namespaces import TABLENS
    from odf.opendocument import load
    from odf.table import Table

    try:
        doc = load(str(path))
    except Exception as exc:
        raise ConversionError("The OpenDocument spreadsheet could not be read.", fatal=True) from exc

    def cell_value(cell):
        vt = cell.getAttribute("valuetype")
        try:
            if vt in ("float", "percentage", "currency"):
                v = float(cell.getAttribute("value"))
                return int(v) if v.is_integer() and abs(v) < 1e15 else v
            if vt == "boolean":
                return (cell.getAttribute("booleanvalue") or "").lower() == "true"
            if vt == "date":
                s = cell.getAttribute("datevalue") or ""
                return dt.datetime.fromisoformat(s) if "T" in s else dt.date.fromisoformat(s)
        except (TypeError, ValueError):
            pass
        paragraphs = [teletype.extractText(p) for p in cell.childNodes if getattr(p, "qname", (None, None))[1] == "p"]
        text = "\n".join(paragraphs)
        return text if text else None

    def rows_of(node):
        for child in node.childNodes:
            qn = getattr(child, "qname", None)
            if qn == (TABLENS, "table-row"):
                yield child
            elif qn in ((TABLENS, "table-header-rows"), (TABLENS, "table-row-group"), (TABLENS, "table-rows")):
                yield from rows_of(child)

    sheets = []
    for table in doc.spreadsheet.getElementsByType(Table):
        rows: list[list] = []
        for tr in rows_of(table):
            row: list = []
            for cell in tr.childNodes:
                if getattr(cell, "qname", None) not in ((TABLENS, "table-cell"), (TABLENS, "covered-table-cell")):
                    continue
                repeat = int(cell.getAttribute("numbercolumnsrepeated") or 1)
                row.extend([cell_value(cell)] * min(repeat, 1024))  # trailing filler cells are trimmed below
            while row and row[-1] in (None, ""):
                row.pop()
            repeat_rows = int(tr.getAttribute("numberrowsrepeated") or 1)
            rows.extend([list(row) for _ in range(min(repeat_rows, 1000 if not row else 10000))])
            if len(rows) > 2_000_000:
                break
        sheets.append(Sheet(table.getAttribute("name") or f"Sheet{len(sheets) + 1}", _trim(rows)))
    return sheets


def read_html_tables(path: Path) -> list[Sheet]:
    from .document import read_html, soup_of

    soup = soup_of(read_html(path))
    sheets = []
    for i, table in enumerate(soup.find_all("table")):
        if table.find_parent("table") is not None:
            continue
        rows = []
        for tr in table.find_all("tr"):
            if tr.find_parent("table") is not table:
                continue
            row = []
            for c in tr.find_all(["td", "th"], recursive=False):
                text = re.sub(r"\s+", " ", c.get_text(" ")).strip()
                row.append(infer_scalar(text))
                try:
                    span = int(c.get("colspan", 1) or 1)
                except ValueError:
                    span = 1
                row.extend([None] * (min(span, 100) - 1))
            rows.append(row)
        caption = table.find("caption")
        name = caption.get_text(strip=True) if caption else f"Table {i + 1}"
        sheets.append(Sheet(name, _trim(rows)))
    if not sheets:
        # not fatal: another route (e.g. via PDF table detection) may still succeed
        raise ConversionError("No tables were found in this document.")
    return sheets


def load_tree(path: Path, fmt: str):
    """Load JSON/YAML/XML into Python objects."""
    text = read_text(path)
    try:
        if fmt == "json":
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                # JSON Lines: one JSON document per line
                items = [json.loads(line) for line in text.splitlines() if line.strip()]
                return items
        if fmt == "yaml":
            import yaml

            docs = [d for d in yaml.safe_load_all(text)]
            return docs[0] if len(docs) == 1 else docs
        if fmt == "xml":
            from defusedxml import ElementTree as DET

            root = DET.fromstring(text.encode("utf-8"))
            return {_local(root.tag): _xml_to_obj(root)}
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f"The {fmt.upper()} file is not valid: {str(exc)[:200]}", fatal=True) from exc
    raise ConversionError(f"Cannot read {fmt}")


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def _xml_to_obj(elem):
    d: dict = {}
    for k, v in elem.attrib.items():
        d["@" + _local(k)] = v
    groups: dict[str, list] = {}
    for child in elem:
        if not isinstance(child.tag, str):  # comments / processing instructions
            continue
        groups.setdefault(_local(child.tag), []).append(_xml_to_obj(child))
    for key, values in groups.items():
        d[key] = values[0] if len(values) == 1 else values
    text = (elem.text or "").strip()
    if d:
        if text:
            d["#text"] = text
        return d
    return text if text else None


# ---------------------------------------------------------------------------
# tree <-> table
# ---------------------------------------------------------------------------
def _flatten(obj, prefix: str = "", out: dict | None = None) -> dict:
    out = {} if out is None else out
    if isinstance(obj, dict):
        if not obj and prefix:
            out[prefix] = None
        for k, v in obj.items():
            key = str(k).lstrip("@") if str(k) != "#text" else "text"
            _flatten(v, f"{prefix}.{key}" if prefix else key, out)
    elif isinstance(obj, list):
        if all(not isinstance(x, (dict, list)) for x in obj):
            out[prefix or "value"] = "; ".join(cell_text(x) for x in obj)
        else:
            out[prefix or "value"] = json.dumps(obj, ensure_ascii=False, default=str)
    else:
        out[prefix or "value"] = obj
    return out


def records_to_rows(items: list) -> list[list]:
    if not items:
        return []
    if all(isinstance(x, dict) for x in items):
        flat = [_flatten(x) for x in items]
        header: list[str] = []
        seen = set()
        for rec in flat:
            for k in rec:
                if k not in seen:
                    seen.add(k)
                    header.append(k)
        return [header] + [[rec.get(h) for h in header] for rec in flat]
    if all(isinstance(x, list) for x in items):
        return [[v if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False, default=str) for v in row] for row in items]
    return [["value"]] + [[x if not isinstance(x, (dict, list)) else json.dumps(x, ensure_ascii=False, default=str)] for x in items]


def _find_records(obj):
    """Locate the most likely list of records inside a nested structure."""
    if isinstance(obj, list):
        return {"Sheet1": obj}
    if isinstance(obj, dict):
        lists = {k: v for k, v in obj.items() if isinstance(v, list) and v}
        if lists:
            return lists
        if len(obj) == 1:
            (key, inner), = obj.items()
            if isinstance(inner, (dict, list)):
                found = _find_records(inner)
                if found:
                    return found
        return {"Sheet1": [obj]}
    return {"Sheet1": [{"value": obj}]}


def tree_to_sheets(obj) -> list[Sheet]:
    groups = _find_records(obj)
    titles: set[str] = set()
    sheets = []
    for name, items in groups.items():
        items = items if isinstance(items, list) else [items]
        sheets.append(Sheet(safe_sheet_title(name, titles), records_to_rows(items)))
    return sheets


def _unique_headers(header: list) -> list[str]:
    out, seen = [], {}
    for i, h in enumerate(header):
        name = cell_text(h).strip() or f"column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        out.append(name)
    return out


def sheets_to_tree(sheets: list[Sheet]):
    def records(sheet: Sheet):
        if not sheet.rows:
            return []
        header = _unique_headers(sheet.rows[0])
        out = []
        for row in sheet.rows[1:]:
            rec = {}
            for i, h in enumerate(header):
                rec[h] = json_value(row[i]) if i < len(row) else None
            # keep cells beyond the header width
            for j in range(len(header), len(row)):
                rec[f"column_{j + 1}"] = json_value(row[j])
            out.append(rec)
        return out

    non_empty = [s for s in sheets if not s.is_empty()] or sheets[:1]
    if len(non_empty) == 1:
        return records(non_empty[0])
    return {s.name: records(s) for s in non_empty}


# ---------------------------------------------------------------------------
# writers
# ---------------------------------------------------------------------------
_XML_NAME_BAD = re.compile(r"[^\w.\-]", re.UNICODE)


def _xml_tag(name: str) -> str:
    tag = _XML_NAME_BAD.sub("_", str(name)) or "item"
    if not (tag[0].isalpha() or tag[0] == "_") or tag.lower().startswith("xml"):
        tag = "_" + tag
    return tag


def _xml_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return cell_text(value)


def obj_to_xml(obj, tag: str):
    import xml.etree.ElementTree as ET

    el = ET.Element(_xml_tag(tag))
    if isinstance(obj, dict):
        for k, v in obj.items():
            k = str(k)
            if k.startswith("@") and not isinstance(v, (dict, list)):
                el.set(_xml_tag(k[1:]), _xml_text(v))
            elif k == "#text":
                el.text = _xml_text(v)
            elif isinstance(v, list):
                for item in v:
                    el.append(obj_to_xml(item, k))
            else:
                el.append(obj_to_xml(v, k))
    elif isinstance(obj, list):
        for item in obj:
            el.append(obj_to_xml(item, "item"))
    else:
        el.text = _xml_text(obj)
    return el


def write_tree(obj, dst: Path, fmt: str) -> None:
    if fmt == "json":
        write_text(dst, json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n")
    elif fmt == "yaml":
        import yaml

        write_text(dst, yaml.safe_dump(_plain(obj), allow_unicode=True, sort_keys=False, default_flow_style=False))
    elif fmt == "xml":
        import xml.etree.ElementTree as ET

        if isinstance(obj, dict) and len(obj) == 1 and not str(next(iter(obj))).startswith("@"):
            (tag, inner), = obj.items()
            root = obj_to_xml(inner, tag) if not isinstance(inner, list) else obj_to_xml({tag: inner}, "root")
        elif isinstance(obj, list):
            root = obj_to_xml({"record": obj}, "root")
        else:
            root = obj_to_xml(obj, "root")
        ET.indent(root)
        data = ET.tostring(root, encoding="unicode")
        write_text(dst, '<?xml version="1.0" encoding="UTF-8"?>\n' + data + "\n")
    else:
        raise ConversionError(f"Cannot write {fmt}")


def _plain(obj):
    """Make objects YAML-safe (dates to ISO strings, tuples to lists)."""
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, (dt.datetime, dt.date, dt.time)):
        return obj.isoformat()
    return obj


def _sheet_path(dst: Path, sheet: Sheet, multi: bool) -> Path:
    if not multi:
        return dst
    from ..core.paths import safe_filename

    return dst.with_name(f"{dst.stem}_{safe_filename(sheet.name)}{dst.suffix}")


def write_delimited(sheets: list[Sheet], dst: Path, delimiter: str, ctx: JobContext) -> list[Path]:
    chosen = [s for s in sheets if not s.is_empty()] or sheets[:1]
    if ctx.options.sheets_mode == "first":
        chosen = chosen[:1]
    multi = len(chosen) > 1
    outputs = []
    encoding = "utf-8-sig" if ctx.options.csv_bom else "utf-8"
    for sheet in chosen:
        out = _sheet_path(dst, sheet, multi)
        with open(out, "w", encoding=encoding, newline="") as fh:
            writer = csv.writer(fh, delimiter=delimiter, lineterminator="\r\n")
            for row in sheet.rows:
                writer.writerow([cell_text(v) for v in row])
        outputs.append(out)
    return outputs


def _xlsx_value(value):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(value) > 32767:
            value = value[:32767]
    elif isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, default=str)[:32767]
    elif isinstance(value, dt.time) and value.tzinfo:
        value = value.replace(tzinfo=None)
    elif isinstance(value, dt.datetime) and value.tzinfo:
        value = value.replace(tzinfo=None)
    return value


def write_xlsx(sheets: list[Sheet], dst: Path, ctx: JobContext, header: bool = True) -> list[Path]:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook(write_only=True)
    titles: set[str] = set()
    bold = Font(bold=True)
    total = max(1, sum(len(s.rows) for s in sheets))
    done = 0
    for sheet in sheets:
        ws = wb.create_sheet(safe_sheet_title(sheet.name, titles))
        widths: dict[int, int] = {}
        for row in sheet.rows[:300]:
            for i, v in enumerate(row):
                widths[i] = max(widths.get(i, 0), min(60, len(cell_text(v))))
        for i, w in widths.items():
            ws.column_dimensions[get_column_letter(i + 1)].width = max(8, w + 2)
        if header and len(sheet.rows) > 1:
            ws.freeze_panes = "A2"
        for r, row in enumerate(sheet.rows):
            cells = []
            for v in row:
                v = _xlsx_value(v)
                cell = WriteOnlyCell(ws, value=v)
                if isinstance(v, str) and v.startswith("="):
                    cell.data_type = "s"  # keep text that looks like a formula as text
                if header and r == 0:
                    cell.font = bold
                if isinstance(v, dt.datetime):
                    cell.number_format = "yyyy-mm-dd hh:mm:ss" if v.time() != dt.time(0, 0) else "yyyy-mm-dd"
                elif isinstance(v, dt.date):
                    cell.number_format = "yyyy-mm-dd"
                cells.append(cell)
            ws.append(cells)
            done += 1
            if done % 2000 == 0:
                ctx.progress(0.3 + 0.6 * done / total, f"Writing row {done:,}")
    if not sheets:
        wb.create_sheet("Sheet1")
    wb.save(str(dst))
    return [dst]


def write_ods(sheets: list[Sheet], dst: Path, ctx: JobContext) -> list[Path]:
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    doc = OpenDocumentSpreadsheet()
    titles: set[str] = set()
    for sheet in sheets or [Sheet("Sheet1")]:
        table = Table(name=safe_sheet_title(sheet.name, titles))
        for row in sheet.rows:
            tr = TableRow()
            for v in row:
                if isinstance(v, bool):
                    tc = TableCell(valuetype="boolean", booleanvalue="true" if v else "false")
                    tc.addElement(P(text="TRUE" if v else "FALSE"))
                elif isinstance(v, (int, float)):
                    tc = TableCell(valuetype="float", value=str(v))
                    tc.addElement(P(text=cell_text(v)))
                elif isinstance(v, (dt.datetime, dt.date)):
                    tc = TableCell(valuetype="date", datevalue=v.isoformat())
                    tc.addElement(P(text=cell_text(v)))
                elif v is None or v == "":
                    tc = TableCell()
                else:
                    tc = TableCell(valuetype="string")
                    for line in cell_text(v).split("\n"):
                        tc.addElement(P(text=line))
                tr.addElement(tc)
            table.addElement(tr)
        doc.spreadsheet.addElement(table)
    doc.save(str(dst))
    return [dst]


def sheets_to_html_body(sheets: list[Sheet], header: bool = True) -> str:
    esc = html_lib.escape
    parts = []
    multi = len(sheets) > 1
    for sheet in sheets:
        if multi:
            parts.append(f"<h2>{esc(sheet.name)}</h2>")
        if not sheet.rows:
            parts.append("<p><em>(empty)</em></p>")
            continue
        width = max(len(r) for r in sheet.rows)
        parts.append("<table>")
        for r, row in enumerate(sheet.rows):
            tag = "th" if header and r == 0 else "td"
            cells = "".join(f"<{tag}>{esc(cell_text(v)).replace(chr(10), '<br>')}</{tag}>" for v in row + [None] * (width - len(row)))
            parts.append(f"<tr>{cells}</tr>")
        parts.append("</table>")
    return "\n".join(parts)


def sheets_to_markdown(sheets: list[Sheet]) -> str:
    def esc(v) -> str:
        return cell_text(v).replace("|", "\\|").replace("\r", "").replace("\n", "<br>")

    parts = []
    multi = len(sheets) > 1
    for sheet in sheets:
        if multi:
            parts.append(f"## {sheet.name}\n")
        if not sheet.rows:
            continue
        width = max(len(r) for r in sheet.rows)
        rows = [r + [None] * (width - len(r)) for r in sheet.rows]
        parts.append("| " + " | ".join(esc(v) or " " for v in rows[0]) + " |")
        parts.append("|" + "|".join(" --- " for _ in range(width)) + "|")
        for row in rows[1:]:
            parts.append("| " + " | ".join(esc(v) for v in row) + " |")
        parts.append("")
    return "\n".join(parts).strip() + "\n"


# ---------------------------------------------------------------------------
# converter
# ---------------------------------------------------------------------------
class DataConverter(Converter):
    name = "Built-in"

    def edges(self):
        edges = []
        for s in TABULAR_IN:
            for d in TABLE_OUT:
                if s != d:
                    edges.append((s, d, 1.0 if d not in ("ods",) else 2.0))
        for s in TREE_FORMATS:
            for d in TABLE_OUT:
                if s != d:
                    edges.append((s, d, 1.0 if d in TREE_FORMATS else 1.5))
        for d in ("csv", "tsv", "xlsx", "ods"):
            edges.append(("html", d, 2.5))
        # delimited text saved as .txt (tab, comma, semicolon or pipe separated)
        for d in ("csv", "tsv", "xlsx", "ods", "json"):
            edges.append(("txt", d, 2.0))
        return edges

    def read(self, src: Path, fmt: str, ctx: JobContext) -> list[Sheet]:
        if fmt in ("csv", "txt"):
            return read_csv(src, None)
        if fmt == "tsv":
            return read_csv(src, "\t")
        if fmt in ("xlsx", "xlsm"):
            return read_xlsx(src)
        if fmt == "xls":
            return read_xls(src)
        if fmt == "ods":
            return read_ods(src)
        if fmt == "html":
            return read_html_tables(src)
        if fmt in TREE_FORMATS:
            return tree_to_sheets(load_tree(src, fmt))
        raise ConversionError(f"Cannot read {fmt} as a table")

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        ctx.progress(0.05, "Reading data")
        if src_fmt in TREE_FORMATS and dst_fmt in TREE_FORMATS:
            obj = load_tree(src, src_fmt)
            ctx.progress(0.6, "Writing")
            write_tree(obj, dst, dst_fmt)
            return [dst]

        sheets = self.read(src, src_fmt, ctx)
        if src_fmt in ("csv", "tsv", "txt") and dst_fmt in ("xlsx", "ods"):
            sheets = [Sheet(s.name, [[infer_cell(v) for v in row] for row in s.rows]) for s in sheets]
        if all(s.is_empty() for s in sheets):
            raise ConversionError("The file does not contain any data.", fatal=True)
        if ctx.options.sheets_mode == "first" and dst_fmt not in ("csv", "tsv"):
            sheets = [next(s for s in sheets if not s.is_empty())]
        ctx.progress(0.3, "Writing")
        if dst_fmt == "csv":
            return write_delimited(sheets, dst, ctx.options.csv_delimiter, ctx)
        if dst_fmt == "tsv":
            return write_delimited(sheets, dst, "\t", ctx)
        if dst_fmt == "xlsx":
            return write_xlsx(sheets, dst, ctx)
        if dst_fmt == "ods":
            return write_ods(sheets, dst, ctx)
        if dst_fmt == "html":
            title = ctx.source_path.stem if ctx.source_path else src.stem
            write_text(dst, html_document(sheets_to_html_body([s for s in sheets if not s.is_empty()]), title))
            return [dst]
        if dst_fmt == "md":
            write_text(dst, sheets_to_markdown([s for s in sheets if not s.is_empty()]))
            return [dst]
        if dst_fmt in TREE_FORMATS:
            write_tree(sheets_to_tree(sheets), dst, dst_fmt)
            return [dst]
        raise ConversionError(f"Unsupported data conversion {src_fmt} -> {dst_fmt}")
