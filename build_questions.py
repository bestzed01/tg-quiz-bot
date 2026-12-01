#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_questions.py
------------------
Parses the raw test-bank files (.xlsx / .docx / .doc) into a single, clean
questions.json that the bot loads at runtime.

Run it again any time you add or change a source file:

    python build_questions.py

Source files live in ./source/ . Output is ./questions.json .

Each subject in the output looks like:
    {
      "id": "sotsial_psixologiya",
      "title": "Sotsial psixologiya",
      "emoji": "🧠",
      "questions": [
          {"q": "....", "correct": "....", "wrong": ["...", "...", "..."]}
      ]
    }

The bot shuffles both the question order and the answer order at runtime,
so the stored order here does not matter.
"""

import json
import os
import re
import sys
import subprocess
import tempfile

import openpyxl
from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "source")
OUT = os.path.join(HERE, "questions.json")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def clean(text):
    """Normalise a cell / paragraph into a single tidy line."""
    if text is None:
        return ""
    s = str(text)
    s = s.replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip()
    # strip leading enumerations like "1)", "a.", "A)" that sometimes leak in
    s = re.sub(r"^[#•\-•]+\s*", "", s)
    return s.strip()


def make_question(q, correct, wrongs):
    """Validate + build one question dict, or return None if unusable."""
    q = clean(q)
    correct = clean(correct)
    wrongs = [clean(w) for w in wrongs]
    # drop empties / duplicates among wrongs, and any wrong equal to correct
    seen = {correct.lower()}
    uniq_wrong = []
    for w in wrongs:
        if w and w.lower() not in seen:
            uniq_wrong.append(w)
            seen.add(w.lower())
    if not q or not correct:
        return None
    if len(uniq_wrong) < 1:          # need at least one distractor
        return None
    return {"q": q, "correct": correct, "wrong": uniq_wrong[:3]}


def doc_to_docx(doc_path):
    """Convert an old binary .doc to .docx using LibreOffice; return new path."""
    outdir = tempfile.mkdtemp(prefix="docconv_")
    subprocess.run(
        ["soffice", "--headless", "--convert-to", "docx", "--outdir", outdir, doc_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = os.path.splitext(os.path.basename(doc_path))[0] + ".docx"
    return os.path.join(outdir, base)


# --------------------------------------------------------------------------- #
# Parsers for each layout
# --------------------------------------------------------------------------- #
def parse_xlsx_headerless_B_correct(path, sheet=None):
    """
    Layout: col A = question, cols B..E = options, NO header row.
    Convention for these DAK banks: the FIRST option (col B) is correct.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    out = []
    for row in ws.iter_rows(values_only=True):
        if not row or not row[0]:
            continue
        q = row[0]
        opts = [c for c in row[1:5]]
        if len(opts) < 2:
            continue
        correct = opts[0]
        wrongs = opts[1:]
        qd = make_question(q, correct, wrongs)
        if qd:
            out.append(qd)
    wb.close()
    return out


def parse_xlsx_header_correct_in_col(path, sheet, q_col, correct_col, wrong_cols):
    """
    Layout WITH a header row. Columns are given by 0-based index:
      q_col        -> question
      correct_col  -> the 'To'g'ri javob' column
      wrong_cols   -> list of alternative-answer columns
    First data row (the header) is skipped.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    out = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue  # header
        if not row:
            continue
        def g(idx):
            return row[idx] if idx < len(row) else None
        q = g(q_col)
        correct = g(correct_col)
        wrongs = [g(c) for c in wrong_cols]
        if not q:
            continue
        qd = make_question(q, correct, wrongs)
        if qd:
            out.append(qd)
    wb.close()
    return out


def parse_docx_tables(path, correct_idx=2, wrong_idxs=(3, 4, 5), q_idx=1,
                      header_first_row=True):
    """
    DOCX made of tables with columns: № | Savol | To'g'ri javob | Muqobil x3.
    Reads every table; skips the header row of each table.
    """
    d = Document(path)
    out = []
    for t in d.tables:
        for ri, r in enumerate(t.rows):
            if header_first_row and ri == 0:
                continue
            cells = [c.text for c in r.cells]
            def g(idx):
                return cells[idx] if idx < len(cells) else None
            q = g(q_idx)
            correct = g(correct_idx)
            wrongs = [g(i) for i in wrong_idxs]
            if not q:
                continue
            # skip a stray repeated header row
            if clean(q).lower() in ("savol", "вопрос"):
                continue
            qd = make_question(q, correct, wrongs)
            if qd:
                out.append(qd)
    return out


def parse_hash_text_doc(path):
    """
    Text layout (from the old .doc):
        Question
        ====
        option            (one of them is prefixed with '#': the correct one)
        ====
        option
        ...
        +++++             (end of this question)
    """
    d = Document(path)
    paras = [p.text.strip() for p in d.paragraphs]
    blocks, cur = [], []
    for line in paras:
        if set(line) == {"+"} and line:          # a '+++++' line
            if cur:
                blocks.append(cur)
                cur = []
            continue
        cur.append(line)
    if cur:
        blocks.append(cur)

    out = []
    for block in blocks:
        lines = [l for l in block if l]           # drop blank lines
        if not lines:
            continue
        question = lines[0]
        option_lines = [l for l in lines[1:] if l != "===="]
        correct = None
        wrongs = []
        for ol in option_lines:
            if ol.startswith("#"):
                if correct is None:
                    correct = ol[1:].strip()
                else:                              # a 2nd '#'? treat as wrong
                    wrongs.append(ol[1:].strip())
            else:
                wrongs.append(ol)
        if correct is None and option_lines:
            # no explicit marker -> assume first option correct
            correct = option_lines[0]
            wrongs = option_lines[1:]
        qd = make_question(question, correct, wrongs)
        if qd:
            out.append(qd)
    return out


# --------------------------------------------------------------------------- #
# Subject registry  (title, emoji, parser)
# --------------------------------------------------------------------------- #
def build():
    subjects = []

    def add(id_, title, emoji, questions):
        # de-duplicate identical questions inside a subject
        seen, uniq = set(), []
        for item in questions:
            key = item["q"].lower()
            if key in seen:
                continue
            seen.add(key)
            uniq.append(item)
        subjects.append(
            {"id": id_, "title": title, "emoji": emoji, "questions": uniq}
        )
        print(f"  {emoji} {title:38} {len(uniq):4} questions")

    f = lambda name: os.path.join(SRC, name)

    print("Parsing sources...")

    # 1. Social psychology (docx, table layout, correct in col C=idx2)
    add("sotsial_psixologiya", "Sotsial psixologiya", "🧠",
        parse_docx_tables(f("Sotsial_psixologiya.docx"),
                          correct_idx=2, wrong_idxs=(3, 4, 5), q_idx=1))

    # 2. General pedagogy UZ (xlsx, header, B=Savol C=correct D-F wrong)
    add("umumiy_pedagogika_uz", "Umumiy pedagogika (o‘zbekcha)", "📘",
        parse_xlsx_header_correct_in_col(
            f("DAK_umumiy_pedagogika.xlsx"), "Umumiy pedagogika_UZ",
            q_col=1, correct_col=2, wrong_cols=[3, 4, 5]))

    # 3. General pedagogy KAZ
    add("umumiy_pedagogika_kaz", "Umumiy pedagogika (qozoqcha)", "📗",
        parse_xlsx_header_correct_in_col(
            f("DAK_umumiy_pedagogika.xlsx"), "Umumiy pedagogika_KAZ",
            q_col=1, correct_col=2, wrong_cols=[3, 4, 5]))

    # 4. Pedagogical mastery (xlsx, headerless, col B correct)
    add("pedagogik_mahorat", "Pedagogik mahorat", "🎓",
        parse_xlsx_headerless_B_correct(
            f("Pedagogik_mahorat.xlsx")))

    # 5. Theory & history of pedagogy / methods of teaching history
    #    (xlsx, header: Savol | To'g'ri | Noto'g'ri x3  -> B correct)
    add("pedagogika_nazariyasi", "Pedagogika nazariyasi va tarixi", "📚",
        parse_xlsx_header_correct_in_col(
            f("Pedagogika_nazariyasi_va_tarixi.xlsx"), None,
            q_col=0, correct_col=1, wrong_cols=[2, 3, 4]))

    # 6. TFOM (xlsx, headerless, col B correct)
    add("tfom", "TFOM", "📝",
        parse_xlsx_headerless_B_correct(
            f("TFOM_DAK_test_savollari.xlsx")))

    # 7. History of psychology (old .doc, # marks correct)
    add("psixologiya_tarixi", "Psixologiya tarixi", "⏳",
        parse_hash_text_doc(f("Psixologiya_tarixi.docx")))

    subjects = [s for s in subjects if s["questions"]]
    total = sum(len(s["questions"]) for s in subjects)
    print(f"\nTotal: {total} questions across {len(subjects)} subjects.")

    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump({"subjects": subjects}, fp, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    if not os.path.isdir(SRC):
        print("ERROR: ./source/ folder not found.", file=sys.stderr)
        sys.exit(1)
    build()
