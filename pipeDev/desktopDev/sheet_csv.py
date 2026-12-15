"""Excel spreadsheets -> CSV files ShotGrid's importer takes (pipingHot,
user 2026-12-02: "drag and drop EXL spread sheets that the tool converts
into shotgrid friendly CSV - shot grid is very particular about this").

No Qt and no Excel library: .xlsx is read with the standard library (it's
zipped XML), so it runs on the plain Python pipingHot ships with, and on
mayapy. Old .xls files are refused with how to fix it (Save As .xlsx).

What "ShotGrid friendly" means here (ShotGrid's CSV import):
- one header row, first; every column named, names unique, on one line;
- header names matching the site's field names where we can tell (so the
  importer maps them itself): "shot" -> "Shot Code" for Shots, etc.;
- no empty rows or columns, no stray spaces, no line breaks in cells;
- dates as YYYY-MM-DD, whole numbers without ".0", ticks as true/false;
- several values for a multi-entity field separated by commas;
- UTF-8 without a BOM (a BOM ends up inside the first column's name).
Each sheet with data becomes its own CSV next to the spreadsheet, never
replacing a file (…_shotgrid.csv, …_shotgrid_2.csv, ...).
"""
import csv
import datetime
import os
import re
import zipfile
from xml.etree import ElementTree

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
READS = (".xlsx", ".xlsm", ".csv")

# Excel's built-in number formats that are dates / times.
_DATE_FORMATS = set(range(14, 18)) | {22} | set(range(27, 32)) | set(range(36, 37)) \
    | set(range(50, 59))
_TIME_FORMATS = {18, 19, 20, 21, 45, 46, 47}

# Header names people use -> ShotGrid field codes, per entity (lower case,
# letters and numbers only). The site's own display names and codes match
# anyway; these are the extra everyday words.
ALIASES = {
    "Shot": {"shot": "code", "shotname": "code", "shotcode": "code", "name": "code",
             "seq": "sg_sequence", "sequencename": "sg_sequence",
             "in": "sg_cut_in", "cutin": "sg_cut_in", "framein": "sg_cut_in",
             "out": "sg_cut_out", "cutout": "sg_cut_out", "frameout": "sg_cut_out",
             "frames": "sg_cut_duration", "duration": "sg_cut_duration",
             "length": "sg_cut_duration", "status": "sg_status_list",
             "notes": "description"},
    "Asset": {"asset": "code", "assetname": "code", "name": "code",
              "type": "sg_asset_type", "assettype": "sg_asset_type",
              "status": "sg_status_list", "notes": "description"},
    "Sequence": {"sequence": "code", "seq": "code", "name": "code",
                 "status": "sg_status_list", "notes": "description"},
    "Task": {"task": "content", "taskname": "content", "name": "content",
             "assignee": "task_assignees", "assignees": "task_assignees",
             "artist": "task_assignees", "artists": "task_assignees",
             "start": "start_date", "due": "due_date", "duedate": "due_date",
             "end": "due_date", "status": "sg_status_list", "link": "entity",
             "shot": "entity", "asset": "entity", "department": "step", "step": "step"},
    "HumanUser": {"name": "name", "fullname": "name", "email": "email",
                  "studentnumber": "sg_rmit_id", "studentid": "sg_rmit_id",
                  "rmitid": "sg_rmit_id", "snumber": "sg_rmit_id", "login": "login"},
}
ENTITIES = (("Shots", "Shot"), ("Assets", "Asset"), ("Sequences", "Sequence"),
            ("Tasks", "Task"), ("People", "HumanUser"))
MULTI_SPLIT = re.compile(r"\s*(?:[;\n|]|,)\s*")


class SheetError(Exception):
    """A message for the user (unreadable or unsupported file)."""


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def read_book(path):
    """[(sheet name, rows)] with rows as lists of Python values (str, int,
    float, bool, datetime.date / datetime.datetime / datetime.time, None)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xls":
        raise SheetError("%s is an old Excel file (.xls). Open it in Excel and Save As "
                         "Excel Workbook (.xlsx), then drop that." % os.path.basename(path))
    if ext == ".csv":
        return [(os.path.splitext(os.path.basename(path))[0], _read_csv(path))]
    if ext not in READS:
        raise SheetError("%s isn't a spreadsheet (.xlsx or .csv)." % os.path.basename(path))
    try:
        book = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise SheetError("Couldn't open %s as an Excel workbook (%s). If it's open in "
                         "Excel, save it first." % (os.path.basename(path), e))
    with book:
        names = book.namelist()
        strings = _shared_strings(book) if "xl/sharedStrings.xml" in names else []
        date_styles, time_styles = _styles(book) if "xl/styles.xml" in names else (set(), set())
        wb = ElementTree.fromstring(book.read("xl/workbook.xml"))
        pr = wb.find("m:workbookPr", NS)
        epoch = (datetime.datetime(1904, 1, 1) if pr is not None and
                 pr.get("date1904") in ("1", "true") else datetime.datetime(1899, 12, 30))
        rels = ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        target = dict((r.get("Id"), r.get("Target")) for r in rels.findall("rel:Relationship", NS))
        sheets = []
        for sheet in wb.find("m:sheets", NS).findall("m:sheet", NS):
            if sheet.get("state") in ("hidden", "veryHidden"):
                continue
            where = target.get(sheet.get("{%s}id" % NS["r"])) or ""
            where = where.lstrip("/")
            where = where if where.startswith("xl/") else "xl/" + where
            if where not in names:
                continue
            rows = _sheet_rows(book.read(where), strings, date_styles, time_styles, epoch)
            sheets.append((sheet.get("name"), rows))
    return sheets


def _read_csv(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [list(r) for r in csv.reader(text.splitlines(), dialect)]


def _text(node):
    """All the text in a string item, rich text runs included."""
    return "".join(t.text or "" for t in node.iter("{%s}t" % NS["m"]))


def _shared_strings(book):
    root = ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
    return [_text(si) for si in root.findall("m:si", NS)]


def _is_date_code(code):
    code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code or "").lower()
    return bool(re.search(r"[dy]", code)) or bool(re.search(r"m", code) and
                                                  not re.search(r"[hs]", code))


def _styles(book):
    """(style indexes that are dates, style indexes that are times only)."""
    root = ElementTree.fromstring(book.read("xl/styles.xml"))
    custom = {}
    fmts = root.find("m:numFmts", NS)
    if fmts is not None:
        for f in fmts.findall("m:numFmt", NS):
            custom[int(f.get("numFmtId"))] = f.get("formatCode") or ""
    dates, times = set(), set()
    xfs = root.find("m:cellXfs", NS)
    for i, xf in enumerate(xfs.findall("m:xf", NS) if xfs is not None else []):
        fid = int(xf.get("numFmtId") or 0)
        if fid in _DATE_FORMATS or (fid in custom and _is_date_code(custom[fid])):
            dates.add(i)
        elif fid in _TIME_FORMATS or (fid in custom and re.search(r"[hs]", re.sub(
                r'"[^"]*"|\[[^\]]*\]', "", custom[fid]).lower())):
            times.add(i)
    return dates, times


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _sheet_rows(xml, strings, date_styles, time_styles, epoch):
    root = ElementTree.fromstring(xml)
    data = root.find("m:sheetData", NS)
    rows = []
    for row in data.findall("m:row", NS) if data is not None else []:
        index = int(row.get("r") or len(rows) + 1) - 1
        while len(rows) < index:
            rows.append([])
        values = []
        for c in row.findall("m:c", NS):
            col = _col(c.get("r")) if c.get("r") else len(values)
            while len(values) < col:
                values.append(None)
            values.append(_value(c, strings, date_styles, time_styles, epoch))
        rows.append(values)
    return rows


def _value(c, strings, date_styles, time_styles, epoch):
    kind = c.get("t") or "n"
    v = c.find("m:v", NS)
    raw = v.text if v is not None else None
    if kind == "inlineStr":
        node = c.find("m:is", NS)
        return _text(node) if node is not None else ""
    if raw is None:
        return None
    if kind == "s":
        return strings[int(raw)]
    if kind in ("str", "e"):
        return raw if kind == "str" else None          # errors (#N/A...) -> empty
    if kind == "b":
        return raw == "1"
    number = float(raw)
    style = int(c.get("s") or 0)
    if style in date_styles:
        when = epoch + datetime.timedelta(days=number)
        if number == int(number):
            return when.date()
        return when.replace(microsecond=0)
    if style in time_styles:
        return (datetime.datetime(2000, 1, 1) + datetime.timedelta(days=number % 1)).time() \
            .replace(microsecond=0)
    return int(number) if number == int(number) and abs(number) < 1e15 else number


# ---------------------------------------------------------------------------
# Cleaning for ShotGrid
# ---------------------------------------------------------------------------

def _key(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def field_names(schema, entity):
    """{matching key: (display name, field code, data type)} from a
    schema_field_read(entity) result, plus the everyday aliases."""
    out = {}
    for code, props in (schema or {}).items():
        name = props.get("name", {}).get("value") or code
        dtype = props.get("data_type", {}).get("value") or ""
        for k in (_key(name), _key(code), _key(code[3:]) if code.startswith("sg_") else None):
            if k and k not in out:
                out[k] = (name, code, dtype)
    by_code = dict((v[1], v) for v in out.values())
    for alias, code in ALIASES.get(entity, {}).items():
        if _key(alias) not in out and code in by_code:
            out[_key(alias)] = by_code[code]
    return out


def cell(value, multi=False):
    """One value as ShotGrid's importer wants it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S") if value.time() != datetime.time() \
            else value.strftime("%Y-%m-%d")
    if isinstance(value, datetime.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, float):
        return str(int(value)) if value == int(value) else repr(value)
    if isinstance(value, int):
        return str(value)
    text = str(value).replace(" ", " ").replace("​", "")
    text = text.replace("‘", "'").replace("’", "'") \
        .replace("“", '"').replace("”", '"')
    if multi:
        parts = [p for p in MULTI_SPLIT.split(text.strip()) if p]
        return ", ".join(parts)
    return re.sub(r"\s+", " ", text).strip()


def clean(rows, fields=None):
    """(header, rows, notes, problems) for one sheet. fields from
    field_names(), or None to keep the sheet's own column names. Problems
    stop the CSV being written (ShotGrid would refuse it)."""
    notes, problems = [], []
    rows = [list(r) for r in rows]
    width = max((len(r) for r in rows), default=0)
    rows = [r + [None] * (width - len(r)) for r in rows]
    filled = [i for i, r in enumerate(rows) if any(cell(v) for v in r)]
    if not filled:
        return [], [], ["empty"], []
    start = filled[0]
    if start:
        notes.append("Skipped %d empty row(s) above the header." % start)
    header_row, body = rows[start], rows[start + 1:]
    used = [c for c in range(width)
            if cell(header_row[c]) or any(cell(r[c]) for r in body)]
    dropped_empty = width - len(used)
    if dropped_empty:
        notes.append("Dropped %d empty column(s)." % dropped_empty)
    header, multi, mapped = [], [], []
    for c in used:
        name = cell(header_row[c])
        if not name:
            problems.append("Column %s has values but no header: name it (or delete it) in "
                            "the spreadsheet." % _letters(c))
            header.append("")
            multi.append(False)
            continue
        match = (fields or {}).get(_key(name))
        if match:
            if match[0] != name:
                mapped.append("%s -> %s" % (name, match[0]))
            header.append(match[0])
            multi.append(match[2] == "multi_entity")
        else:
            header.append(name)
            multi.append(False)
    if mapped:
        notes.append("Renamed to ShotGrid's field names: %s." % "; ".join(mapped))
    if fields:
        unknown = [h for h in header if h and _key(h) not in fields]
        if unknown:
            notes.append("Not ShotGrid fields on this site (ShotGrid will ask you to map or "
                         "skip them): %s." % ", ".join(unknown))
    seen = {}
    for h in header:
        if h:
            seen[h.lower()] = seen.get(h.lower(), 0) + 1
    twice = [h for h, n in seen.items() if n > 1]
    if twice:
        problems.append("Two columns would both be '%s': ShotGrid needs each once. Rename or "
                        "remove one in the spreadsheet." % "', '".join(twice))
    out, blank = [], 0
    for r in body:
        values = [cell(r[c], multi[i]) for i, c in enumerate(used)]
        if any(values):
            out.append(values)
        else:
            blank += 1
    if blank:
        notes.append("Dropped %d empty row(s)." % blank)
    first = header.index(next((h for h in header if h), "")) if any(header) else 0
    missing = [i + 2 + start for i, row in enumerate(out) if not row[first]]
    if missing and fields:
        notes.append("Row(s) %s have no %s: ShotGrid can't name those."
                     % (_rows(missing), header[first]))
    return header, out, notes, problems


def _letters(c):
    s = ""
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        s = chr(65 + r) + s
    return s


def _rows(numbers, limit=10):
    shown = ", ".join(str(n) for n in numbers[:limit])
    return shown + (" and %d more" % (len(numbers) - limit) if len(numbers) > limit else "")


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def out_path(source, sheet=None, several=False, folder=None):
    """<name>[_<sheet>]_shotgrid.csv beside the source, never an existing file."""
    stem = os.path.splitext(os.path.basename(source))[0]
    if several and sheet:
        stem += "_" + re.sub(r"[^A-Za-z0-9_-]+", "_", sheet).strip("_")
    folder = folder or os.path.dirname(os.path.abspath(source))
    path = os.path.join(folder, stem + "_shotgrid.csv")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s_shotgrid_%d.csv" % (stem, n))
        n += 1
    return path


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)
    return path


def convert(path, fields=None, folder=None, log=print):
    """Every sheet with data in path -> a ShotGrid CSV. Returns
    [{sheet, csv (or None), header, rows, notes, problems}]."""
    sheets = read_book(path)
    results = []
    with_data = [(n, r) for n, r in sheets if any(cell(v) for row in r for v in row)]
    for name, rows in with_data:
        header, body, notes, problems = clean(rows, fields)
        result = {"sheet": name, "csv": None, "header": header, "rows": body,
                  "notes": notes, "problems": problems}
        if not problems and header:
            result["csv"] = write_csv(out_path(path, name, len(with_data) > 1, folder),
                                      header, body)
        results.append(result)
        log("%s%s: %s" % (os.path.basename(path), " [%s]" % name if len(with_data) > 1 else "",
                          ("%d rows -> %s" % (len(body), result["csv"])) if result["csv"]
                          else "not written: " + " ".join(problems)))
        for n in notes:
            log("  " + n)
    if not with_data:
        log("%s: no data in any sheet." % os.path.basename(path))
    return results
