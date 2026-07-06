from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any


DEFAULT_OUTPUT_ROOT = Path("experiments/question_screenshots")
DEFAULT_DATABASE_NAME = "question_screenshots.sqlite"
DEFAULT_RENDER_DPI = 220


@dataclass(frozen=True)
class QuestionCropSpec:
    question_number: int
    source_pdf_page: int
    crop_ratio: tuple[float, float, float, float]


@dataclass(frozen=True)
class QuestionMarkerHit:
    page_number: int
    y: int
    x: int
    score: float


FIRST_TEN_CROPS = (
    QuestionCropSpec(1, 4, (0.10, 0.11, 0.92, 0.31)),
    QuestionCropSpec(2, 4, (0.10, 0.34, 0.92, 0.71)),
    QuestionCropSpec(3, 5, (0.10, 0.11, 0.92, 0.36)),
    QuestionCropSpec(4, 5, (0.10, 0.39, 0.92, 0.61)),
    QuestionCropSpec(5, 5, (0.10, 0.64, 0.92, 0.88)),
    QuestionCropSpec(6, 6, (0.10, 0.10, 0.92, 0.47)),
    QuestionCropSpec(7, 6, (0.10, 0.52, 0.92, 0.71)),
    QuestionCropSpec(8, 6, (0.10, 0.72, 0.92, 0.91)),
    QuestionCropSpec(9, 7, (0.10, 0.11, 0.92, 0.32)),
    QuestionCropSpec(10, 7, (0.10, 0.32, 0.92, 0.49)),
)

MARKER_TEMPLATE_SOURCES = (
    ("2026-06", 4, (145, 248, 275, 295)),
    ("2023-06", 2, (135, 268, 250, 312)),
)
MARKER_MATCH_THRESHOLD = 0.70
MARKER_X_TOLERANCE = 35


def find_screenshot_database(root: Path | None = None) -> Path:
    search_root = root or Path.cwd()
    preferred = search_root / DEFAULT_OUTPUT_ROOT / DEFAULT_DATABASE_NAME
    if preferred.exists():
        return preferred
    matches = sorted(search_root.rglob(DEFAULT_DATABASE_NAME))
    if not matches:
        raise FileNotFoundError(f"{DEFAULT_DATABASE_NAME} was not found")
    return matches[0]


def initialize_experiment_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            """
            pragma foreign_keys = on;

            create table if not exists screenshot_experiments (
              id integer primary key,
              source_database_path text not null,
              source_exam_id integer not null,
              exam_key text not null,
              fiscal_year_display text not null,
              exam_month_display text not null,
              exam_month_dir text not null,
              exam_date text,
              problem_pdf_path text not null,
              output_root text not null,
              render_dpi integer not null,
              question_limit integer not null,
              created_at_utc text not null
            );

            create table if not exists question_screenshots (
              id integer primary key,
              experiment_id integer not null references screenshot_experiments(id) on delete cascade,
              source_exam_id integer not null,
              source_question_id integer,
              question_number integer not null,
              source_pdf_page integer not null,
              image_path text not null,
              crop_left real not null,
              crop_top real not null,
              crop_right real not null,
              crop_bottom real not null,
              pixel_width integer not null,
              pixel_height integer not null,
              sha256 text not null,
              created_at_utc text not null,
              unique(experiment_id, question_number)
            );

            create table if not exists screenshot_exam_metadata (
              experiment_id integer primary key references screenshot_experiments(id) on delete cascade,
              sequence_in_month integer,
              fiscal_year_dir text,
              question_count_expected integer,
              answer_count integer,
              passing_total integer,
              passing_required integer,
              passing_criteria_text text
            );

            create table if not exists screenshot_exam_documents (
              id integer primary key,
              experiment_id integer not null references screenshot_experiments(id) on delete cascade,
              kind text not null,
              label text,
              original_filename text,
              local_path text not null,
              bytes integer,
              sha256 text,
              unique(experiment_id, kind)
            );

            create table if not exists screenshot_question_answers (
              id integer primary key,
              experiment_id integer not null references screenshot_experiments(id) on delete cascade,
              question_number integer not null,
              correct_choice text not null,
              unique(experiment_id, question_number)
            );

            create table if not exists screenshot_question_choices (
              id integer primary key,
              experiment_id integer not null references screenshot_experiments(id) on delete cascade,
              question_number integer not null,
              choice_label text not null,
              display_order integer not null,
              unique(experiment_id, question_number, choice_label)
            );
            """
        )


def select_exams_in_year_range(
    source_database: Path,
    start_year: int,
    end_year: int,
) -> list[dict[str, Any]]:
    initialize_experiment_database(source_database)
    with sqlite3.connect(source_database) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            with latest as (
              select exam_key, max(id) as experiment_id
              from screenshot_experiments
              group by exam_key
            )
            select se.id,
                   se.source_exam_id,
                   se.exam_key,
                   coalesce(meta.sequence_in_month, 1) as sequence_in_month,
                   se.fiscal_year_display,
                   coalesce(meta.fiscal_year_dir, '') as fiscal_year_dir,
                   se.exam_month_display,
                   se.exam_month_dir,
                   se.exam_date,
                   coalesce(meta.question_count_expected, count(qs.id), se.question_limit) as question_count_expected,
                   se.problem_pdf_path
            from latest
            join screenshot_experiments se on se.id = latest.experiment_id
            left join screenshot_exam_metadata meta on meta.experiment_id = se.id
            left join question_screenshots qs on qs.experiment_id = se.id
            where cast(substr(se.exam_date, 1, 4) as integer) between ? and ?
              and se.exam_key not like 'fe-public-%'
            group by se.id
            order by date(se.exam_date), se.id
            """,
            (start_year, end_year),
        ).fetchall()
    return [dict(row) for row in rows]


def filter_marker_hits_by_x_position(
    hits: list[QuestionMarkerHit],
    x_tolerance: int = MARKER_X_TOLERANCE,
) -> list[QuestionMarkerHit]:
    if not hits:
        return []
    center_x = median(hit.x for hit in hits)
    return [hit for hit in hits if abs(hit.x - center_x) <= x_tolerance]


def extract_year_range_question_screenshots(
    source_database: Path | None = None,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    start_year: int = 2023,
    end_year: int = 2026,
    render_dpi: int = DEFAULT_RENDER_DPI,
    use_existing_rendered_pages: bool = True,
) -> dict[str, Any]:
    source_database = source_database or find_screenshot_database()
    output_root.mkdir(parents=True, exist_ok=True)
    experiment_database = output_root / DEFAULT_DATABASE_NAME
    initialize_experiment_database(experiment_database)

    exams = select_exams_in_year_range(source_database, start_year, end_year)
    marker_templates = _load_marker_templates(source_database, render_dpi, use_existing_rendered_pages)
    results = []
    for exam in exams:
        results.append(
            extract_exam_question_screenshots(
                source_database=source_database,
                exam=exam,
                output_root=output_root,
                render_dpi=render_dpi,
                marker_templates=marker_templates,
                use_existing_rendered_pages=use_existing_rendered_pages,
            )
        )

    return {
        "experiment_database": experiment_database,
        "exam_count": len(results),
        "image_count": sum(result["image_count"] for result in results),
        "exams": results,
    }


def extract_exam_question_screenshots(
    source_database: Path,
    exam: dict[str, Any],
    output_root: Path,
    render_dpi: int = DEFAULT_RENDER_DPI,
    marker_templates: list[Any] | None = None,
    use_existing_rendered_pages: bool = True,
) -> dict[str, Any]:
    experiment_database = output_root / DEFAULT_DATABASE_NAME
    initialize_experiment_database(experiment_database)
    marker_templates = marker_templates or _load_marker_templates(
        source_database,
        render_dpi,
        use_existing_rendered_pages,
    )

    with sqlite3.connect(source_database) as source_connection:
        source_connection.row_factory = sqlite3.Row
        exam_row = _screenshot_exam_row(source_connection, exam["id"])
        if exam_row is None:
            raise ValueError(f"Screenshot exam not found: {exam['id']}")
        problem_pdf = _existing_path(exam_row["problem_pdf_path"])
        answers = _answer_map(source_connection, exam_row["id"])
        documents = _document_rows(source_connection, exam_row["id"])

    expected_count = int(exam_row["question_count_expected"] or len(answers))
    rendered_pages = _rendered_problem_pages(
        source_database,
        dict(exam_row),
        problem_pdf,
        render_dpi,
        use_existing_rendered_pages,
    )
    marker_hits = detect_question_marker_hits(rendered_pages, marker_templates)
    marker_hits = filter_marker_hits_by_x_position(marker_hits)
    if len(marker_hits) < expected_count:
        raise ValueError(
            f"Detected {len(marker_hits)} question markers for {exam_row['exam_key']}; "
            f"expected {expected_count}"
        )
    if len(marker_hits) > expected_count:
        marker_hits = marker_hits[:expected_count]

    crop_specs = _question_crop_specs_from_marker_hits(marker_hits, rendered_pages)
    image_dir = output_root / exam_row["exam_month_dir"]
    image_dir.mkdir(parents=True, exist_ok=True)

    created_at = _utc_now()
    screenshot_rows = []
    for spec in crop_specs:
        rendered_page = rendered_pages[spec.source_pdf_page]
        image_path = image_dir / f"q{spec.question_number:02d}.png"
        width, height = _crop_image(rendered_page, image_path, spec.crop_ratio)
        screenshot_rows.append(
            {
                "source_exam_id": exam_row["source_exam_id"],
                "source_question_id": None,
                "question_number": spec.question_number,
                "source_pdf_page": spec.source_pdf_page,
                "image_path": _relative_posix(image_path, output_root),
                "crop": spec.crop_ratio,
                "pixel_width": width,
                "pixel_height": height,
                "sha256": _sha256(image_path),
                "created_at_utc": created_at,
            }
        )

    experiment_id = _write_experiment_rows(
        experiment_database,
        source_database,
        exam_row,
        problem_pdf,
        output_root,
        render_dpi,
        expected_count,
        created_at,
        screenshot_rows,
        metadata=dict(exam_row),
        documents=documents,
        answers=answers,
    )

    return {
        "experiment_database": experiment_database,
        "experiment_id": experiment_id,
        "exam_key": exam_row["exam_key"],
        "exam_date": exam_row["exam_date"],
        "exam_month_dir": exam_row["exam_month_dir"],
        "image_dir": image_dir,
        "image_count": len(screenshot_rows),
    }


def extract_latest_first_ten(
    source_database: Path | None = None,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    question_limit: int = 10,
    render_dpi: int = DEFAULT_RENDER_DPI,
) -> dict[str, Any]:
    source_database = source_database or find_screenshot_database()
    output_root.mkdir(parents=True, exist_ok=True)
    experiment_database = output_root / DEFAULT_DATABASE_NAME
    initialize_experiment_database(experiment_database)

    with sqlite3.connect(source_database) as source_connection:
        source_connection.row_factory = sqlite3.Row
        latest = source_connection.execute(
            """
            select id
            from screenshot_experiments
            order by date(exam_date) desc, id desc
            limit 1
            """
        ).fetchone()
        if latest is None:
            raise ValueError("No screenshot experiments found")
        exam = _screenshot_exam_row(source_connection, latest["id"])
        if exam is None:
            raise ValueError(f"Screenshot exam not found: {latest['id']}")
        problem_pdf = _existing_path(exam["problem_pdf_path"])
        answers = _answer_map(source_connection, exam["id"])
        documents = _document_rows(source_connection, exam["id"])

    selected_specs = FIRST_TEN_CROPS[:question_limit]
    image_dir = output_root / exam["exam_month_dir"]
    image_dir.mkdir(parents=True, exist_ok=True)

    created_at = _utc_now()
    rendered_pages: dict[int, Path] = {}
    screenshot_rows = []
    with tempfile.TemporaryDirectory(prefix="question-screenshots-", dir=_workspace_temp_dir()) as tmp_name:
        tmp_dir = Path(tmp_name)
        work_pdf = tmp_dir / "source.pdf"
        shutil.copyfile(problem_pdf, work_pdf)
        for spec in selected_specs:
            rendered_page = rendered_pages.get(spec.source_pdf_page)
            if rendered_page is None:
                rendered_page = _render_pdf_page(work_pdf, tmp_dir, spec.source_pdf_page, render_dpi)
                rendered_pages[spec.source_pdf_page] = rendered_page

            image_path = image_dir / f"q{spec.question_number:02d}.png"
            width, height = _crop_image(rendered_page, image_path, spec.crop_ratio)
            screenshot_rows.append(
                {
                    "source_exam_id": exam["source_exam_id"],
                    "source_question_id": None,
                    "question_number": spec.question_number,
                    "source_pdf_page": spec.source_pdf_page,
                    "image_path": _relative_posix(image_path, output_root),
                    "crop": spec.crop_ratio,
                    "pixel_width": width,
                    "pixel_height": height,
                    "sha256": _sha256(image_path),
                    "created_at_utc": created_at,
                }
            )

    experiment_id = _write_experiment_rows(
        experiment_database,
        source_database,
        exam,
        problem_pdf,
        output_root,
        render_dpi,
        question_limit,
        created_at,
        screenshot_rows,
        metadata=dict(exam),
        documents=documents,
        answers=answers,
    )

    return {
        "experiment_database": experiment_database,
        "experiment_id": experiment_id,
        "exam_key": exam["exam_key"],
        "exam_date": exam["exam_date"],
        "image_dir": image_dir,
        "image_count": len(screenshot_rows),
    }


def detect_question_marker_hits(
    rendered_pages: dict[int, Path],
    marker_templates: list[Any],
) -> list[QuestionMarkerHit]:
    hits: list[QuestionMarkerHit] = []
    for page_number, image_path in sorted(rendered_pages.items()):
        hits.extend(_detect_question_marker_hits_in_page(page_number, image_path, marker_templates))
    return sorted(hits, key=lambda hit: (hit.page_number, hit.y))


def _detect_question_marker_hits_in_page(
    page_number: int,
    image_path: Path,
    marker_templates: list[Any],
) -> list[QuestionMarkerHit]:
    np = _numpy()
    from PIL import Image

    dark = np.array(Image.open(image_path).convert("L")) < 140
    height, width = dark.shape
    x_min, x_max = int(width * 0.07), int(width * 0.165)
    y_min, y_max = int(height * 0.05), int(height * 0.90)
    hits: list[tuple[int, int, float]] = []

    for top, bottom, total in _row_clusters(dark, x_min, x_max, y_min, y_max):
        cluster_height = bottom - top + 1
        if cluster_height < 10 or cluster_height > 80 or total < 60:
            continue

        best: tuple[int, int, float] | None = None
        for template in marker_templates:
            template_height = template.shape[0]
            match = _best_template_match(
                dark,
                template,
                max(y_min, top - 12),
                min(y_max, bottom + 16 + template_height),
                x_min,
                x_max,
            )
            if match and (best is None or match[2] > best[2]):
                best = match
        if best and best[2] >= MARKER_MATCH_THRESHOLD:
            hits.append(best)

    hits.sort(key=lambda item: item[2], reverse=True)
    selected: list[tuple[int, int, float]] = []
    for hit in hits:
        if all(abs(hit[0] - existing[0]) > 24 for existing in selected):
            selected.append(hit)
    return [
        QuestionMarkerHit(page_number=page_number, y=y, x=x, score=score)
        for y, x, score in sorted(selected)
    ]


def _row_clusters(dark: Any, x_min: int, x_max: int, y_min: int, y_max: int) -> list[tuple[int, int, int]]:
    np = _numpy()
    counts = dark[y_min:y_max, x_min:x_max].sum(axis=1)
    rows = np.where(counts > 3)[0] + y_min
    if len(rows) == 0:
        return []

    clusters: list[tuple[int, int, int]] = []
    start = previous = int(rows[0])
    for value in rows[1:]:
        y = int(value)
        if y - previous <= 2:
            previous = y
        else:
            clusters.append((start, previous, int(counts[start - y_min : previous - y_min + 1].sum())))
            start = previous = y
    clusters.append((start, previous, int(counts[start - y_min : previous - y_min + 1].sum())))
    return clusters


def _best_template_match(
    dark: Any,
    template: Any,
    y_min: int,
    y_max: int,
    x_min: int,
    x_max: int,
) -> tuple[int, int, float] | None:
    np = _numpy()
    template_height, template_width = template.shape
    if y_max - y_min < template_height or x_max - x_min < template_width:
        return None

    region = dark[y_min:y_max, x_min:x_max]
    windows = np.lib.stride_tricks.sliding_window_view(region, (template_height, template_width))
    scores = (windows & template).sum(axis=(-1, -2)) / max(1, int(template.sum()))
    best_index = np.unravel_index(int(scores.argmax()), scores.shape)
    return y_min + int(best_index[0]), x_min + int(best_index[1]), float(scores[best_index])


def _question_crop_specs_from_marker_hits(
    hits: list[QuestionMarkerHit],
    rendered_pages: dict[int, Path],
) -> list[QuestionCropSpec]:
    specs: list[QuestionCropSpec] = []
    for index, hit in enumerate(hits):
        next_hit = hits[index + 1] if index + 1 < len(hits) else None
        crop_ratio = _crop_ratio_for_question_marker(hit, next_hit, rendered_pages[hit.page_number])
        specs.append(
            QuestionCropSpec(
                question_number=index + 1,
                source_pdf_page=hit.page_number,
                crop_ratio=crop_ratio,
            )
        )
    return specs


def _crop_ratio_for_question_marker(
    hit: QuestionMarkerHit,
    next_hit: QuestionMarkerHit | None,
    rendered_page: Path,
) -> tuple[float, float, float, float]:
    from PIL import Image

    with Image.open(rendered_page).convert("L") as image:
        width, height = image.size
        left = max(round(width * 0.04), min(round(width * 0.10), hit.x - 50))
        right = round(width * 0.925)
        top = max(0, hit.y - 12)
        if next_hit and next_hit.page_number == hit.page_number:
            bottom = max(top + 120, next_hit.y - 35)
        else:
            bottom = _content_bottom_after(image, left, right, top, round(height * 0.90)) + 45
            bottom = max(top + 160, bottom)
        bottom = min(round(height * 0.90), bottom)

    return (
        left / width,
        top / height,
        right / width,
        bottom / height,
    )


def _content_bottom_after(image: Any, left: int, right: int, top: int, limit: int) -> int:
    np = _numpy()
    dark = np.array(image) < 185
    band = dark[top:limit, left:right]
    counts = band.sum(axis=1)
    rows = np.where(counts > 4)[0]
    if len(rows) == 0:
        return top
    return top + int(rows[-1])


def _screenshot_exam_row(connection: sqlite3.Connection, experiment_id: int) -> sqlite3.Row | None:
    return connection.execute(
        """
        select se.id,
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
               meta.passing_criteria_text,
               se.problem_pdf_path,
               se.output_root,
               se.render_dpi,
               se.question_limit
        from screenshot_experiments se
        left join screenshot_exam_metadata meta on meta.experiment_id = se.id
        where se.id = ?
        """,
        (experiment_id,),
    ).fetchone()


def _answer_map(connection: sqlite3.Connection, experiment_id: int) -> dict[int, str]:
    return {
        row["question_number"]: row["correct_choice"]
        for row in connection.execute(
            """
            select question_number, correct_choice
            from screenshot_question_answers
            where experiment_id = ?
            order by question_number
            """,
            (experiment_id,),
        )
    }


def _document_rows(connection: sqlite3.Connection, experiment_id: int) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in connection.execute(
            """
            select kind, label, original_filename, local_path, bytes, sha256
            from screenshot_exam_documents
            where experiment_id = ?
            order by case kind when 'problem' then 1 when 'answer' then 2 else 3 end
            """,
            (experiment_id,),
        )
    ]


def _existing_path(value: str | Path) -> Path:
    path = Path(value)
    candidates = [path]
    if not path.is_absolute():
        candidates.insert(0, Path.cwd() / path)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(str(value))


def _rendered_problem_pages(
    source_database: Path,
    exam: dict[str, Any],
    problem_pdf: Path,
    render_dpi: int,
    use_existing_rendered_pages: bool,
) -> dict[int, Path]:
    if use_existing_rendered_pages:
        existing = _existing_rendered_pages(exam["exam_month_dir"])
        if existing:
            return existing

    page_count = _pdf_page_count(problem_pdf)
    rendered_pages: dict[int, Path] = {}
    with tempfile.TemporaryDirectory(prefix="question-pages-", dir=_workspace_temp_dir()) as tmp_name:
        tmp_dir = Path(tmp_name)
        work_pdf = tmp_dir / "source.pdf"
        shutil.copyfile(problem_pdf, work_pdf)
        persistent_dir = _workspace_temp_dir() / _safe_ascii_slug(exam["exam_month_dir"])
        persistent_dir.mkdir(parents=True, exist_ok=True)
        for page_number in range(1, page_count + 1):
            rendered = _render_pdf_page(work_pdf, tmp_dir, page_number, render_dpi)
            destination = persistent_dir / f"page-{page_number:02d}.png"
            shutil.copyfile(rendered, destination)
            rendered_pages[page_number] = destination
    return rendered_pages


def _existing_rendered_pages(exam_month_dir: str) -> dict[int, Path]:
    image_dir = _workspace_temp_dir() / _safe_ascii_slug(exam_month_dir)
    if not image_dir.exists():
        return {}
    pages: dict[int, Path] = {}
    for image_path in image_dir.glob("page-*.png"):
        try:
            page_number = int(image_path.stem.split("-")[1])
        except (IndexError, ValueError):
            continue
        pages[page_number] = image_path
    return dict(sorted(pages.items()))


def _load_marker_templates(
    source_database: Path,
    render_dpi: int,
    use_existing_rendered_pages: bool,
) -> list[Any]:
    np = _numpy()
    from PIL import Image

    templates = []
    with sqlite3.connect(source_database) as connection:
        connection.row_factory = sqlite3.Row
        for exam_month_dir, page_number, crop_box in MARKER_TEMPLATE_SOURCES:
            exam = connection.execute(
                """
                select id
                from screenshot_experiments
                where exam_month_dir = ?
                order by id desc
                limit 1
                """,
                (exam_month_dir,),
            ).fetchone()
            if exam is None:
                continue
            exam_row = _screenshot_exam_row(connection, exam["id"])
            if exam_row is None:
                continue
            problem_pdf = _existing_path(exam_row["problem_pdf_path"])
            rendered_pages = _rendered_problem_pages(
                source_database,
                dict(exam_row),
                problem_pdf,
                render_dpi,
                use_existing_rendered_pages,
            )
            rendered_page = rendered_pages[page_number]
            with Image.open(rendered_page).convert("L") as image:
                head = image.crop(crop_box)
                template = _shrink_to_dark_pixels(head, max_x_ratio=0.70)
                templates.append(np.array(template.convert("L")) < 140)
    if not templates:
        raise ValueError("No question marker templates could be loaded")
    return templates


def _shrink_to_dark_pixels(image: Any, max_x_ratio: float) -> Any:
    pixels = image.convert("L")
    width, height = pixels.size
    dark_points = [
        (x, y)
        for y in range(height)
        for x in range(int(width * max_x_ratio))
        if pixels.getpixel((x, y)) < 120
    ]
    if not dark_points:
        return image
    xs = [point[0] for point in dark_points]
    ys = [point[1] for point in dark_points]
    box = (
        max(0, min(xs) - 5),
        max(0, min(ys) - 5),
        min(width, max(xs) + 6),
        min(height, max(ys) + 6),
    )
    return image.crop(box)


def _pdf_page_count(pdf_path: Path) -> int:
    command = [str(_pdfinfo_executable()), str(pdf_path)]
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    for line in completed.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise ValueError(f"Could not determine page count for {pdf_path}")


def _pdfinfo_executable() -> Path:
    bundled = (
        Path.home()
        / ".cache"
        / "codex-runtimes"
        / "codex-primary-runtime"
        / "dependencies"
        / "native"
        / "poppler"
        / "Library"
        / "bin"
        / "pdfinfo.exe"
    )
    if bundled.exists():
        return bundled
    discovered = shutil.which("pdfinfo")
    if discovered:
        return Path(discovered)
    raise FileNotFoundError("pdfinfo executable was not found")


def _numpy() -> Any:
    try:
        import numpy as np
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "Batch question screenshot detection requires numpy. "
            "Run this script with the bundled Codex Python runtime or install numpy."
        ) from exc
    return np


def _render_pdf_page(work_pdf: Path, tmp_dir: Path, page_number: int, render_dpi: int) -> Path:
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
    subprocess.run(command, check=True, capture_output=True, text=True)
    rendered = output_prefix.with_suffix(".png")
    if not rendered.exists():
        raise FileNotFoundError(rendered)
    return rendered


def _crop_image(
    rendered_page: Path,
    output_path: Path,
    crop_ratio: tuple[float, float, float, float],
) -> tuple[int, int]:
    from PIL import Image

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(rendered_page) as image:
        crop_box = _ratio_crop_box(image.size, crop_ratio)
        cropped = image.crop(crop_box)
        cropped.save(output_path)
        return cropped.size


def _ratio_crop_box(
    size: tuple[int, int],
    crop_ratio: tuple[float, float, float, float],
) -> tuple[int, int, int, int]:
    width, height = size
    left, top, right, bottom = crop_ratio
    return (
        max(0, round(width * left)),
        max(0, round(height * top)),
        min(width, round(width * right)),
        min(height, round(height * bottom)),
    )


def _write_experiment_rows(
    database_path: Path,
    source_database: Path,
    exam: dict[str, Any],
    problem_pdf: Path,
    output_root: Path,
    render_dpi: int,
    question_limit: int,
    created_at: str,
    screenshot_rows: list[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
    documents: list[dict[str, Any]] | None = None,
    answers: dict[int, str] | None = None,
) -> int:
    metadata = metadata or dict(exam)
    documents = documents or []
    answers = answers or {}
    with sqlite3.connect(database_path) as connection:
        connection.execute("pragma foreign_keys = on")
        cursor = connection.execute(
            """
            insert into screenshot_experiments (
              source_database_path, source_exam_id, exam_key, fiscal_year_display,
              exam_month_display, exam_month_dir, exam_date, problem_pdf_path,
              output_root, render_dpi, question_limit, created_at_utc
            )
            values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(source_database),
                exam["source_exam_id"],
                exam["exam_key"],
                exam["fiscal_year_display"],
                exam["exam_month_display"],
                exam["exam_month_dir"],
                exam["exam_date"],
                str(problem_pdf),
                str(output_root),
                render_dpi,
                question_limit,
                created_at,
            ),
        )
        experiment_id = int(cursor.lastrowid)
        connection.executemany(
            """
            insert into question_screenshots (
              experiment_id, source_exam_id, source_question_id, question_number,
              source_pdf_page, image_path, crop_left, crop_top, crop_right,
              crop_bottom, pixel_width, pixel_height, sha256, created_at_utc
            )
            values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    experiment_id,
                    row["source_exam_id"],
                    row["source_question_id"],
                    row["question_number"],
                    row["source_pdf_page"],
                    row["image_path"],
                    row["crop"][0],
                    row["crop"][1],
                    row["crop"][2],
                    row["crop"][3],
                    row["pixel_width"],
                    row["pixel_height"],
                    row["sha256"],
                    row["created_at_utc"],
                )
                for row in screenshot_rows
            ],
        )
        connection.execute(
            """
            insert into screenshot_exam_metadata (
              experiment_id, sequence_in_month, fiscal_year_dir, question_count_expected,
              answer_count, passing_total, passing_required, passing_criteria_text
            )
            values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                experiment_id,
                metadata.get("sequence_in_month"),
                metadata.get("fiscal_year_dir"),
                metadata.get("question_count_expected"),
                metadata.get("answer_count"),
                metadata.get("passing_total"),
                metadata.get("passing_required"),
                metadata.get("passing_criteria_text"),
            ),
        )
        connection.executemany(
            """
            insert into screenshot_exam_documents (
              experiment_id, kind, label, original_filename, local_path, bytes, sha256
            )
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    experiment_id,
                    document["kind"],
                    document.get("label"),
                    document.get("original_filename"),
                    document["local_path"],
                    document.get("bytes"),
                    document.get("sha256"),
                )
                for document in documents
            ],
        )
        connection.executemany(
            """
            insert into screenshot_question_answers (experiment_id, question_number, correct_choice)
            values (?, ?, ?)
            """,
            [
                (experiment_id, question_number, correct_choice)
                for question_number, correct_choice in sorted(answers.items())
            ],
        )
        return experiment_id


def _pdftoppm_executable() -> Path:
    bundled = (
        Path.home()
        / ".cache"
        / "codex-runtimes"
        / "codex-primary-runtime"
        / "dependencies"
        / "native"
        / "poppler"
        / "Library"
        / "bin"
        / "pdftoppm.exe"
    )
    if bundled.exists():
        return bundled
    discovered = shutil.which("pdftoppm")
    if discovered:
        return Path(discovered)
    raise FileNotFoundError("pdftoppm executable was not found")


def _workspace_temp_dir() -> Path:
    path = Path("experiment_tmp/question_screenshots")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _safe_ascii_slug(value: str) -> str:
    return "".join(character if character.isalnum() or character in "-_" else "-" for character in value)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def format_console_path(value: str | Path) -> str:
    return str(value).encode("ascii", "backslashreplace").decode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract IPA question screenshots into a separate SQLite database."
    )
    parser.add_argument("--source-database", type=Path)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--render-dpi", type=int, default=DEFAULT_RENDER_DPI)
    parser.add_argument("--year-from", type=int)
    parser.add_argument("--year-to", type=int)
    parser.add_argument(
        "--force-render",
        action="store_true",
        help="Render pages from PDFs even when screenshot page images already exist.",
    )
    args = parser.parse_args()

    if args.year_from is not None or args.year_to is not None:
        start_year = args.year_from if args.year_from is not None else args.year_to
        end_year = args.year_to if args.year_to is not None else args.year_from
        if start_year is None or end_year is None:
            raise ValueError("Both year bounds could not be determined")
        result = extract_year_range_question_screenshots(
            source_database=args.source_database,
            output_root=args.output_root,
            start_year=start_year,
            end_year=end_year,
            render_dpi=args.render_dpi,
            use_existing_rendered_pages=not args.force_render,
        )
        print("experiment_database=" + format_console_path(result["experiment_database"]))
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
    else:
        result = extract_latest_first_ten(
            source_database=args.source_database,
            output_root=args.output_root,
            question_limit=args.limit,
            render_dpi=args.render_dpi,
        )
        print("experiment_database=" + format_console_path(result["experiment_database"]))
        print("experiment_id=" + str(result["experiment_id"]))
        print("exam_key=" + result["exam_key"])
        print("image_count=" + str(result["image_count"]))


if __name__ == "__main__":
    main()
