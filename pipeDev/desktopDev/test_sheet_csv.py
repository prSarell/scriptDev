# pipingHot: Excel spreadsheets -> ShotGrid-friendly CSV (sheet_csv.py).
# Builds a real .xlsx (zipped XML, as Excel saves it) so no Excel is needed.
# Run: python test_sheet_csv.py (or mayapy)
import csv
import datetime
import os
import shutil
import sys
import tempfile
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheet_csv

ok = []


def check(label, cond):
    ok.append(bool(cond))
    print("PASS" if cond else "FAIL", label)


def raises(fn):
    try:
        fn()
    except sheet_csv.SheetError:
        return True
    return False


M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def xlsx(path, sheets, strings, hidden=()):
    """sheets: [(name, sheetData xml)]."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", '<workbook %s %s><sheets>%s</sheets></workbook>' % (M, R, "".join(
            '<sheet name="%s" sheetId="%d" r:id="rId%d"%s/>'
            % (n, i + 1, i + 1, ' state="hidden"' if n in hidden else "")
            for i, (n, _) in enumerate(sheets))))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'relationships">%s</Relationships>' % "".join(
                       '<Relationship Id="rId%d" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1)
                       for i in range(len(sheets))))
        z.writestr("xl/sharedStrings.xml", "<sst %s>%s</sst>" % (M, "".join(
            "<si><t>%s</t></si>" % s if "|" not in s else
            "<si>%s</si>" % "".join("<r><t>%s</t></r>" % p for p in s.split("|"))
            for s in strings)))
        # style 0 general, 1 a date (built-in 14), 2 a custom date, 3 a time
        z.writestr("xl/styles.xml", '<styleSheet %s><numFmts><numFmt numFmtId="164" '
                   'formatCode="dd/mm/yyyy"/></numFmts><cellXfs><xf numFmtId="0"/>'
                   '<xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="20"/></cellXfs>'
                   '</styleSheet>' % M)
        for i, (_, data) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1),
                       "<worksheet %s><sheetData>%s</sheetData></worksheet>" % (M, data))


def s(ref, i):
    return '<c r="%s" t="s"><v>%d</v></c>' % (ref, i)


tmp = tempfile.mkdtemp(prefix="sheet_csv_")
strings = [" Shot ", "Cut In", "Due", "Artists", "Notes", "  SEQ010_010 ", "tidy   me\nplease",
           "Ann; Bob", "Sequence", "SEQ010_020", "fancy “quotes”| rich run",
           "Secret", "Complete"]
# Row 1 empty; header on row 2; column D empty; F has a header (Complete).
data = ("<row r='2'>%s%s%s%s%s%s%s</row>" % (s("A2", 0), s("B2", 1), s("C2", 2), s("E2", 3),
                                            s("F2", 4), s("G2", 8), s("H2", 12))
        + "<row r='3'>%s<c r='B3'><v>1001</v></c><c r='C3' s='1'><v>46388</v></c>%s%s%s"
          "<c r='H3' t='b'><v>1</v></c></row>" % (s("A3", 5), s("E3", 7), s("F3", 6), s("G3", 8))
        + "<row r='4'/>"
        + "<row r='5'>%s<c r='B5'><v>1009.0</v></c><c r='C5' s='2'><v>46400.5</v></c>%s"
          "<c r='G5' t='inlineStr'><is><t>SEQ010</t></is></c><c r='H5' t='b'><v>0</v></c></row>"
          % (s("A5", 9), s("F5", 10))
        + "<row r='6'><c r='B6' t='e'><v>#N/A</v></c></row>")
book = os.path.join(tmp, "shot list.xlsx")
xlsx(book, [("Shots", data), ("Hidden", "<row r='1'>%s</row>" % s("A1", 11)),
            ("Empty", "")], strings, hidden=("Hidden",))

sheets = sheet_csv.read_book(book)
check("hidden sheets left out; visible ones read in order",
      [n for n, _ in sheets] == ["Shots", "Empty"])
rows = sheets[0][1]
check("dates from built-in and custom formats; numbers; ticks; rich text; inline strings",
      rows[2][2] == datetime.date(2027, 1, 1) and rows[4][2] == datetime.datetime(2027, 1, 13, 12)
      and rows[2][1] == 1001 and rows[2][7] is True and rows[4][5] == "fancy “quotes” rich run"
      and rows[4][6] == "SEQ010")

# The site's Shot fields (what schema_field_read("Shot") gives, cut down)
schema = {
    "code": {"name": {"value": "Shot Code"}, "data_type": {"value": "text"}},
    "sg_cut_in": {"name": {"value": "Cut In"}, "data_type": {"value": "number"}},
    "sg_sequence": {"name": {"value": "Sequence"}, "data_type": {"value": "entity"}},
    "description": {"name": {"value": "Description"}, "data_type": {"value": "text"}},
    "sg_artists": {"name": {"value": "Artists"}, "data_type": {"value": "multi_entity"}},
}
fields = sheet_csv.field_names(schema, "Shot")
header, body, notes, problems = sheet_csv.clean(rows, fields)
check("header: site names (Shot -> Shot Code, Notes -> Description), empty column gone",
      header == ["Shot Code", "Cut In", "Due", "Artists", "Description", "Sequence", "Complete"]
      and not problems)
check("values: trimmed, one line, YYYY-MM-DD, no .0, commas between several, true/false",
      body[0] == ["SEQ010_010", "1001", "2027-01-01", "Ann, Bob", "tidy me please", "Sequence",
                  "true"]
      and body[1] == ["SEQ010_020", "1009", "2027-01-13 12:00:00", "", 'fancy "quotes" rich run',
                      "SEQ010", "false"])
check("empty rows and error cells dropped, and said",
      len(body) == 2 and any("empty row" in n for n in notes)
      and any("empty column" in n for n in notes))
check("columns that aren't ShotGrid fields are named for the user",
      any("Due" in n and "Complete" in n and "map or skip" in n for n in notes))

results = sheet_csv.convert(book, fields, log=lambda *_: None)
out = results[0]["csv"]
check("one CSV per sheet with data, beside the spreadsheet",
      len(results) == 1 and out == os.path.join(tmp, "shot list_shotgrid.csv"))
raw = open(out, "rb").read()
check("UTF-8 without a BOM, quoted where needed", not raw.startswith(b"\xef\xbb\xbf")
      and list(csv.reader(open(out, encoding="utf-8")))[1][3] == "Ann, Bob")
again = sheet_csv.convert(book, fields, log=lambda *_: None)[0]["csv"]
check("never replaces a file: the second goes to _shotgrid_2", again.endswith("_shotgrid_2.csv")
      and open(out, "rb").read() == raw)

# Problems ShotGrid would refuse: stop, and say how to fix
bad = [["Shot", "", "shot"], ["A", "x", "B"]]
_, _, _, problems = sheet_csv.clean(bad, fields)
check("a column with values but no header, and a name twice, are refused",
      any("Column B" in p for p in problems) and any("each once" in p for p in problems))
check("without a site (no fields) the sheet's own names are kept",
      sheet_csv.clean([["Shot", "Frames"], ["a", 3]])[0] == ["Shot", "Frames"])
check(".xls and other files refused with what to do",
      raises(lambda: sheet_csv.read_book(os.path.join(tmp, "old.xls")))
      and raises(lambda: sheet_csv.read_book(os.path.join(tmp, "notes.txt"))))
with open(os.path.join(tmp, "list.csv"), "w", encoding="cp1252") as f:
    f.write("Name;Email\nZoë;zoe@x.com\n")
check("a CSV from Excel (; and cp1252) is read too",
      sheet_csv.read_book(os.path.join(tmp, "list.csv"))[0][1] == [["Name", "Email"],
                                                                   ["Zoë", "zoe@x.com"]])
people = sheet_csv.field_names({"sg_rmit_id": {"name": {"value": "RMIT ID"},
                                               "data_type": {"value": "text"}}}, "HumanUser")
check("everyday words: 'Student number' -> RMIT ID for people",
      sheet_csv.clean([["Student number"], ["s1234567"]], people)[0] == ["RMIT ID"])

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d/%d passed" % (sum(ok), len(ok)))
sys.exit(0 if all(ok) else 1)
