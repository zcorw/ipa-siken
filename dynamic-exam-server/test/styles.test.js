const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const css = fs.readFileSync(path.join(__dirname, "..", "public", "styles.css"), "utf8");

function assertRounded(selectorPattern) {
  const pattern = new RegExp(`${selectorPattern}\\s*\\{[^}]*border-radius\\s*:`, "s");
  assert.match(css, pattern);
}

test("rounds button components and visible block components", () => {
  [
    "\\.button",
    "\\.brand-mark",
    "\\.top-links a,\\s*\\.exam-picker",
    "\\.exam-date",
    "\\.panel,\\s*\\.question-card,\\s*\\.notice",
    "\\.source-link",
    "\\.progress-track",
    "\\.progress-stats",
    "\\.question-list-launcher",
    "\\.nav-dot",
    "\\.nav-dot\\.incorrect",
    "\\.answer-toggle",
    "\\.answer-feedback",
    "\\.question-pager",
    "\\.question-screenshot",
    "\\.question-screenshot img",
    "\\.option",
    "\\.option-label",
    "\\.question-drawer",
    "\\.drawer-close",
  ].forEach(assertRounded);
});

test("does not pad the question screenshot figure", () => {
  assert.doesNotMatch(css, /\.question-screenshot\s*\{[^}]*padding\s*:/s);
});
