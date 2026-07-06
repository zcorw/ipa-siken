const path = require("node:path");

const { renderTemplateFile } = require("./template");

const VIEW_PATH = path.join(__dirname, "..", "views", "exam.html");

function safeJson(value) {
  return JSON.stringify(value).replace(/</g, "\\u003c");
}

function renderExamPage({ exams, exam }) {
  return renderTemplateFile(VIEW_PATH, {
    answerStorageKey: `ipa-exam:${exam.examKey}`,
    exam,
    exams,
    json: safeJson,
    pageTitle: `${exam.title || exam.examMonthDisplay} IPA 試験`,
  });
}

module.exports = {
  renderExamPage,
};
