import os
import re
import json
import zipfile
import sqlite3
import xml.etree.ElementTree as ET
import importlib.metadata
import pandas as pd

EXCEL_PATH = os.path.join("data", "Marico_Synthetic_Data_Final_Excel_Data.xlsx")
DATA_DIR = "data"
CSV_DIR = os.path.join(DATA_DIR, "csv")
JSON_DIR = os.path.join(DATA_DIR, "json")
DB_PATH = os.path.join(DATA_DIR, "marico_gt.db")

os.makedirs(CSV_DIR, exist_ok=True)
os.makedirs(JSON_DIR, exist_ok=True)


def col_to_idx(col_str):
    idx = 0
    for ch in col_str:
        idx = idx * 26 + (ord(ch.upper()) - ord('A') + 1)
    return idx - 1


def parse_xlsx(path):
    ns = {
        "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    sheets = {}
    with zipfile.ZipFile(path, "r") as z:
        # 1. Shared strings
        shared_strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            ss_root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("main:si", ns):
                texts = [t.text or "" for t in si.findall(".//main:t", ns)]
                shared_strings.append("".join(texts))

        # 2. Workbook relationships
        rels_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_map = {}
        for rel in rels_root:
            rel_map[rel.attrib["Id"]] = rel.attrib["Target"]

        # 3. Workbook sheets
        wb_root = ET.fromstring(z.read("xl/workbook.xml"))
        sheet_infos = []
        for sh in wb_root.findall(".//main:sheet", ns):
            name = sh.attrib["name"]
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = rel_map[rid]
            if not target.startswith("xl/"):
                target = "xl/" + target.lstrip("/")
            sheet_infos.append((name, target))

        # 4. Parse each worksheet
        for name, target in sheet_infos:
            ws_root = ET.fromstring(z.read(target))
            rows_data = []
            max_col = 0
            for row in ws_root.findall(".//main:sheetData/main:row", ns):
                row_dict = {}
                for c in row.findall("main:c", ns):
                    ref = c.attrib.get("r", "")
                    m = re.match(r"([A-Za-z]+)", ref)
                    c_idx = col_to_idx(m.group(1)) if m else len(row_dict)
                    max_col = max(max_col, c_idx + 1)
                    ctype = c.attrib.get("t", "")
                    v_el = c.find("main:v", ns)
                    is_el = c.find("main:is", ns)
                    val = None
                    if ctype == "s" and v_el is not None and v_el.text is not None:
                        val = shared_strings[int(v_el.text)]
                    elif ctype == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.findall(".//main:t", ns))
                    elif ctype == "b" and v_el is not None:
                        val = bool(int(v_el.text))
                    elif v_el is not None and v_el.text is not None:
                        raw = v_el.text
                        if ctype == "str":
                            val = raw
                        else:
                            try:
                                if "." in raw or "e" in raw.lower():
                                    fval = float(raw)
                                    val = int(fval) if fval.is_integer() else fval
                                else:
                                    val = int(raw)
                            except ValueError:
                                val = raw
                    row_dict[c_idx] = val
                rows_data.append(row_dict)

            if not rows_data:
                sheets[name] = pd.DataFrame()
                continue

            matrix = []
            for r in rows_data:
                matrix.append([r.get(i, None) for i in range(max_col)])

            header = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(matrix[0])]
            df = pd.DataFrame(matrix[1:], columns=header)
            # Drop completely empty rows
            df = df.dropna(how="all").reset_index(drop=True)
            sheets[name] = df

    return sheets


sheets = parse_xlsx(EXCEL_PATH)
print("Found sheets:", list(sheets.keys()))

conn = sqlite3.connect(DB_PATH)
for name, df in sheets.items():
    csv_path = os.path.join(CSV_DIR, f"{name}.csv")
    json_path = os.path.join(JSON_DIR, f"{name}.json")
    df.to_csv(csv_path, index=False)
    df.to_json(json_path, orient="records", indent=2, force_ascii=False)
    df.to_sql(name, conn, if_exists="replace", index=False)

    print(f"\n==================== SHEET: {name} ====================")
    print(f"Shape: {df.shape}")
    print("Columns:", list(df.columns))
    if name.upper() in ("README", "PRODUCT_MASTER", "CALL_SCENARIOS"):
        print(df.to_string())
    else:
        nulls = df.isnull().sum()
        print("Nulls:\n", nulls[nulls > 0] if (nulls > 0).any() else "None")
        print("Sample 5 rows:\n", df.head(5).to_string())

conn.close()

pkgs = sorted([d.metadata["Name"] for d in importlib.metadata.distributions() if d.metadata.get("Name")])
print("\n==================== INSTALLED PACKAGES IN mtech_env ====================")
print(", ".join(pkgs))
