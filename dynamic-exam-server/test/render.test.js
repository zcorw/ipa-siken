const assert = require("node:assert/strict");
const test = require("node:test");

const { renderExamPage } = require("../src/render");

test("renders with the static exam page layout markers", () => {
  const html = renderExamPage({
    exams: [
      {
        examKey: "2025年度_2026-01_01",
        title: "2026年1月",
      },
      {
        examKey: "2026年度_2026-06_01",
        title: "2026年6月",
      },
    ],
    exam: {
      examKey: "2026年度_2026-06_01",
      title: "2026（令和8）年度 2026年6月",
      examMonthDisplay: "2026年6月",
      passingCriteriaText: "合格基準：60問中36問以上",
      documents: [],
      questions: [
        {
          number: 6,
          imageUrl: "/screenshots/2026-06/q06.png",
          imagePath: "2026-06/q06.png",
          pixelWidth: 1301,
          pixelHeight: 780,
          correctChoice: "ウ",
          choices: ["ア", "イ", "ウ", "エ"],
        },
        {
          number: 7,
          imageUrl: "/screenshots/2026-06/q07.png",
          imagePath: "2026-06/q07.png",
          pixelWidth: 1301,
          pixelHeight: 560,
          correctChoice: "ア",
          choices: ["ア", "イ", "ウ", "エ"],
        },
      ],
    },
  });

  assert.match(html, /class="site-header"/);
  assert.match(html, /class="brand-mark">IPA/);
  assert.match(html, /class="exam-title-band"/);
  assert.match(html, /class="panel"/);
  assert.match(html, /id="progressBar"/);
  assert.match(html, /id="wrongCount"/);
  assert.match(html, /id="openQuestionDrawer"/);
  assert.match(html, /id="questionDrawer"/);
  assert.match(html, /id="clearAnswers"/);
  assert.match(html, /data-clear-answers/);
  assert.match(html, /id="prevQuestion"/);
  assert.match(html, /id="nextQuestion"/);
  assert.match(html, /id="resumeLastPosition"/);
  assert.match(html, /data-resume-last/);
  assert.match(html, /class="question-list-launcher"/);
  assert.match(html, /class="question-pager"/);
  assert.match(html, /data-toggle-answers/);
  assert.match(html, /data-answer-feedback="6"/);
  assert.match(html, /role="status"/);
  assert.match(html, /aria-live="polite"/);
  assert.match(html, /正解です。/);
  assert.match(html, /不正解です。/);
  assert.match(html, /updateAnswerFeedback/);
  assert.match(html, /window\.localStorage\.removeItem\(storageKey\(question\.number\)\)/);
  assert.match(html, /const lastExamStorageKey = "ipa-exam:last-exam"/);
  assert.match(html, /function examQuestionStorageKey\(examKeyValue\)/);
  assert.match(html, /storagePrefix \+ ":current-question"/);
  assert.match(html, /const initialStoredQuestionNumber = window\.localStorage\.getItem\(currentQuestionStorageKey\(\)\)/);
  assert.match(html, /function nextQuestionNumber\(questionNumber\)/);
  assert.match(html, /function rememberAnswerProgress\(questionNumber\)/);
  assert.match(html, /window\.localStorage\.setItem\(lastExamStorageKey, examKey\)/);
  assert.match(html, /window\.localStorage\.setItem\(currentQuestionStorageKey\(\), String\(nextQuestionNumber\(questionNumber\)\)\)/);
  assert.match(html, /window\.localStorage\.removeItem\(currentQuestionStorageKey\(\)\)/);
  assert.match(html, /window\.location\.href = "\/exam\/" \+ encodeURIComponent\(savedExamKey\) \+ hash/);
  assert.doesNotMatch(html, /rememberPosition\(activeQuestion\.number\)/);
  assert.match(html, /feedback\.hidden = true/);
  assert.match(html, /feedback\.classList\.remove\("is-correct", "is-incorrect"\)/);
  assert.match(html, /let wrong = 0/);
  assert.match(html, /const isIncorrect = checked\.value !== question\.correctChoice/);
  assert.match(html, /wrong \+= 1/);
  assert.match(html, /nav\.classList\.toggle\("incorrect", isIncorrect\)/);
  assert.match(html, /wrongCount\.textContent = wrong \+ " 問"/);
  assert.match(html, /class="nav-dot pending"/);
  assert.match(html, /class="question-screenshot"/);
  assert.match(html, /class="option label-only"/);
  assert.match(html, /class="question-card is-active"/);
  assert.match(html, /data-question="7"\s+hidden/);
  assert.match(html, /id="examSwitch"/);
  assert.match(html, /2026年6月/);
  assert.match(html, /\/screenshots\/2026-06\/q06\.png/);
  assert.match(html, /value="ア"/);
  assert.match(html, /value="ウ"/);
  assert.match(html, /value="イ"/);
  assert.match(html, /value="エ"/);
  assert.doesNotMatch(html, /class="notice"/);
  assert.doesNotMatch(html, /class="summary-strip"/);
  assert.doesNotMatch(html, /class="question-toolbar"/);
  assert.doesNotMatch(html, /class="question-position"/);
  assert.doesNotMatch(html, /OCR/i);

  const progressIndex = html.indexOf('id="progressBar"');
  const openDrawerIndex = html.indexOf('id="openQuestionDrawer"');
  const contentIndex = html.indexOf('<section class="content">');
  const firstQuestionIndex = html.indexOf("data-question-card");
  const toggleAnswerIndex = html.indexOf("data-toggle-answers");
  const screenshotIndex = html.indexOf('class="question-screenshot"');
  const optionsIndex = html.indexOf('class="options label-only-options"');
  const feedbackIndex = html.indexOf("data-answer-feedback");
  const pagerIndex = html.indexOf('class="question-pager"');
  const pagerCloseIndex = html.indexOf("</nav>", pagerIndex);
  const q6StartIndex = html.indexOf('id="q6"');
  const q6EndIndex = html.indexOf("</article>", q6StartIndex);
  const q6Html = html.slice(q6StartIndex, q6EndIndex);
  const q6ChoiceValues = Array.from(
    q6Html.matchAll(/<input type="radio" name="q6" value="([^"]+)">/g),
    (match) => match[1],
  );

  assert.ok(openDrawerIndex < progressIndex);
  assert.ok(openDrawerIndex < contentIndex);
  assert.ok(firstQuestionIndex < toggleAnswerIndex);
  assert.ok(toggleAnswerIndex < screenshotIndex);
  assert.ok(optionsIndex < feedbackIndex);
  assert.ok(firstQuestionIndex < pagerIndex);
  assert.deepEqual(q6ChoiceValues, ["ア", "イ", "ウ", "エ"]);
  assert.equal(html.slice(pagerIndex, pagerCloseIndex).includes('class="current-question"'), false);
});
