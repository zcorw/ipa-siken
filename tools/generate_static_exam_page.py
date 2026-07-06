from __future__ import annotations

import argparse
import html
import json
import os
import sqlite3
from pathlib import Path
from typing import Any


DEFAULT_EXAM_KEY = "2026年度_2026-06_01"
DEFAULT_SCREENSHOT_DATABASE = Path("experiments/question_screenshots/question_screenshots.sqlite")
OPTION_LABELS = ("ア", "イ", "ウ", "エ")
OPTION_MARKER_MAP = {
    "ア": "ア",
    "イ": "イ",
    "ウ": "ウ",
    "エ": "エ",
    "工": "エ",
    "ェ": "エ",
}


def find_database(root: Path | None = None) -> Path:
    search_root = root or Path.cwd()
    preferred = search_root / DEFAULT_SCREENSHOT_DATABASE
    if preferred.exists():
        return preferred
    matches = sorted(search_root.rglob("question_screenshots.sqlite"))
    if not matches:
        raise FileNotFoundError("question_screenshots.sqlite was not found")
    return matches[0]


def build_exam_payload(database_path: Path, exam_key: str = DEFAULT_EXAM_KEY) -> dict[str, Any]:
    with sqlite3.connect(str(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        experiment = _latest_experiment(connection, exam_key)
        document_rows = _document_rows(connection, experiment["experiment_id"])
        archive_dir = _archive_root(experiment, document_rows)
        questions = _question_rows(
            connection,
            experiment["experiment_id"],
            _output_root(experiment),
            archive_dir,
        )

    if not questions:
        raise ValueError(f"No screenshots found for exam: {exam_key}")

    exam = {
        "id": experiment["experiment_id"],
        "exam_key": experiment["exam_key"],
        "sequence_in_month": experiment["sequence_in_month"],
        "fiscal_year_display": experiment["fiscal_year_display"],
        "fiscal_year_dir": experiment["fiscal_year_dir"],
        "exam_month_display": experiment["exam_month_display"],
        "exam_month_dir": experiment["exam_month_dir"],
        "exam_date": experiment["exam_date"],
        "question_count_expected": experiment["question_count_expected"],
        "answer_count": experiment["answer_count"],
        "passing_total": experiment["passing_total"],
        "passing_required": experiment["passing_required"],
        "passing_criteria_text": experiment["passing_criteria_text"],
    }
    documents = [_document_payload(row, archive_dir) for row in document_rows]

    return {
        "exam": exam,
        "questions": questions,
        "documents": documents,
        "generated_from": str(database_path),
        "display_mode": "screenshots",
        "screenshot_count": len(questions),
        "output_dir": archive_dir,
    }


def select_exam_keys_in_year_range(database_path: Path, start_year: int, end_year: int) -> list[str]:
    with sqlite3.connect(str(database_path)) as connection:
        rows = connection.execute(
            """
            with latest as (
              select exam_key, max(id) as experiment_id
              from screenshot_experiments
              group by exam_key
            )
            select se.exam_key
            from latest
            join screenshot_experiments se on se.id = latest.experiment_id
            where cast(substr(se.exam_date, 1, 4) as integer) between ? and ?
            order by date(se.exam_date), se.id
            """,
            (start_year, end_year),
        ).fetchall()
    return [row[0] for row in rows]


def static_output_name_for_exam(exam: dict[str, Any]) -> str:
    sequence = int(exam.get("sequence_in_month") or 1)
    if sequence == 1:
        return f"static-exam-{exam['exam_month_dir']}.html"
    return f"static-exam-{exam['exam_month_dir']}-{sequence:02d}.html"


def render_exam_html(payload: dict[str, Any]) -> str:
    exam = payload["exam"]
    questions = payload["questions"]
    title = f"IPA 修了試験 模擬ページ - {exam['exam_month_display']}"
    answered_total = len(questions)
    screenshot_count = len(questions)
    document_links = "\n".join(_render_document_link(document) for document in payload["documents"])
    question_nav = "\n".join(_render_nav_button(question) for question in questions)
    question_cards = "\n".join(_render_question_card(question) for question in questions)
    payload_json = html.escape(json.dumps(_client_payload(questions), ensure_ascii=False), quote=True)
    storage_prefix = f"ipa-static-exam-{exam['exam_month_dir']}"

    return f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
{_style_block()}
  </style>
</head>
<body>
  <header class="site-header">
    <div class="brand-row">
      <a class="brand" href="https://www.ipa.go.jp/" aria-label="IPA">
        <span class="brand-mark">IPA</span>
        <span class="brand-text">独立行政法人 情報処理推進機構</span>
      </a>
      <nav class="top-links" aria-label="関連リンク">
        <a href="https://www.ipa.go.jp/shiken/" target="_blank" rel="noreferrer">試験情報</a>
        <a href="https://www.ipa.go.jp/shiken/about/menjo-fe.html" target="_blank" rel="noreferrer">科目A免除</a>
      </nav>
    </div>
    <div class="exam-title-band">
      <div>
        <p class="eyebrow">基本情報技術者試験（FE）科目A試験免除制度</p>
        <h1>修了試験 過去問題</h1>
      </div>
      <div class="exam-date">{escape(exam["exam_date"] or "")}</div>
    </div>
  </header>

  <main class="layout">
    <aside class="sidebar" aria-label="問題ナビゲーション">
      <section class="panel">
        <h2>試験情報</h2>
        <dl class="meta-list">
          <div><dt>年度</dt><dd>{escape(exam["fiscal_year_display"])}</dd></div>
          <div><dt>実施月</dt><dd>{escape(exam["exam_month_display"])}</dd></div>
          <div><dt>問題数</dt><dd>{answered_total} 問</dd></div>
          <div><dt>合格基準</dt><dd>{escape(exam["passing_criteria_text"] or "")}</dd></div>
        </dl>
        <div class="source-links">{document_links}</div>
      </section>

      <section class="panel">
        <div class="progress-head">
          <h2>進捗</h2>
          <strong id="answeredCount">0 / {answered_total}</strong>
        </div>
        <div class="progress-track" aria-hidden="true"><span id="progressBar"></span></div>
        <div class="toolbar">
          <button class="button" id="toggleAnswers" type="button" aria-pressed="false">答案を表示</button>
          <button class="button ghost" id="clearAnswers" type="button">選択をクリア</button>
        </div>
      </section>

      <section class="panel nav-panel">
        <h2>問題一覧</h2>
        <div class="question-nav">{question_nav}</div>
      </section>
    </aside>

    <section class="content">
      <div class="notice">
        <strong>PDF 截图题面页面</strong>
        <span>题目区域来自 PDF 矩形截图；页面不使用题干或选项文本解析结果。選択状態はこのブラウザ内だけで保持されます。</span>
      </div>
      <div class="summary-strip" aria-label="抽出状況">
        <span>{screenshot_count} 問を截图で表示</span>
        <span>选项按钮仅显示 ア / イ / ウ / エ</span>
        <span>データ元: {escape(payload["generated_from"])}</span>
      </div>
      {question_cards}
    </section>
  </main>

  <script id="examPayload" type="application/json" data-storage-prefix="{escape(storage_prefix)}" data-payload="{payload_json}"></script>
  <script>
{_script_block()}
  </script>
</body>
</html>
"""


def write_static_page(
    database_path: Path,
    exam_key: str = DEFAULT_EXAM_KEY,
    output_path: Path | None = None,
) -> Path:
    payload = build_exam_payload(database_path, exam_key)
    destination = output_path or Path(payload["output_dir"]) / static_output_name_for_exam(payload["exam"])
    destination.write_text(render_exam_html(payload), encoding="utf-8")
    return destination


def write_static_pages_for_year_range(
    database_path: Path,
    start_year: int,
    end_year: int,
    output_dir: Path | None = None,
) -> list[Path]:
    destinations = []
    for exam_key in select_exam_keys_in_year_range(database_path, start_year, end_year):
        payload = build_exam_payload(database_path, exam_key)
        destination_dir = output_dir or Path(payload["output_dir"])
        destination = destination_dir / static_output_name_for_exam(payload["exam"])
        destination.write_text(render_exam_html(payload), encoding="utf-8")
        destinations.append(destination)
    return destinations


def format_console_path(value: str | Path) -> str:
    return str(value).encode("ascii", "backslashreplace").decode("ascii")


def normalize_choice(value: str | None) -> str:
    if not value:
        return ""
    value = value.strip()
    return OPTION_MARKER_MAP.get(value, value)


def escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _latest_experiment(connection: sqlite3.Connection, exam_key: str) -> sqlite3.Row:
    experiment = connection.execute(
        """
        select se.id as experiment_id,
               se.source_exam_id,
               se.exam_key,
               coalesce(meta.sequence_in_month, 1) as sequence_in_month,
               se.fiscal_year_display,
               coalesce(meta.fiscal_year_dir, '') as fiscal_year_dir,
               se.exam_month_display,
               se.exam_month_dir,
               se.exam_date,
               coalesce(meta.question_count_expected, se.question_limit) as question_count_expected,
               meta.answer_count,
               meta.passing_total,
               meta.passing_required,
               coalesce(meta.passing_criteria_text, '') as passing_criteria_text,
               se.problem_pdf_path,
               se.output_root,
               se.render_dpi,
               se.question_limit
        from screenshot_experiments se
        left join screenshot_exam_metadata meta on meta.experiment_id = se.id
        where se.exam_key = ?
        order by se.id desc
        limit 1
        """,
        (exam_key,),
    ).fetchone()
    if experiment is None:
        raise ValueError(f"Exam not found: {exam_key}")
    return experiment


def _document_rows(connection: sqlite3.Connection, experiment_id: int) -> list[sqlite3.Row]:
    return connection.execute(
        """
        select kind, label, original_filename, local_path, bytes, sha256
        from screenshot_exam_documents
        where experiment_id = ?
        order by case kind when 'problem' then 1 when 'answer' then 2 else 3 end
        """,
        (experiment_id,),
    ).fetchall()


def _question_rows(
    connection: sqlite3.Connection,
    experiment_id: int,
    output_root: Path,
    archive_dir: Path,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        select qs.question_number,
               qs.source_pdf_page,
               qs.image_path,
               qs.crop_left,
               qs.crop_top,
               qs.crop_right,
               qs.crop_bottom,
               qs.pixel_width,
               qs.pixel_height,
               qs.sha256,
               answers.correct_choice
        from question_screenshots qs
        left join screenshot_question_answers answers
          on answers.experiment_id = qs.experiment_id
         and answers.question_number = qs.question_number
        where qs.experiment_id = ?
        order by qs.question_number
        """,
        (experiment_id,),
    ).fetchall()

    questions = []
    for row in rows:
        absolute_image = output_root / Path(row["image_path"])
        questions.append(
            {
                "number": row["question_number"],
                "correct_choice": normalize_choice(row["correct_choice"]),
                "parsed": True,
                "screenshot": {
                    "src": os.path.relpath(absolute_image, archive_dir).replace("\\", "/"),
                    "source_pdf_page": row["source_pdf_page"],
                    "crop_ratio": (
                        row["crop_left"],
                        row["crop_top"],
                        row["crop_right"],
                        row["crop_bottom"],
                    ),
                    "pixel_width": row["pixel_width"],
                    "pixel_height": row["pixel_height"],
                    "sha256": row["sha256"],
                },
            }
        )
    return questions


def _output_root(experiment: sqlite3.Row) -> Path:
    output_root = Path(experiment["output_root"])
    if output_root.is_absolute():
        return output_root
    return Path.cwd() / output_root


def _archive_root(experiment: sqlite3.Row, documents: list[sqlite3.Row]) -> Path:
    problem_pdf = Path(experiment["problem_pdf_path"])
    if problem_pdf.is_absolute() and problem_pdf.exists() and len(problem_pdf.parents) >= 3:
        return problem_pdf.parents[2]

    for row in documents:
        local_path = Path(row["local_path"])
        candidates = []
        if local_path.is_absolute():
            candidates.append(local_path)
        else:
            candidates.append(Path.cwd() / local_path)
        for candidate in candidates:
            if candidate.exists() and len(candidate.parents) >= 3:
                return candidate.parents[2]

    archive_dirs = sorted(Path.cwd().glob("IPA_*"))
    if archive_dirs:
        return archive_dirs[0]
    return Path.cwd()


def _document_payload(row: sqlite3.Row, archive_dir: Path) -> dict[str, Any]:
    local_path = Path(row["local_path"])
    if local_path.is_absolute():
        try:
            href_path = local_path.relative_to(archive_dir)
        except ValueError:
            href_path = Path(local_path.name)
    elif local_path.parts and local_path.parts[0] == archive_dir.name:
        href_path = Path(*local_path.parts[1:])
    else:
        href_path = local_path
    return {
        "kind": row["kind"],
        "label": row["label"],
        "original_filename": row["original_filename"],
        "href": href_path.as_posix(),
        "bytes": row["bytes"],
    }


def _client_payload(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "number": question["number"],
            "correctChoice": question["correct_choice"],
            "parsed": question["parsed"],
        }
        for question in questions
    ]


def _render_document_link(document: dict[str, Any]) -> str:
    kind_label = "問題PDF" if document["kind"] == "problem" else "解答PDF"
    return (
        f'<a class="source-link" href="{escape(document["href"])}" target="_blank">'
        f"{escape(kind_label)}<span>{escape(document['label'] or document['original_filename'])}</span></a>"
    )


def _render_nav_button(question: dict[str, Any]) -> str:
    number = question["number"]
    return (
        f'<a class="nav-dot pending" href="#q{number}" data-nav-question="{number}" '
        f'aria-label="問{number}へ移動">{number}</a>'
    )


def _render_question_card(question: dict[str, Any]) -> str:
    number = question["number"]
    correct_choice = question["correct_choice"]
    answer_badge = (
        f'<span class="answer-badge" data-answer-for="{number}">正答 {escape(correct_choice)}</span>'
        if correct_choice
        else ""
    )
    return f"""
      <article class="question-card" id="q{number}" data-question-card data-question="{number}">
        <header class="question-head">
          <div>
            <p class="question-kicker">問{number}</p>
            <h2>問題 {number}</h2>
          </div>
          <div class="question-meta">
            {answer_badge}
            <span>出典ページ {escape(question["screenshot"]["source_pdf_page"])}</span>
            <span>抽出 PDF截图</span>
          </div>
        </header>
        {_render_question_screenshot(question)}
        <div class="options label-only-options" aria-label="選択肢">
          {"".join(_render_label_only_option(question, label) for label in OPTION_LABELS)}
        </div>
      </article>
    """


def _render_question_screenshot(question: dict[str, Any]) -> str:
    screenshot = question["screenshot"]
    number = question["number"]
    return f"""
        <figure class="question-screenshot">
          <img
            src="{escape(screenshot["src"])}"
            alt="問{number}の問題截图"
            width="{escape(screenshot["pixel_width"])}"
            height="{escape(screenshot["pixel_height"])}"
            loading="lazy">
        </figure>
    """


def _render_label_only_option(question: dict[str, Any], label: str) -> str:
    number = question["number"]
    is_correct = label == question["correct_choice"]
    correct_attr = " data-correct-option=\"true\"" if is_correct else ""
    return f"""
      <label class="option label-only" data-option-label="{escape(label)}"{correct_attr}>
        <input type="radio" name="q{number}" value="{escape(label)}">
        <span class="option-label">{escape(label)}</span>
      </label>
    """


def _style_block() -> str:
    return """
:root {
  --ipa-blue: #134798;
  --ipa-blue-dark: #0b2f68;
  --accent: #1f8a70;
  --ink: #172033;
  --muted: #687386;
  --line: #d9e0ea;
  --paper: #ffffff;
  --soft: #f3f6fa;
  --success: #13795b;
}

* { box-sizing: border-box; }

html { scroll-behavior: smooth; }

body {
  margin: 0;
  color: var(--ink);
  background: #eef2f7;
  font-family: "Yu Gothic", "Hiragino Kaku Gothic ProN", Meiryo, system-ui, sans-serif;
  line-height: 1.65;
}

a { color: inherit; text-decoration: none; }

.site-header {
  background: var(--paper);
  border-bottom: 1px solid var(--line);
}

.brand-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  max-width: 1280px;
  margin: 0 auto;
  padding: 18px 28px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.brand-mark {
  display: inline-grid;
  place-items: center;
  width: 64px;
  height: 40px;
  color: #fff;
  background: var(--ipa-blue);
  font-weight: 800;
  font-size: 24px;
  letter-spacing: 0;
}

.brand-text {
  font-weight: 700;
  color: var(--ipa-blue-dark);
}

.top-links {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  color: var(--muted);
  font-size: 14px;
}

.top-links a {
  padding: 6px 10px;
  border: 1px solid var(--line);
  background: #fff;
}

.exam-title-band {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 24px;
  color: #fff;
  background: var(--ipa-blue);
  padding: 26px max(28px, calc((100vw - 1280px) / 2 + 28px));
}

.eyebrow {
  margin: 0 0 6px;
  font-size: 14px;
  opacity: .88;
}

h1, h2, p { margin-top: 0; }

h1 {
  margin-bottom: 0;
  font-size: clamp(26px, 4vw, 40px);
  line-height: 1.18;
  letter-spacing: 0;
}

.exam-date {
  flex: 0 0 auto;
  border: 1px solid rgba(255,255,255,.55);
  padding: 8px 12px;
  font-weight: 700;
}

.layout {
  display: grid;
  grid-template-columns: minmax(260px, 320px) minmax(0, 1fr);
  gap: 24px;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px 28px 48px;
}

.sidebar {
  position: sticky;
  top: 16px;
  align-self: start;
  display: grid;
  gap: 16px;
}

.panel,
.question-card,
.notice {
  background: var(--paper);
  border: 1px solid var(--line);
}

.panel {
  padding: 18px;
}

.panel h2 {
  margin-bottom: 14px;
  font-size: 16px;
}

.meta-list {
  display: grid;
  gap: 10px;
  margin: 0;
}

.meta-list div {
  display: grid;
  grid-template-columns: 72px 1fr;
  gap: 12px;
}

.meta-list dt {
  color: var(--muted);
  font-size: 13px;
}

.meta-list dd { margin: 0; font-weight: 700; }

.source-links {
  display: grid;
  gap: 8px;
  margin-top: 16px;
}

.source-link {
  display: grid;
  gap: 2px;
  padding: 10px;
  border: 1px solid var(--line);
  background: var(--soft);
  color: var(--ipa-blue-dark);
  font-weight: 700;
}

.source-link span {
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
}

.progress-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: center;
}

.progress-track {
  height: 10px;
  overflow: hidden;
  background: #dfe6ef;
  border: 1px solid #cad4e0;
}

.progress-track span {
  display: block;
  width: 0;
  height: 100%;
  background: var(--accent);
  transition: width .2s ease;
}

.toolbar {
  display: grid;
  grid-template-columns: 1fr;
  gap: 8px;
  margin-top: 14px;
}

.button {
  min-height: 42px;
  border: 1px solid var(--ipa-blue);
  background: var(--ipa-blue);
  color: #fff;
  font: inherit;
  font-weight: 700;
  cursor: pointer;
}

.button.ghost {
  background: #fff;
  color: var(--ipa-blue);
}

.question-nav {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 8px;
}

.nav-dot {
  display: grid;
  place-items: center;
  aspect-ratio: 1;
  border: 1px solid var(--line);
  background: #fff;
  color: var(--ipa-blue-dark);
  font-size: 13px;
  font-weight: 800;
}

.nav-dot.answered { background: var(--accent); border-color: var(--accent); color: #fff; }

.content {
  display: grid;
  gap: 18px;
  min-width: 0;
}

.notice {
  display: grid;
  gap: 4px;
  padding: 16px 18px;
}

.notice span,
.summary-strip {
  color: var(--muted);
  font-size: 14px;
}

.summary-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.summary-strip span {
  padding: 6px 10px;
  background: #fff;
  border: 1px solid var(--line);
}

.question-card {
  scroll-margin-top: 18px;
  padding: 22px;
}

.question-head {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  align-items: start;
  border-bottom: 1px solid var(--line);
  padding-bottom: 16px;
  margin-bottom: 18px;
}

.question-kicker {
  margin-bottom: 4px;
  color: var(--ipa-blue);
  font-size: 13px;
  font-weight: 800;
}

.question-head h2 {
  margin-bottom: 0;
  font-size: 22px;
}

.question-meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: end;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
}

.question-meta span,
.answer-badge {
  border: 1px solid var(--line);
  background: var(--soft);
  padding: 4px 8px;
}

.answer-badge {
  display: none;
  color: #fff;
  background: var(--success);
  border-color: var(--success);
  font-weight: 800;
}

body.show-answers .answer-badge { display: inline-block; }

.question-screenshot {
  margin: 0 0 18px;
  padding: 12px;
  border: 1px solid var(--line);
  background: #fff;
}

.question-screenshot img {
  display: block;
  width: 100%;
  height: auto;
  border: 1px solid #c9d2df;
  background: #fff;
}

.options {
  display: grid;
  gap: 10px;
}

.option {
  display: block;
  position: relative;
  min-height: 52px;
  padding: 0;
  border: 1px solid var(--line);
  background: #fff;
  cursor: pointer;
}

.option:hover { border-color: var(--ipa-blue); }

.option input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}

.option-label {
  display: grid;
  place-items: center;
  width: 100%;
  min-height: 52px;
  background: var(--soft);
  border: 1px solid var(--line);
  color: var(--ipa-blue-dark);
  font-size: 18px;
  font-weight: 800;
}

.label-only-options {
  grid-template-columns: repeat(4, minmax(72px, 1fr));
}

.option input:checked + .option-label {
  border-color: var(--ipa-blue);
  background: #e9f0fb;
  color: var(--ipa-blue-dark);
}

body.show-answers .option[data-correct-option="true"] {
  border-color: var(--success);
  background: #eef9f5;
}

body.show-answers .option[data-correct-option="true"] .option-label {
  border-color: var(--success);
  background: #dff5ec;
  color: var(--success);
}

@media (max-width: 900px) {
  .brand-row,
  .exam-title-band,
  .question-head {
    align-items: stretch;
    flex-direction: column;
  }

  .layout {
    grid-template-columns: 1fr;
    padding-inline: 16px;
  }

  .sidebar {
    position: static;
  }

  .question-nav {
    grid-template-columns: repeat(10, 1fr);
  }

  .question-meta {
    justify-content: start;
  }
}

@media (max-width: 560px) {
  .brand-row {
    padding-inline: 16px;
  }

  .exam-title-band {
    padding: 22px 16px;
  }

  .question-card {
    padding: 16px;
  }

  .question-nav {
    grid-template-columns: repeat(6, 1fr);
  }
}
"""


def _script_block() -> str:
    return """
(function () {
  const payloadNode = document.getElementById("examPayload");
  const questions = JSON.parse(payloadNode.dataset.payload);
  const storagePrefix = payloadNode.dataset.storagePrefix;
  const total = questions.length;
  const answeredCount = document.getElementById("answeredCount");
  const progressBar = document.getElementById("progressBar");
  const toggleAnswers = document.getElementById("toggleAnswers");
  const clearAnswers = document.getElementById("clearAnswers");

  function storageKey(number) {
    return storagePrefix + "-q" + number;
  }

  function updateProgress() {
    let answered = 0;
    questions.forEach((question) => {
      const checked = document.querySelector('input[name="q' + question.number + '"]:checked');
      const nav = document.querySelector('[data-nav-question="' + question.number + '"]');
      if (checked) {
        answered += 1;
        if (nav) nav.classList.add("answered");
      } else if (nav) {
        nav.classList.remove("answered");
      }
    });
    answeredCount.textContent = answered + " / " + total;
    progressBar.style.width = total ? Math.round((answered / total) * 100) + "%" : "0";
  }

  document.querySelectorAll('input[type="radio"]').forEach((input) => {
    const savedValue = window.localStorage.getItem(storageKey(input.name.replace("q", "")));
    if (savedValue === input.value) input.checked = true;
    input.addEventListener("change", () => {
      window.localStorage.setItem(storageKey(input.name.replace("q", "")), input.value);
      updateProgress();
    });
  });

  toggleAnswers.addEventListener("click", () => {
    const enabled = !document.body.classList.contains("show-answers");
    document.body.classList.toggle("show-answers", enabled);
    toggleAnswers.setAttribute("aria-pressed", String(enabled));
    toggleAnswers.textContent = enabled ? "答案を隠す" : "答案を表示";
  });

  clearAnswers.addEventListener("click", () => {
    document.querySelectorAll('input[type="radio"]').forEach((input) => {
      input.checked = false;
    });
    questions.forEach((question) => window.localStorage.removeItem(storageKey(question.number)));
    updateProgress();
  });

  updateProgress();
})();
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate static IPA screenshot exam HTML pages.")
    parser.add_argument("--exam-key", default=DEFAULT_EXAM_KEY)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--year-from", type=int)
    parser.add_argument("--year-to", type=int)
    args = parser.parse_args()

    database = args.database or find_database()
    if args.year_from is not None or args.year_to is not None:
        start_year = args.year_from if args.year_from is not None else args.year_to
        end_year = args.year_to if args.year_to is not None else args.year_from
        if start_year is None or end_year is None:
            raise ValueError("Both year bounds could not be determined")
        paths = write_static_pages_for_year_range(database, start_year, end_year, args.output)
        for path in paths:
            print(format_console_path(path))
    else:
        print(format_console_path(write_static_page(database, args.exam_key, args.output)))


if __name__ == "__main__":
    main()
