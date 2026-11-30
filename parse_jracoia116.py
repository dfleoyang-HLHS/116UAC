"""116 學年度離島及原住民聯合保送甄試（離原聯保）簡章校系分則 → CSV。

116 簡章版面與 115 不同：每個保送校系是一個獨立表格區塊，但表格擷取的欄數、列切分不穩
（例如「保送縣市」的值被拆到上下兩列），所以改用文字座標：以左側標籤（族語別、保送縣市、
身分別、招生名額、校系代碼、備註）與表頭欄位位置定位每個值。輸出欄位與 115 年 CSV 完全相同。

用法：uv run --with pdfplumber --no-binary-package charset-normalizer python parse_jracoia116.py <簡章.pdf> <學年度> [輸出csv]
"""
import csv
import re
import sys
import unicodedata
from pathlib import Path

import pdfplumber

PDF, YEAR = Path(sys.argv[1]), sys.argv[2]
OUT = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).parent / f"{YEAR}離原聯保_校系分則.csv"
SUBJ = ["國文", "英文", "數學A", "數學B", "社會", "自然"]
CODE = re.compile(r"^[A-Z]{3}\d{2}$")
CJK = r"[一-鿿，；。、：（）()\-]"


def nz(s):
    # 只把 CJK 相容表意字（外觀相同、編碼不同）轉成標準字，全形標點保持原樣（與 115 年程式一致）
    return "".join(unicodedata.normalize("NFKC", c) if 0xF900 <= ord(c) <= 0xFAFF or 0x2F00 <= ord(c) <= 0x2FDF else c for c in (s or ""))


def words_of(crop):
    out = []
    for w in crop.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False):
        w["t"] = nz(w["text"])            # 與 115 相同：只轉 CJK 相容字，全形標點（，：；（））保持原樣
        w["xc"] = (w["x0"] + w["x1"]) / 2
        w["yc"] = (w["top"] + w["bottom"]) / 2
        out.append(w)
    return out


def lines_of(ws, tol=3.0):
    """依 y 由上而下分行；每行內依 x 排序。"""
    ws = sorted(ws, key=lambda w: (w["yc"], w["x0"]))
    rows = []
    for w in ws:
        if rows and abs(rows[-1][0] - w["yc"]) <= tol:
            rows[-1][1].append(w)
        else:
            rows.append([w["yc"], [w]])
    return [(yc, sorted(r, key=lambda w: w["x0"])) for yc, r in rows]


def join_cjk(parts):
    s = "".join(parts)
    return re.sub(rf"(?<={CJK})\s+(?={CJK})", "", s).strip()


def parse_block(crop):
    ws = words_of(crop)
    lab = {}
    for w in ws:
        if w["t"] in ("族語別", "保送縣市", "身分別", "招生名額", "校系代碼", "備註") and w["t"] not in lab and w["x0"] < crop.bbox[0] + 70:
            lab[w["t"]] = w
    if "校系代碼" not in lab or "族語別" not in lab:
        return None
    rec = {"std": {}, "w": {}, "tie": [], "note": "", "pct": "", "sk": [], "skpct": ""}
    top_body = lab["族語別"]["top"] - 1
    five = [lab[k] for k in ("族語別", "保送縣市", "身分別", "招生名額", "校系代碼") if k in lab]
    lab_x1 = max(w["x1"] for w in five)

    # 備註文字從「1.需求專長」那一行開始（比「備註」標籤本身更高，因為標籤置中）
    nstart = [w["top"] for w in ws if re.match(r"1\.需", w["t"]) and w["top"] > top_body + 40]
    note_top = min(nstart) if nstart else (lab["備註"]["top"] - 1 if "備註" in lab else crop.bbox[3])

    # ---- 表頭欄位 x 位置 ----
    hw = [w for w in ws if w["bottom"] <= top_body + 1]
    def hx(name):
        c = sorted([w for w in hw if w["t"] == name], key=lambda w: w["x0"])
        return c[0]["xc"] if c else None
    c_subj, c_chk, c_item = hx("科目"), hx("檢定"), hx("項目")
    calc = sorted(w["xc"] for w in hw if w["t"] == "採計方式")
    pct = sorted(w["xc"] for w in hw if w["t"].startswith("佔總") or w["t"] == "績比例" or w["t"] == "比例(%)")
    skill = len(calc) >= 2
    s_left = (c_subj - 26) if c_subj else lab_x1 + 60

    # 同分參酌欄的左緣 = 「1.」開頭的字（位於科目欄右側）
    hb = max([w["bottom"] for w in hw] or [top_body])        # 表頭最下緣；同分參酌第 1 行可能比第一個科目列更高
    tstart = [w["x0"] for w in ws if re.match(r"1\.(?!\d)", w["t"]) and w["x0"] > s_left + 100 and hb - 1 <= w["top"] < note_top]
    tie_x0 = (min(tstart) if tstart else crop.bbox[2] - 120) - 2

    # ---- 學校 / 學系：表頭左側的格子 ----
    head = [w for w in ws if w["bottom"] <= top_body + 1 and w["x1"] <= s_left + 1]
    hl = [join_cjk([w["t"] for w in r]) for _, r in lines_of(head)]
    hl = [x for x in hl if x]
    rec["學校"], rec["學系"] = (hl[0], "".join(hl[1:])) if hl else ("", "")

    # ---- 左側標籤對應的值（以相鄰標籤的中點切分垂直範圍）----
    order = [k for k in ("族語別", "保送縣市", "身分別", "招生名額", "校系代碼") if k in lab]
    ycs = [lab[k]["yc"] for k in order]
    for i, k in enumerate(order):
        lo = (ycs[i - 1] + ycs[i]) / 2 if i else top_body
        hi = (ycs[i] + ycs[i + 1]) / 2 if i + 1 < len(order) else note_top
        vs = [w for w in ws if lab_x1 < w["x0"] and w["x1"] <= s_left + 1 and lo <= w["yc"] < hi and w["top"] > top_body]
        rec[k] = join_cjk([w["t"] for _, r in lines_of(vs) for w in r])
    codes = [w["t"] for w in ws if CODE.match(w["t"])]
    rec["校系代碼"] = codes[0] if codes else rec.get("校系代碼", "")

    # ---- 學測科目列與術科項目 ----
    body = [w for w in ws if top_body <= w["top"] and w["bottom"] <= note_top + 0.5 and w["x0"] >= s_left and w["x0"] < tie_x0]
    cols = [("subj", c_subj), ("chk", c_chk), ("calc", calc[0] if calc else None)]
    if skill:
        cols += [("pct", pct[0] if pct else None), ("item", c_item), ("calc2", calc[-1])]
        if len(pct) > 1:
            cols += [("pct2", pct[-1])]
    cols = [(n, x) for n, x in cols if x is not None]

    def near(xc):
        return min(cols, key=lambda c: abs(c[1] - xc))[0]
    subj_words = [w for w in body if near(w["xc"]) == "subj"]
    srows = []
    for yc, r in lines_of(subj_words, 3.5):
        name = "".join(w["t"] for w in r)
        if name in SUBJ:
            srows.append((yc, name))
    for yc, name in srows:
        def cell(cn):
            ws2 = [w for w in body if abs(w["yc"] - yc) <= 4.5 and near(w["xc"]) == cn]
            return "".join(w["t"] for w in sorted(ws2, key=lambda w: w["x0"]))
        rec["std"][name] = cell("chk") or "--"
        v = cell("calc")
        rec["w"][name] = re.sub(r"^[xX×]", "", v) if v not in ("", "--") else "--"
    if skill:
        def pcell(cn):
            cx = dict(cols).get(cn)
            c = [w["t"] for w in body if re.fullmatch(r"\d+%", w["t"]) and cx is not None and abs(w["xc"] - cx) < 16]
            return c[0] if c else ""
        rec["pct"], rec["skpct"] = pcell("pct"), pcell("pct2")
        it = [w for w in body if near(w["xc"]) == "item" and w["t"] != "項目"]
        for yc, r in lines_of(it, 3.5):
            nm = "".join(w["t"] for w in r)
            if nm in ("", "--"):
                continue
            val = "".join(w["t"] for w in body if abs(w["yc"] - yc) <= 4.5 and near(w["xc"]) == "calc2")
            rec["sk"].append(f"{nm}×{re.sub(r'^[xX×]', '', val)}" if val and val != "--" else nm)

    # ---- 總成績同分參酌之順序 ----
    tw = [w for w in ws if w["x0"] >= tie_x0 and hb - 1 <= w["top"] and w["bottom"] <= note_top + 0.5]
    ttxt = "".join("".join(w["t"] for w in r) for _, r in lines_of(tw))
    parts = [p.strip() for p in re.split(r"(?=(?<!\d)\d\.(?!\d))", ttxt) if p.strip()]
    rec["tie"] = [re.sub(r"^\d\.", "", p).replace(" ", "") for p in parts if re.match(r"\d\.", p)]

    # ---- 備註 ----
    nw = [w for w in ws if w["top"] >= note_top - 1 and w["t"] != "備註"]
    rec["note"] = join_cjk([w["t"] + (" " if re.match(r"[A-Za-z0-9]", w["t"][-1]) else "") for _, r in lines_of(nw) for w in r])
    return rec


rows = []
with pdfplumber.open(PDF) as pdf:
    for pno, page in enumerate(pdf.pages, 1):
        for t in page.find_tables():
            crop = page.crop(t.bbox)
            if "校系代碼" not in (crop.extract_text() or ""):
                continue
            rec = parse_block(crop)
            if rec:
                rec["page"] = pno
                rows.append(rec)

head = ["學年度", "類別", "校系代碼", "學校", "學系", "族語別", "保送縣市", "身分別", "招生名額"]
head += [f"檢定_{s}" for s in SUBJ] + [f"採計_{s}" for s in SUBJ] + ["學測佔總成績比例", "術科採計", "術科佔總成績比例"]
head += [f"同分參酌{i}" for i in range(1, 7)] + ["需求專長與分發", "備註"]
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(head)
    for r in rows:
        note = r["note"]
        m = re.search(r"1\.\s*需求專長[:：]\s*(.+?)(?=\s*2\.|$)", note)
        need = m.group(1).strip() if m else ""
        cjk = r"[一-鿿，；。、：（）()\-]"
        need = re.sub(rf"(?<={cjk})\s+(?={cjk})", "", need)
        note = re.sub(rf"(?<={cjk})\s+(?={cjk})", "", note)
        kind = "離島" if r.get("身分別") == "離島" else "原住民"
        tie = r["tie"] + [""] * (6 - len(r["tie"]))
        w.writerow([YEAR, kind, r["校系代碼"], r["學校"], r["學系"], r.get("族語別", ""), r.get("保送縣市", ""),
                    r.get("身分別", ""), r.get("招生名額", "")]
                   + [r["std"].get(s, "--") or "--" for s in SUBJ] + [r["w"].get(s, "--") or "--" for s in SUBJ]
                   + [r["pct"], "、".join(r["sk"]), r["skpct"]] + tie[:6] + [need, note])
print(f"{len(rows)} 個保送名額（離島 {sum(1 for r in rows if r.get('身分別') == '離島')}、"
      f"原住民 {sum(1 for r in rows if r.get('身分別') != '離島')}），"
      f"名額合計 {sum(int(r.get('招生名額') or 0) for r in rows)} -> {OUT}")
