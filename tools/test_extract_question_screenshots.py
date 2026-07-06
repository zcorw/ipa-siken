import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.extract_question_screenshots import (
    FIRST_TEN_CROPS,
    QuestionMarkerHit,
    filter_marker_hits_by_x_position,
    initialize_experiment_database,
    select_exams_in_year_range,
)


class QuestionScreenshotExperimentTests(unittest.TestCase):
    def test_first_ten_crop_manifest_has_valid_question_rectangles(self):
        self.assertEqual(
            [spec.question_number for spec in FIRST_TEN_CROPS],
            list(range(1, 11)),
        )
        self.assertEqual(
            [spec.source_pdf_page for spec in FIRST_TEN_CROPS],
            [4, 4, 5, 5, 5, 6, 6, 6, 7, 7],
        )

        for spec in FIRST_TEN_CROPS:
            left, top, right, bottom = spec.crop_ratio
            self.assertLess(left, right)
            self.assertLess(top, bottom)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(right, 1)
            self.assertLessEqual(bottom, 1)

    def test_initialize_experiment_database_creates_expected_tables(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            db_path = Path(tmp_dir) / "screenshots.sqlite"

            initialize_experiment_database(db_path)

            with sqlite3.connect(db_path) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "select name from sqlite_master where type='table'"
                    )
                }

        self.assertIn("screenshot_experiments", tables)
        self.assertIn("question_screenshots", tables)
        self.assertIn("screenshot_exam_metadata", tables)
        self.assertIn("screenshot_exam_documents", tables)
        self.assertIn("screenshot_question_answers", tables)
        self.assertIn("screenshot_question_choices", tables)

    def test_select_exams_in_calendar_year_range(self):
        source_database = next(Path.cwd().rglob("question_screenshots.sqlite"))

        exams = select_exams_in_year_range(source_database, 2023, 2026)

        self.assertEqual(len(exams), 14)
        self.assertEqual(exams[0]["exam_month_dir"], "2023-01")
        self.assertEqual(exams[-1]["exam_month_dir"], "2026-06")
        self.assertEqual(sum(exam["question_count_expected"] for exam in exams), 860)

    def test_marker_hit_filter_removes_x_position_outliers(self):
        hits = [
            QuestionMarkerHit(page_number=4, y=220, x=154, score=0.91),
            QuestionMarkerHit(page_number=4, y=760, x=151, score=0.88),
            QuestionMarkerHit(page_number=5, y=220, x=160, score=0.90),
            QuestionMarkerHit(page_number=32, y=1850, x=198, score=0.73),
        ]

        filtered = filter_marker_hits_by_x_position(hits, x_tolerance=35)

        self.assertEqual([hit.page_number for hit in filtered], [4, 4, 5])


if __name__ == "__main__":
    unittest.main()
