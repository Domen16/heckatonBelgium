"""Self-check for the generic data-table collector and the monthly market flags. No network, no writes, $0.
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_datasets
"""
import datetime as dt
import io
import zipfile

from . import datasets, markets

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def xlsx(rows: list[list], sheet="Monthly Prices") -> bytes:
    """A minimal workbook in the same shape as the Pink Sheet (shared strings, numbers, one sheet)."""
    strings, xml_rows = [], []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = chr(65 + c) + str(r)
            if v is None:
                continue
            if isinstance(v, str):
                strings.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
                                      f'<sheet name="Notes" sheetId="1" r:id="rId1"/>'
                                      f'<sheet name="{sheet}" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{m}">' + "".join(
            f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{m}"><sheetData/></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", f'<worksheet xmlns="{m}"><sheetData>{"".join(xml_rows)}'
                                               f'</sheetData></worksheet>')
    return b.getvalue()


CFG = {"format": "xlsx", "sheet": "Monthly Prices", "header_row": 3, "unit_row": 4, "first_data_row": 5,
       "period_column": 1, "period_format": "YYYYMmm", "keep_last": 3, "updated_pattern": "Updated on (.+)",
       "subject": "World Bank Pink Sheet", "dataset": "CMO monthly prices",
       "columns": {"Natural gas, Europe": {"predicate": "wb_natural_gas_europe", "unit": "USD/mmbtu",
                                           "unit_text": "($/mmbtu)"},
                   "Coal, Australian": {"predicate": "wb_coal_australia", "unit": "USD/t", "unit_text": "($/mt)"}}}
ROWS = [["World Bank Commodity Price Data (The Pink Sheet)"], ["Updated on December 02, 2026"],
        [None, "Crude oil, Brent", "Coal, Australian", "Natural gas, Europe"],
        [None, "($/bbl)", "($/mt)", "($/mmbtu)"],
        ["2026M08", 90.9, 135.2, 21.11], ["2026M09", 116.8, 147.1, 25.42], ["2026M10", 125, "…", 28.5],
        ["2026M11", 95.3, 146.4, 28.37], ["Note: monthly averages", None, None, None]]

rows = datasets.xlsx_rows(xlsx(ROWS), "Monthly Prices")
check("xlsx: the right sheet is read (not the first one)", rows[2][3] == "Natural gas, Europe", rows[2])
t = datasets.extract(rows, CFG)
check("only the last 3 months are kept", [r["period"] for r in t["records"]] == ["2026M09", "2026M10", "2026M11"],
      t["records"])
check("a non-number cell is skipped, not stored", len(t["claims"]) == 5 and t["problems"], (len(t["claims"]), t["problems"]))
gas = [c for c in t["claims"] if c["predicate"] == "wb_natural_gas_europe"]
check("values, units and month dates are exact",
      [c["value_num"] for c in gas] == [25.42, 28.5, 28.37] and gas[0]["unit"] == "USD/mmbtu"
      and gas[0]["happened_at"] == dt.datetime(2026, 9, 1, tzinfo=dt.timezone.utc), gas[:1])
check("the publication date is read from the sheet", t["published_at"] == dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc),
      t["published_at"])
check("same file -> same extracted table (so re-runs are 'unchanged')",
      datasets.extract(datasets.xlsx_rows(xlsx(ROWS), "Monthly Prices"), CFG)["records"] == t["records"])

bad = [r[:] for r in ROWS]
bad[2] = [None, "Crude oil, Brent", "Coal, Australian", "Natural gas, EU"]
try:
    datasets.extract(datasets.xlsx_rows(xlsx(bad), "Monthly Prices"), CFG)
    check("a renamed column stops the run", False)
except ValueError as e:
    check("a renamed column stops the run", "layout changed" in str(e), e)
bad = [r[:] for r in ROWS]
bad[3] = [None, "($/bbl)", "($/mt)", "(EUR/MWh)"]
try:
    datasets.extract(datasets.xlsx_rows(xlsx(bad), "Monthly Prices"), CFG)
    check("a changed unit stops the run", False)
except ValueError as e:
    check("a changed unit stops the run", "unit" in str(e), e)
try:
    datasets.xlsx_rows(xlsx(ROWS, sheet="Prices"), "Monthly Prices")
    check("a missing sheet is an error", False)
except ValueError as e:
    check("a missing sheet is an error", "not found" in str(e), e)

csv_cfg = {**CFG, "format": "csv", "header_row": 1, "unit_row": None, "first_data_row": 2, "period_format": "YYYY-MM",
           "columns": {"gas": {"predicate": "wb_natural_gas_europe", "unit": "USD/mmbtu"}}}
c = datasets.extract(datasets.csv_rows(b"month,gas\n2026-10,28.5\n2026-11,\n"), csv_cfg)
check("csv with the same mapping", [x["value_num"] for x in c["claims"]] == [28.5] and len(c["records"]) == 2, c)

# monthly flags
calm = [10.0 + (i % 3) * 0.2 for i in range(24)]
f = markets.judge_month(dt.date(2026, 11, 1), 10.3, 1, 1, calm)
check("a normal month gets no flag", f == [], f)
f = markets.judge_month(dt.date(2026, 11, 1), 16.0, 1, 1, calm)
check("a month far above 24 months -> high_anomaly and big_move",
      {x["flag"] for x in f} == {"high_anomaly", "big_move"}, [(x["flag"], x["severity"]) for x in f])
f = markets.judge_month(dt.date(2026, 11, 1), 12.5, 1, 1, [10.0] * 5)
check("+25% with a short history -> big_move only (notable)",
      [(x["flag"], x["severity"]) for x in f] == [("big_move", "notable")], f)
f = markets.judge_month(dt.date(2026, 10, 1), 28.5, 1, 1, [21.11, 25.42])
check("Pink Sheet gas Sep->Oct (+12%) is not a big move", f == [], f)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
