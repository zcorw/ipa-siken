const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const projectRoot = path.join(__dirname, "..");
const workspaceRoot = path.join(projectRoot, "..");

test("dockerfile packages the server with screenshot-backed data", () => {
  const dockerfile = fs.readFileSync(path.join(projectRoot, "Dockerfile"), "utf8");

  assert.match(dockerfile, /^FROM node:22-bookworm-slim/m);
  assert.match(dockerfile, /WORKDIR \/app\/dynamic-exam-server/);
  assert.match(dockerfile, /COPY dynamic-exam-server\/package\*\.json \.\//);
  assert.match(dockerfile, /RUN npm ci --omit=dev/);
  assert.match(dockerfile, /COPY dynamic-exam-server\/src \.\/src/);
  assert.match(dockerfile, /COPY dynamic-exam-server\/public \.\/public/);
  assert.match(dockerfile, /COPY dynamic-exam-server\/views \.\/views/);
  assert.match(
    dockerfile,
    /COPY experiments\/question_screenshots \/app\/experiments\/question_screenshots/,
  );
  assert.match(dockerfile, /COPY experiments\/pdf_archive \/app\/experiments\/pdf_archive/);
  assert.doesNotMatch(dockerfile, /IPA_修了試験_過去問題・解答/);
  assert.match(dockerfile, /ENV HOST=0\.0\.0\.0/);
  assert.match(dockerfile, /EXPOSE 8781/);
  assert.match(dockerfile, /HEALTHCHECK/);
  assert.match(dockerfile, /CMD \["node", "src\/server\.js"\]/);
});

test("dockerignore excludes local-only artifacts but keeps exam data in context", () => {
  const dockerignore = fs.readFileSync(path.join(workspaceRoot, ".dockerignore"), "utf8");

  assert.match(dockerignore, /^\.git$/m);
  assert.match(dockerignore, /^dynamic-exam-server\/node_modules$/m);
  assert.match(dockerignore, /^dynamic-exam-server\/\.server\.\*$/m);
  assert.match(dockerignore, /^dynamic-exam-server\/server\.\*\.log$/m);
  assert.match(dockerignore, /^\/FE公開問題$/m);
  assert.match(dockerignore, /^IPA_修了試験_過去問題・解答$/m);
  assert.doesNotMatch(dockerignore, /^experiments$/m);
});
