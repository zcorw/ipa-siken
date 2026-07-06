const assert = require("node:assert/strict");
const test = require("node:test");

const { createStore } = require("../src/db");

test("lists the latest screenshot-backed exams from sqlite", async () => {
  const store = await createStore();

  try {
    const exams = store.listExams();

    assert.equal(exams.length, 14);
    assert.equal(exams[0].examKey, "2022年度_2023-01_01");
    assert.equal(exams.at(-1).examKey, "2026年度_2026-06_01");
    assert.equal(exams.at(-1).questionCount, 60);
  } finally {
    store.close();
  }
});

test("loads screenshot-only question data for an exam", async () => {
  const store = await createStore();

  try {
    const exam = store.loadExam("2026年度_2026-06_01");
    const q6 = exam.questions.find((question) => question.number === 6);

    assert.equal(exam.examMonthDisplay, "2026年6月");
    assert.equal(exam.questions.length, 60);
    assert.equal(q6.imagePath, "2026-06/q06.png");
    assert.equal(q6.imageUrl, "/screenshots/2026-06/q06.png");
    assert.equal(q6.correctChoice, "ウ");
    assert.deepEqual(q6.choices, ["ア", "イ", "ウ", "エ"]);
    assert.ok(exam.documents.every((document) => document.href.startsWith("/pdf/")));
  } finally {
    store.close();
  }
});
