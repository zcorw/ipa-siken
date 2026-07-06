import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.extract_fe_public_question_screenshots import (
    DEFAULT_FE_EXAM_KEYS,
    FE_CHOICE_LABELS,
    initialize_fe_choice_table,
    parse_answer_text,
    parse_fe_problem_pdf,
)


class FePublicQuestionScreenshotTests(unittest.TestCase):
    def test_parse_fe_problem_pdf_name(self):
        parsed = parse_fe_problem_pdf(Path("2026r08_fe_kamoku_a_qs.pdf"))

        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.year, 2026)
        self.assertEqual(parsed.release_code, "r08")
        self.assertEqual(parsed.exam_key, "fe-public-2026r08-kamoku-a")
        self.assertEqual(parsed.answer_filename, "2026r08_fe_kamoku_a_ans.pdf")
        self.assertEqual(parsed.question_count_expected, 20)
        self.assertEqual(parsed.exam_month_dir, "fe-public-2026r08-kamoku-a")

    def test_parse_answer_text_handles_two_column_answer_tables(self):
        answers = parse_answer_text(
            """
            問番号 正解 問番号 正解
            問 1 イ 問 11 ア
            問 2 ウ 問 12 ウ
            問 10 エ 問 20 イ
            """
        )

        self.assertEqual(answers[1], "イ")
        self.assertEqual(answers[2], "ウ")
        self.assertEqual(answers[10], "エ")
        self.assertEqual(answers[20], "イ")

    def test_choice_table_schema_can_store_fe_extended_choices(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            database_path = Path(tmp_dir) / "screenshots.sqlite"
            with sqlite3.connect(database_path) as connection:
                initialize_fe_choice_table(connection)
                connection.execute(
                    """
                    insert into screenshot_question_choices (
                      experiment_id, question_number, choice_label, display_order
                    )
                    values (1, 6, ?, 10)
                    """,
                    ("コ",),
                )
                row = connection.execute(
                    """
                    select choice_label
                    from screenshot_question_choices
                    where experiment_id = 1 and question_number = 6
                    """
                ).fetchone()

        self.assertEqual(row[0], "コ")

    def test_fe_public_manifest_targets_all_problem_pdfs_under_source_folder(self):
        self.assertEqual(len(DEFAULT_FE_EXAM_KEYS), 12)
        self.assertIn("fe-public-2026r08-kamoku-a", DEFAULT_FE_EXAM_KEYS)
        self.assertIn("fe-public-2026r08-kamoku-b", DEFAULT_FE_EXAM_KEYS)
        self.assertIn("fe-public-2026r08-sg", DEFAULT_FE_EXAM_KEYS)
        self.assertEqual(FE_CHOICE_LABELS[:4], ["ア", "イ", "ウ", "エ"])
        self.assertEqual(FE_CHOICE_LABELS[-1], "コ")


if __name__ == "__main__":
    unittest.main()
