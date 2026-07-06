const fs = require("node:fs");
const path = require("node:path");

const {
  DEFAULT_DATABASE_PATH,
  documentHref,
  screenshotHref,
} = require("./paths");

const CHOICES = ["ア", "イ", "ウ", "エ"];

let sqlJsPromise;

function loadSqlJs() {
  if (!sqlJsPromise) {
    const initSqlJs = require("sql.js");
    const sqlJsFile = require.resolve("sql.js/dist/sql-wasm.js");
    const sqlJsDirectory = path.dirname(sqlJsFile);

    sqlJsPromise = initSqlJs({
      locateFile: (file) => path.join(sqlJsDirectory, file),
    });
  }

  return sqlJsPromise;
}

function all(database, sql, params = []) {
  const statement = database.prepare(sql);
  const rows = [];

  try {
    statement.bind(params);
    while (statement.step()) {
      rows.push(statement.getAsObject());
    }
  } finally {
    statement.free();
  }

  return rows;
}

function one(database, sql, params = []) {
  return all(database, sql, params)[0] || null;
}

function numberOrNull(value) {
  if (value === null || value === undefined || value === "") {
    return null;
  }

  return Number(value);
}

function tableExists(database, tableName) {
  return Boolean(
    one(database, "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", [
      tableName,
    ]),
  );
}

function examTitle(row) {
  return `${row.fiscalYearDisplay} ${row.examMonthDisplay}`;
}

function examLabel(row) {
  const datePart = row.examDate ? ` ${row.examDate}` : "";
  return `${row.examMonthDisplay}${datePart}`;
}

function mapExamRow(row) {
  const questionCount = Number(
    row.screenshotCount || row.questionCountExpected || row.questionLimit || 0,
  );

  return {
    experimentId: Number(row.experimentId),
    examKey: row.examKey,
    fiscalYearDisplay: row.fiscalYearDisplay,
    examMonthDisplay: row.examMonthDisplay,
    examMonthDir: row.examMonthDir,
    examDate: row.examDate || "",
    fiscalYearDir: row.fiscalYearDir || "",
    sequenceInMonth: numberOrNull(row.sequenceInMonth),
    questionCount,
    answerCount: numberOrNull(row.answerCount),
    passingTotal: numberOrNull(row.passingTotal),
    passingRequired: numberOrNull(row.passingRequired),
    passingCriteriaText: row.passingCriteriaText || "",
    title: examTitle(row),
    label: examLabel(row),
  };
}

function mapDocumentRow(row) {
  return {
    kind: row.kind,
    label: row.label || row.originalFilename || row.kind,
    originalFilename: row.originalFilename || "",
    localPath: row.localPath,
    bytes: numberOrNull(row.bytes),
    sha256: row.sha256 || "",
    href: documentHref(row.localPath),
  };
}

function mapQuestionRow(row) {
  return {
    number: Number(row.number),
    sourcePdfPage: Number(row.sourcePdfPage),
    imagePath: row.imagePath,
    imageUrl: screenshotHref(row.imagePath),
    pixelWidth: Number(row.pixelWidth),
    pixelHeight: Number(row.pixelHeight),
    correctChoice: row.correctChoice || "",
    choices: CHOICES.slice(),
  };
}

function questionChoicesByNumber(database, experimentId) {
  if (!tableExists(database, "screenshot_question_choices")) {
    return new Map();
  }

  const rows = all(
    database,
    `
      SELECT
        question_number AS questionNumber,
        choice_label AS choiceLabel
      FROM screenshot_question_choices
      WHERE experiment_id = ?
      ORDER BY question_number, display_order, id
    `,
    [experimentId],
  );
  const choices = new Map();

  rows.forEach((row) => {
    const questionNumber = Number(row.questionNumber);
    const existing = choices.get(questionNumber) || [];
    existing.push(row.choiceLabel);
    choices.set(questionNumber, existing);
  });

  return choices;
}

class ExamStore {
  constructor(database, databasePath) {
    this.database = database;
    this.databasePath = databasePath;
  }

  listExams() {
    return all(
      this.database,
      `
        WITH latest AS (
          SELECT exam_key, MAX(id) AS experiment_id
          FROM screenshot_experiments
          GROUP BY exam_key
        )
        SELECT
          e.id AS experimentId,
          e.exam_key AS examKey,
          e.fiscal_year_display AS fiscalYearDisplay,
          e.exam_month_display AS examMonthDisplay,
          e.exam_month_dir AS examMonthDir,
          e.exam_date AS examDate,
          e.question_limit AS questionLimit,
          m.sequence_in_month AS sequenceInMonth,
          m.fiscal_year_dir AS fiscalYearDir,
          m.question_count_expected AS questionCountExpected,
          m.answer_count AS answerCount,
          m.passing_total AS passingTotal,
          m.passing_required AS passingRequired,
          m.passing_criteria_text AS passingCriteriaText,
          (
            SELECT COUNT(*)
            FROM question_screenshots q
            WHERE q.experiment_id = e.id
          ) AS screenshotCount
        FROM latest l
        JOIN screenshot_experiments e ON e.id = l.experiment_id
        LEFT JOIN screenshot_exam_metadata m ON m.experiment_id = e.id
        ORDER BY e.exam_date, e.exam_month_dir, m.sequence_in_month
      `,
    ).map(mapExamRow);
  }

  latestExamKey() {
    const exams = this.listExams();
    const latest = exams.at(-1);

    return latest ? latest.examKey : null;
  }

  loadExam(examKey) {
    const examRow = one(
      this.database,
      `
        SELECT
          e.id AS experimentId,
          e.exam_key AS examKey,
          e.fiscal_year_display AS fiscalYearDisplay,
          e.exam_month_display AS examMonthDisplay,
          e.exam_month_dir AS examMonthDir,
          e.exam_date AS examDate,
          e.question_limit AS questionLimit,
          m.sequence_in_month AS sequenceInMonth,
          m.fiscal_year_dir AS fiscalYearDir,
          m.question_count_expected AS questionCountExpected,
          m.answer_count AS answerCount,
          m.passing_total AS passingTotal,
          m.passing_required AS passingRequired,
          m.passing_criteria_text AS passingCriteriaText,
          (
            SELECT COUNT(*)
            FROM question_screenshots q
            WHERE q.experiment_id = e.id
          ) AS screenshotCount
        FROM screenshot_experiments e
        LEFT JOIN screenshot_exam_metadata m ON m.experiment_id = e.id
        WHERE e.exam_key = ?
        ORDER BY e.id DESC
        LIMIT 1
      `,
      [examKey],
    );

    if (!examRow) {
      return null;
    }

    const exam = mapExamRow(examRow);
    const documents = all(
      this.database,
      `
        SELECT
          kind,
          label,
          original_filename AS originalFilename,
          local_path AS localPath,
          bytes,
          sha256
        FROM screenshot_exam_documents
        WHERE experiment_id = ?
        ORDER BY
          CASE kind
            WHEN 'problem' THEN 0
            WHEN 'answer' THEN 1
            ELSE 2
          END,
          id
      `,
      [exam.experimentId],
    ).map(mapDocumentRow);

    const choiceMap = questionChoicesByNumber(this.database, exam.experimentId);
    const questions = all(
      this.database,
      `
        SELECT
          q.question_number AS number,
          q.source_pdf_page AS sourcePdfPage,
          q.image_path AS imagePath,
          q.pixel_width AS pixelWidth,
          q.pixel_height AS pixelHeight,
          a.correct_choice AS correctChoice
        FROM question_screenshots q
        LEFT JOIN screenshot_question_answers a
          ON a.experiment_id = q.experiment_id
         AND a.question_number = q.question_number
        WHERE q.experiment_id = ?
        ORDER BY q.question_number
      `,
      [exam.experimentId],
    ).map((row) => {
      const question = mapQuestionRow(row);
      const choices = choiceMap.get(question.number);

      return choices && choices.length ? { ...question, choices } : question;
    });

    return {
      ...exam,
      documents,
      questions,
    };
  }

  close() {
    this.database.close();
  }
}

async function createStore(options = {}) {
  const databasePath = path.resolve(
    options.databasePath || process.env.IPA_SCREENSHOT_DB || DEFAULT_DATABASE_PATH,
  );

  if (!fs.existsSync(databasePath)) {
    throw new Error(`SQLite database not found: ${databasePath}`);
  }

  const SQL = await loadSqlJs();
  const fileBuffer = fs.readFileSync(databasePath);
  const database = new SQL.Database(new Uint8Array(fileBuffer));

  return new ExamStore(database, databasePath);
}

module.exports = {
  CHOICES,
  ExamStore,
  createStore,
};
