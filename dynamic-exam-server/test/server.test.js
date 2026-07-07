const assert = require("node:assert/strict");
const test = require("node:test");

const { createServer } = require("../src/server");

test("serves the latest exam page and screenshot assets", async (t) => {
  const server = await createServer();

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());

  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  const rootResponse = await fetch(`${baseUrl}/`, { redirect: "manual" });
  const rootHtml = await rootResponse.text();

  assert.equal(rootResponse.status, 200);
  assert.match(rootHtml, /id="resumeEntry"/);
  assert.match(rootHtml, /ipa-exam:last-exam/);
  assert.match(rootHtml, /function examQuestionStorageKey\(examKeyValue\)/);
  assert.match(rootHtml, /window\.location\.replace\("\/exam\/" \+ encodeURIComponent\(savedExamKey\) \+ hash\)/);

  const latestMatch = rootHtml.match(/href="([^"]+)"/);
  assert.ok(latestMatch);

  const pageResponse = await fetch(`${baseUrl}${latestMatch[1]}`);
  const html = await pageResponse.text();

  assert.equal(pageResponse.status, 200);
  assert.match(html, /id="examSwitch"/);
  assert.match(html, /\/screenshots\/2026-06\/q06\.png/);

  const imageResponse = await fetch(`${baseUrl}/screenshots/2026-06/q06.png`);

  assert.equal(imageResponse.status, 200);
  assert.equal(imageResponse.headers.get("content-type"), "image/png");

  const pdfResponse = await fetch(
    `${baseUrl}/pdf/2026%E5%B9%B4%E5%BA%A6/2026-06/2026-06-14_%E5%95%8F%E9%A1%8C.pdf`,
  );

  assert.equal(pdfResponse.status, 200);
  assert.equal(pdfResponse.headers.get("content-type"), "application/pdf");
});

test("serves FE public exam pages and assets", async (t) => {
  const server = await createServer();

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());

  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  const pageResponse = await fetch(`${baseUrl}/exam/fe-public-2026r08-kamoku-b`);
  const html = await pageResponse.text();

  assert.equal(pageResponse.status, 200);
  assert.match(html, /<h1>2026年度 FE公開問題 科目B<\/h1>/);
  assert.match(html, /FE公開問題 科目B/);
  assert.match(html, /\/screenshots\/fe-public-2026r08-kamoku-b\/q06\.png/);
  assert.match(html, />コ</);

  const imageResponse = await fetch(
    `${baseUrl}/screenshots/fe-public-2026r08-kamoku-b/q06.png`,
  );

  assert.equal(imageResponse.status, 200);
  assert.equal(imageResponse.headers.get("content-type"), "image/png");

  const pdfResponse = await fetch(
    `${baseUrl}/pdf/FE%E5%85%AC%E9%96%8B%E5%95%8F%E9%A1%8C/2026/2026r08_fe_kamoku_b_qs.pdf`,
  );

  assert.equal(pdfResponse.status, 200);
  assert.equal(pdfResponse.headers.get("content-type"), "application/pdf");
});
