const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

const {
  ARCHIVE_ROOT,
  documentHref,
} = require("../src/paths");

test("uses the experiments pdf archive as the PDF root", () => {
  assert.equal(path.basename(ARCHIVE_ROOT), "pdf_archive");
  assert.match(ARCHIVE_ROOT.replace(/\\/g, "/"), /\/experiments\/pdf_archive$/);
});

test("maps legacy PDF paths to the experiments pdf archive URL shape", () => {
  const href = documentHref(
    "IPA_修了試験_過去問題・解答\\2026年度\\2026-06\\2026-06-14_問題.pdf",
  );

  assert.equal(
    href,
    "/pdf/2026%E5%B9%B4%E5%BA%A6/2026-06/2026-06-14_%E5%95%8F%E9%A1%8C.pdf",
  );
});
