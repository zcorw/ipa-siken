import unittest

from tools.generate_static_exam_page import (
    build_exam_payload,
    format_console_path,
    find_database,
    render_exam_html,
    static_output_name_for_exam,
)


class StaticExamPageTests(unittest.TestCase):
    def test_find_database_uses_screenshot_database(self):
        database_path = find_database()

        self.assertEqual(database_path.name, "question_screenshots.sqlite")
        self.assertIn("question_screenshots", database_path.as_posix())

    def test_build_and_render_latest_static_exam_page(self):
        database_path = find_database()

        payload = build_exam_payload(database_path, "2026年度_2026-06_01")
        html = render_exam_html(payload)

        self.assertEqual(payload["exam"]["exam_key"], "2026年度_2026-06_01")
        self.assertEqual(len(payload["questions"]), 60)
        self.assertIn("2026年6月", html)
        self.assertIn("data-question-card", html)
        self.assertEqual(html.count("data-question-card"), 60)
        self.assertIn("id=\"toggleAnswers\"", html)
        self.assertEqual(html.count('class="question-screenshot"'), 60)
        self.assertEqual(html.count('class="option-label"'), 240)
        self.assertNotIn('<span class="option-text">', html)
        self.assertNotIn("OCR", html)
        self.assertIn("question_screenshots.sqlite", html)

    def test_question_six_uses_experiment_screenshot(self):
        database_path = find_database()

        payload = build_exam_payload(database_path, "2026年度_2026-06_01")
        question_six = next(
            question for question in payload["questions"] if question["number"] == 6
        )
        html = render_exam_html(payload)

        self.assertEqual(question_six["screenshot"]["source_pdf_page"], 6)
        self.assertEqual(
            question_six["screenshot"]["src"],
            "../experiments/question_screenshots/2026-06/q06.png",
        )
        self.assertIn("class=\"question-screenshot\"", html)
        self.assertIn("../experiments/question_screenshots/2026-06/q06.png", html)

    def test_screenshot_page_uses_neutral_nav_without_copy_buttons(self):
        database_path = find_database()

        payload = build_exam_payload(database_path, "2026年度_2026-06_01")
        html = render_exam_html(payload)

        self.assertEqual(html.count('class="nav-dot pending"'), 60)
        self.assertNotIn("nav-dot parsed", html)
        self.assertNotIn("nav-dot raw", html)
        self.assertNotIn("nav-dot empty", html)
        self.assertNotIn('class="copy-screenshot-button"', html)
        self.assertNotIn("data-copy-screenshot", html)
        self.assertNotIn("copyQuestionScreenshot", html)
        self.assertNotIn("ClipboardItem", html)
        self.assertNotIn("removeUnavailableCopyButtons", html)
        self.assertNotIn("copyImageElementFallback", html)

    def test_console_path_output_is_ascii_safe(self):
        text = format_console_path("IPA_修了試験_過去問題・解答/static-exam-2026-06.html")

        text.encode("ascii")
        self.assertIn("static-exam-2026-06.html", text)

    def test_static_output_name_uses_exam_month(self):
        name = static_output_name_for_exam(
            {"exam_month_dir": "2025-07", "sequence_in_month": 1}
        )

        self.assertEqual(name, "static-exam-2025-07.html")

    def test_rendered_storage_key_is_exam_specific(self):
        database_path = find_database()

        payload = build_exam_payload(database_path, "2026年度_2026-06_01")
        html = render_exam_html(payload)

        self.assertIn('data-storage-prefix="ipa-static-exam-2026-06"', html)


if __name__ == "__main__":
    unittest.main()
