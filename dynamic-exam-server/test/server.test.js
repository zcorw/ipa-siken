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
  const location = rootResponse.headers.get("location");

  assert.equal(rootResponse.status, 302);
  assert.match(location, /^\/exam\//);

  const pageResponse = await fetch(`${baseUrl}${location}`);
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
