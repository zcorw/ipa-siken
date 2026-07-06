const assert = require("node:assert/strict");
const test = require("node:test");

const { createStore } = require("../src/db");

test("lists the latest screenshot-backed exams from sqlite", async () => {
  const store = await createStore();

  try {
    const exams = store.listExams();

    assert.equal(exams.length, 26);
    assert.equal(exams[0].examKey, "2022年度_2023-01_01");
    assert.ok(exams.some((exam) => exam.examKey === "fe-public-2026r08-kamoku-a"));
    assert.ok(exams.some((exam) => exam.examKey === "fe-public-2026r08-kamoku-b"));
    assert.ok(exams.some((exam) => exam.examKey === "fe-public-2026r08-sg"));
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

test("loads FE public question screenshots and extended choices", async () => {
  const store = await createStore();

  try {
    const exam = store.loadExam("fe-public-2026r08-kamoku-b");
    const q6 = exam.questions.find((question) => question.number === 6);

    assert.equal(exam.examMonthDisplay, "FE公開問題 科目B");
    assert.equal(exam.questions.length, 6);
    assert.ok(q6.imagePath.startsWith("fe-public-2026r08-kamoku-b/"));
    assert.ok(q6.imageUrl.startsWith("/screenshots/fe-public-2026r08-kamoku-b/"));
    assert.ok(q6.choices.includes("コ"));
    assert.ok(q6.correctChoice);
    assert.ok(exam.documents.some((document) => document.kind === "problem"));
    assert.ok(exam.documents.some((document) => document.kind === "answer"));
  } finally {
    store.close();
  }
});
