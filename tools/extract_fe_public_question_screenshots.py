from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.extract_question_screenshots import (  # noqa: E402
    DEFAULT_DATABASE_NAME,
    DEFAULT_OUTPUT_ROOT,
    initialize_experiment_database,
    _pdftoppm_executable,
    _sha256,
    _write_experiment_rows,
    format_console_path,
)


DEFAULT_INPUT_ROOT = Path("FE公開問題")
DEFAULT_ARCHIVE_ROOT = Path("experiments/pdf_archive/FE公開問題")
DEFAULT_RENDER_DPI = 220

SECTION_INFO = {
    "fe_kamoku_a": {
        "slug": "kamoku-a",
        "display": "FE公開問題 科目A",
        "document": "FE 科目A",
        "question_count": 20,
        "sequence": 1,
    },
    "fe_kamoku_b": {
        "slug": "kamoku-b",
        "display": "FE公開問題 科目B",
        "document": "FE 科目B",
        "question_count": 6,
        "sequence": 2,
    },
    "sg": {
        "slug": "sg",
        "display": "SG公開問題",
        "document": "SG",
        "question_count": 15,
        "sequence": 3,
    },
}

FE_CHOICE_LABELS = ["ア", "イ", "ウ", "エ", "オ", "カ", "キ", "ク", "ケ", "コ"]
DEFAULT_FE_EXAM_KEYS = [
    f"fe-public-{year}r{reiwa:02d}-{info['slug']}"
    for year, reiwa in [(2023, 5), (2024, 6), (2025, 7), (2026, 8)]
    for info in SECTION_INFO.values()
]

PROBLEM_PDF_PATTERN = re.compile(
    r"^(?P<year>\d{4})r(?P<release>\d{2})_"
    r"(?P<section>fe_kamoku_a|fe_kamoku_b|sg)_qs\.pdf$",
    re.IGNORECASE,
)
QUESTION_WORD_PATTERN = re.compile(r"問[0-9０-９]+")
ANSWER_PATTERN = re.compile(r"問\s*(\d+)\s*([アイウエオカキクケコ])")


@dataclass(frozen=True)
class FeProblemPdf:
    path: Path
    year: int
    release_code: str
    section: str

    @property
    def section_info(self) -> dict[str, Any]:
        return SECTION_INFO[self.section]

    @property
    def exam_key(self) -> str:
        return f"fe-public-{self.year}{self.release_code}-{self.section_info['slug']}"

    @property
    def exam_month_dir(self) -> str:
        return self.exam_key

    @property
    def answer_filename(self) -> str:
        return self.path.name.replace("_qs.pdf", "_ans.pdf")

    @property
    def question_count_expected(self) -> int:
        return int(self.section_info["question_count"])

    @property
    def sequence(self) -> int:
        return int(self.section_info["sequence"])

    @property
    def exam_date(self) -> str:
        return f"{self.year}-04-01"


@dataclass(frozen=True)
class PdfWord:
    text: str
    page_number: int
    x0: float
    x1: float
    top: float
    bottom: float


@dataclass(frozen=True)
class QuestionMarker:
    question_number: int
    page_number: int
    x0: float
    top: float
    bottom: float


@dataclass(frozen=True)
class CropSegment:
    page_number: int
    left: float
    top: float
    right: float
    bottom: float


def parse_fe_problem_pdf(path: Path) -> FeProblemPdf | None:
    match = PROBLEM_PDF_PATTERN.match(path.name)
    if not match:
        return None

    return FeProblemPdf(
        path=path,
        year=int(match.group("year")),
        release_code=f"r{match.group('release')}",
        section=match.group("section").lower(),
    )


def parse_answer_text(text: str) -> dict[int, str]:
    normalized = unicodedata.normalize("NFKC", text)
    return {
        int(match.group(1)): match.group(2)
        for match in ANSWER_PATTERN.finditer(normalized)
    }


def initialize_fe_choice_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        create table if not exists screenshot_question_choices (
          id integer primary key,
          experiment_id integer not null,
          question_number integer not null,
          choice_label text not null,
          display_order integer not null,
          unique(experiment_id, question_number, choice_label)
        )
        """
    )


def extract_fe_public_question_screenshots(
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    archive_root: Path = DEFAULT_ARCHIVE_ROOT,
    render_dpi: int = DEFAULT_RENDER_DPI,
    clean_existing: bool = True,
) -> dict[str, Any]:
    input_root = _resolve_input_root(input_root)
    output_root.mkdir(parents=True, exist_ok=True)
    archive_root.mkdir(parents=True, exist_ok=True)
    database_path = output_root / DEFAULT_DATABASE_NAME

    initialize_experiment_database(database_path)
    problem_pdfs = _discover_problem_pdfs(input_root)
    if not problem_pdfs:
        raise ValueError(f"No FE public problem PDFs found under {input_root}")

    if clean_existing:
        _remove_existing_fe_outputs(database_path, output_root, archive_root, problem_pdfs)

    results = []
    for problem_pdf in problem_pdfs:
        results.append(
            _extract_one_problem_pdf(
                source_root=input_root,
                problem_pdf=problem_pdf,
                output_root=output_root,
                archive_root=archive_root,
                database_path=database_path,
                render_dpi=render_dpi,
            )
        )

    return {
        "database_path": database_path,
        "exam_count": len(results),
        "image_count": sum(result["image_count"] for result in results),
        "exams": results,
    }


def _extract_one_problem_pdf(
    source_root: Path,
    problem_pdf: FeProblemPdf,
    output_root: Path,
    archive_root: Path,
    database_path: Path,
    render_dpi: int,
) -> dict[str, Any]:
    answer_pdf = problem_pdf.path.with_name(problem_pdf.answer_filename)
    if not answer_pdf.exists():
        raise FileNotFoundError(answer_pdf)

    archived_problem = _copy_to_archive(problem_pdf.path, archive_root / str(problem_pdf.year))
    archived_answer = _copy_to_archive(answer_pdf, archive_root / str(problem_pdf.year))

    pdf_data = _load_pdf_question_data(problem_pdf.path)
    markers = pdf_data["markers"]
    if len(markers) != problem_pdf.question_count_expected:
        raise ValueError(
            f"{problem_pdf.path.name}: detected {len(markers)} question markers; "
            f"expected {problem_pdf.question_count_expected}"
        )

    answer_text = _extract_pdf_text(answer_pdf)
    answers = parse_answer_text(answer_text)
    if len(answers) != problem_pdf.question_count_expected:
        raise ValueError(
            f"{answer_pdf.name}: parsed {len(answers)} answers; "
            f"expected {problem_pdf.question_count_expected}"
        )

    segments_by_question = {}
    required_pages = set()
    for index, marker in enumerate(markers):
        next_marker = markers[index + 1] if index + 1 < len(markers) else None
        segments = _segments_for_question(marker, next_marker, pdf_data)
        segments_by_question[marker.question_number] = segments
        required_pages.update(segment.page_number for segment in segments)

    rendered_pages = _render_required_pages(problem_pdf.path, sorted(required_pages), render_dpi)
    image_dir = output_root / problem_pdf.exam_month_dir
    if image_dir.exists():
        shutil.rmtree(image_dir)
    image_dir.mkdir(parents=True, exist_ok=True)

    created_at = _utc_now()
    screenshot_rows = []
    choices_by_question: dict[int, list[str]] = {}
    for index, marker in enumerate(markers):
        segments = segments_by_question[marker.question_number]
        image_path = image_dir / f"q{marker.question_number:02d}.png"
        width, height = _crop_segments_to_image(
            rendered_pages=rendered_pages,
            page_sizes=pdf_data["page_sizes"],
            segments=segments,
            output_path=image_path,
        )
        choices = _choices_for_segments(pdf_data["words_by_page"], segments)
        choices_by_question[marker.question_number] = choices or FE_CHOICE_LABELS[:4]
        first_segment = segments[0]
        page_width, page_height = pdf_data["page_sizes"][first_segment.page_number]
        screenshot_rows.append(
            {
                "source_exam_id": _synthetic_source_exam_id(problem_pdf),
                "source_question_id": None,
                "question_number": marker.question_number,
                "source_pdf_page": marker.page_number,
                "image_path": image_path.relative_to(output_root).as_posix(),
                "crop": (
                    first_segment.left / page_width,
                    first_segment.top / page_height,
                    first_segment.right / page_width,
                    first_segment.bottom / page_height,
                ),
                "pixel_width": width,
                "pixel_height": height,
                "sha256": _sha256(image_path),
                "created_at_utc": created_at,
            }
        )

    experiment_id = _write_experiment_rows(
        database_path=database_path,
        source_database=source_root,
        exam={
            "source_exam_id": _synthetic_source_exam_id(problem_pdf),
            "exam_key": problem_pdf.exam_key,
            "fiscal_year_display": f"{problem_pdf.year}年度",
            "fiscal_year_dir": "FE公開問題",
            "exam_month_display": problem_pdf.section_info["display"],
            "exam_month_dir": problem_pdf.exam_month_dir,
            "exam_date": problem_pdf.exam_date,
            "sequence_in_month": problem_pdf.sequence,
            "question_count_expected": problem_pdf.question_count_expected,
            "answer_count": len(answers),
            "passing_total": None,
            "passing_required": None,
            "passing_criteria_text": "",
        },
        problem_pdf=archived_problem,
        output_root=output_root,
        render_dpi=render_dpi,
        question_limit=problem_pdf.question_count_expected,
        created_at=created_at,
        screenshot_rows=screenshot_rows,
        metadata={
            "sequence_in_month": problem_pdf.sequence,
            "fiscal_year_dir": "FE公開問題",
            "question_count_expected": problem_pdf.question_count_expected,
            "answer_count": len(answers),
            "passing_total": None,
            "passing_required": None,
            "passing_criteria_text": "",
        },
        documents=[
            _document_row("problem", f"{problem_pdf.section_info['document']} 問題", problem_pdf.path, archived_problem),
            _document_row("answer", f"{problem_pdf.section_info['document']} 解答", answer_pdf, archived_answer),
        ],
        answers=answers,
    )
    _write_choice_rows(database_path, experiment_id, choices_by_question)

    return {
        "experiment_id": experiment_id,
        "exam_key": problem_pdf.exam_key,
        "exam_month_dir": problem_pdf.exam_month_dir,
        "image_dir": image_dir,
        "image_count": len(screenshot_rows),
    }


def _load_pdf_question_data(problem_pdf: Path) -> dict[str, Any]:
    try:
        import pdfplumber
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "FE public extraction requires pdfplumber. "
            "Use the bundled Codex Python runtime or install pdfplumber."
        ) from exc

    markers: list[QuestionMarker] = []
    words_by_page: dict[int, list[PdfWord]] = {}
    page_sizes: dict[int, tuple[float, float]] = {}

    with pdfplumber.open(str(problem_pdf)) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            page_sizes[page_number] = (float(page.width), float(page.height))
            page_words = [
                PdfWord(
                    text=word["text"],
                    page_number=page_number,
                    x0=float(word["x0"]),
                    x1=float(word["x1"]),
                    top=float(word["top"]),
                    bottom=float(word["bottom"]),
                )
                for word in page.extract_words(x_tolerance=1, y_tolerance=3, keep_blank_chars=False)
            ]
            words_by_page[page_number] = page_words
            for word in page_words:
                question_number = _question_number_from_text(word.text)
                if question_number is not None:
                    markers.append(
                        QuestionMarker(
                            question_number=question_number,
                            page_number=page_number,
                            x0=word.x0,
                            top=word.top,
                            bottom=word.bottom,
                        )
                    )

    markers.sort(key=lambda marker: (marker.question_number, marker.page_number, marker.top))
    return {
        "markers": markers,
        "words_by_page": words_by_page,
        "page_sizes": page_sizes,
    }


def _extract_pdf_text(pdf_path: Path) -> str:
    try:
        import pdfplumber
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "FE public extraction requires pdfplumber. "
            "Use the bundled Codex Python runtime or install pdfplumber."
        ) from exc

    with pdfplumber.open(str(pdf_path)) as pdf:
        return "\n".join(page.extract_text(x_tolerance=1, y_tolerance=3) or "" for page in pdf.pages)


def _question_number_from_text(value: str) -> int | None:
    if not QUESTION_WORD_PATTERN.fullmatch(value):
        return None
    digits = unicodedata.normalize("NFKC", value[1:])
    return int(digits)


def _segments_for_question(
    marker: QuestionMarker,
    next_marker: QuestionMarker | None,
    pdf_data: dict[str, Any],
) -> list[CropSegment]:
    page_sizes = pdf_data["page_sizes"]
    words_by_page = pdf_data["words_by_page"]
    start_page = marker.page_number
    end_page = next_marker.page_number if next_marker else _last_content_page(start_page, words_by_page)
    segments: list[CropSegment] = []

    for page_number in range(start_page, end_page + 1):
        page_width, page_height = page_sizes[page_number]
        left = 42.0
        right = page_width - 42.0
        top = max(0.0, marker.top - 8.0) if page_number == start_page else _content_top(page_height)

        if next_marker and page_number == next_marker.page_number:
            bottom = next_marker.top - 12.0
        else:
            bottom = _content_bottom(words_by_page[page_number], top, page_height) + 16.0

        bottom = min(bottom, page_height * 0.90)
        if bottom - top >= 24.0:
            segments.append(CropSegment(page_number, left, top, right, bottom))

    if not segments:
        page_width, page_height = page_sizes[start_page]
        segments.append(
            CropSegment(
                page_number=start_page,
                left=42.0,
                top=max(0.0, marker.top - 8.0),
                right=page_width - 42.0,
                bottom=min(page_height * 0.90, marker.bottom + 180.0),
            )
        )

    return segments


def _last_content_page(start_page: int, words_by_page: dict[int, list[PdfWord]]) -> int:
    last_page = start_page
    for page_number in range(start_page + 1, max(words_by_page) + 1):
        words = words_by_page[page_number]
        if _is_non_question_tail_page(words):
            break
        if _content_words(words, _content_top(728.52), 728.52):
            last_page = page_number
        else:
            break
    return last_page


def _content_top(page_height: float) -> float:
    return page_height * 0.075


def _content_bottom(words: list[PdfWord], top: float, page_height: float) -> float:
    content_words = _content_words(words, top, page_height)
    if not content_words:
        return min(page_height * 0.90, top + 160.0)
    return max(word.bottom for word in content_words)


def _content_words(words: list[PdfWord], top: float, page_height: float) -> list[PdfWord]:
    footer_top = page_height * 0.90
    return [
        word
        for word in words
        if word.bottom >= top and word.top <= footer_top and not _is_footer_word(word.text)
    ]


def _is_footer_word(text: str) -> bool:
    return text in {"－", "-"} or text.isdigit()


def _is_non_question_tail_page(words: list[PdfWord]) -> bool:
    text = " ".join(word.text for word in words)
    return "メ モ 用 紙" in text or "試験問題に記載されている会社名" in text


def _choices_for_segments(
    words_by_page: dict[int, list[PdfWord]],
    segments: list[CropSegment],
) -> list[str]:
    found: dict[str, tuple[int, float, float]] = {}
    for segment in segments:
        for word in words_by_page[segment.page_number]:
            if word.text not in FE_CHOICE_LABELS:
                continue
            if word.x0 < segment.left or word.x1 > segment.right:
                continue
            if word.top < segment.top or word.bottom > segment.bottom:
                continue
            found.setdefault(word.text, (segment.page_number, word.top, word.x0))

    return [choice for choice in FE_CHOICE_LABELS if choice in found]


def _crop_segments_to_image(
    rendered_pages: dict[int, Path],
    page_sizes: dict[int, tuple[float, float]],
    segments: list[CropSegment],
    output_path: Path,
) -> tuple[int, int]:
    crops = []
    for segment in segments:
        with Image.open(rendered_pages[segment.page_number]).convert("RGB") as image:
            page_width, page_height = page_sizes[segment.page_number]
            scale_x = image.width / page_width
            scale_y = image.height / page_height
            box = (
                max(0, round(segment.left * scale_x)),
                max(0, round(segment.top * scale_y)),
                min(image.width, round(segment.right * scale_x)),
                min(image.height, round(segment.bottom * scale_y)),
            )
            crops.append(image.crop(box))

    width = max(crop.width for crop in crops)
    height = sum(crop.height for crop in crops)
    combined = Image.new("RGB", (width, height), "white")
    top = 0
    for crop in crops:
        combined.paste(crop, (0, top))
        top += crop.height
    output_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(output_path)
    return combined.size


def _render_required_pages(pdf_path: Path, page_numbers: list[int], render_dpi: int) -> dict[int, Path]:
    rendered_pages: dict[int, Path] = {}
    persistent_dir = Path("experiment_tmp/fe_public_pages") / _safe_ascii_slug(pdf_path.stem)
    if persistent_dir.exists():
        shutil.rmtree(persistent_dir)
    persistent_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="fe-question-pages-") as tmp_name:
        tmp_dir = Path(tmp_name)
        work_pdf = tmp_dir / "source.pdf"
        shutil.copyfile(pdf_path, work_pdf)
        for page_number in sorted(set(page_numbers)):
            output_prefix = tmp_dir / f"page-{page_number:03d}"
            command = [
                str(_pdftoppm_executable()),
                "-f",
                str(page_number),
                "-l",
                str(page_number),
                "-singlefile",
                "-r",
                str(render_dpi),
                "-png",
                str(work_pdf),
                str(output_prefix),
            ]
            import subprocess

            subprocess.run(command, check=True, capture_output=True, text=True)
            rendered = output_prefix.with_suffix(".png")
            if not rendered.exists():
                raise FileNotFoundError(rendered)
            destination = persistent_dir / f"page-{page_number:03d}.png"
            shutil.copyfile(rendered, destination)
            rendered_pages[page_number] = destination
    return rendered_pages


def _write_choice_rows(
    database_path: Path,
    experiment_id: int,
    choices_by_question: dict[int, list[str]],
) -> None:
    with sqlite3.connect(database_path) as connection:
        initialize_fe_choice_table(connection)
        connection.executemany(
            """
            insert into screenshot_question_choices (
              experiment_id, question_number, choice_label, display_order
            )
            values (?, ?, ?, ?)
            """,
            [
                (experiment_id, question_number, choice, FE_CHOICE_LABELS.index(choice) + 1)
                for question_number, choices in sorted(choices_by_question.items())
                for choice in choices
            ],
        )


def _remove_existing_fe_outputs(
    database_path: Path,
    output_root: Path,
    archive_root: Path,
    problem_pdfs: list[FeProblemPdf],
) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute("pragma foreign_keys = on")
        initialize_fe_choice_table(connection)
        experiment_ids = [
            row[0]
            for row in connection.execute(
                """
                select id
                from screenshot_experiments
                where exam_key like 'fe-public-%'
                """
            )
        ]
        if experiment_ids:
            connection.executemany(
                "delete from screenshot_question_choices where experiment_id = ?",
                [(experiment_id,) for experiment_id in experiment_ids],
            )
            connection.execute("delete from screenshot_experiments where exam_key like 'fe-public-%'")

    for problem_pdf in problem_pdfs:
        image_dir = output_root / problem_pdf.exam_month_dir
        if image_dir.exists():
            shutil.rmtree(image_dir)
    if archive_root.exists():
        shutil.rmtree(archive_root)
    archive_root.mkdir(parents=True, exist_ok=True)


def _discover_problem_pdfs(input_root: Path) -> list[FeProblemPdf]:
    problem_pdfs = []
    for pdf_path in sorted(input_root.rglob("*_qs.pdf")):
        parsed = parse_fe_problem_pdf(pdf_path)
        if parsed is not None:
            problem_pdfs.append(parsed)
    return problem_pdfs


def _resolve_input_root(input_root: Path) -> Path:
    if input_root.exists():
        return input_root
    if input_root == DEFAULT_INPUT_ROOT:
        for candidate in Path.cwd().iterdir():
            if candidate.is_dir() and candidate.name.startswith("FE"):
                return candidate
    raise FileNotFoundError(input_root)


def _copy_to_archive(source: Path, destination_dir: Path) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    shutil.copyfile(source, destination)
    return destination


def _document_row(kind: str, label: str, original_path: Path, archived_path: Path) -> dict[str, Any]:
    return {
        "kind": kind,
        "label": label,
        "original_filename": original_path.name,
        "local_path": str(archived_path),
        "bytes": archived_path.stat().st_size,
        "sha256": _sha256(archived_path),
    }


def _synthetic_source_exam_id(problem_pdf: FeProblemPdf) -> int:
    return problem_pdf.year * 100 + problem_pdf.sequence


def _safe_ascii_slug(value: str) -> str:
    return "".join(character if character.isalnum() or character in "-_" else "-" for character in value)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract FE public problem PDFs as per-question screenshots into the main SQLite data set."
    )
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--archive-root", type=Path, default=DEFAULT_ARCHIVE_ROOT)
    parser.add_argument("--render-dpi", type=int, default=DEFAULT_RENDER_DPI)
    parser.add_argument("--keep-existing", action="store_true")
    args = parser.parse_args()

    result = extract_fe_public_question_screenshots(
        input_root=args.input_root,
        output_root=args.output_root,
        archive_root=args.archive_root,
        render_dpi=args.render_dpi,
        clean_existing=not args.keep_existing,
    )
    print("database_path=" + format_console_path(result["database_path"]))
    print("exam_count=" + str(result["exam_count"]))
    print("image_count=" + str(result["image_count"]))
    print(
        "exams="
        + json.dumps(
            [
                {
                    "exam_key": item["exam_key"],
                    "exam_month_dir": item["exam_month_dir"],
                    "image_count": item["image_count"],
                }
                for item in result["exams"]
            ],
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
