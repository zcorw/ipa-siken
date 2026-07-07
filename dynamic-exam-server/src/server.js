const fs = require("node:fs");
const fsp = require("node:fs/promises");
const http = require("node:http");
const path = require("node:path");

const { createStore } = require("./db");
const {
  ARCHIVE_ROOT,
  PUBLIC_ROOT,
  SCREENSHOT_ROOT,
  resolveUnderRoot,
} = require("./paths");
const { renderExamPage } = require("./render");

const DEFAULT_HOST = process.env.HOST || "127.0.0.1";
const DEFAULT_PORT = Number(process.env.PORT || 8781);

const CONTENT_TYPES = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".pdf": "application/pdf",
  ".png": "image/png",
};

function send(response, statusCode, body, headers = {}) {
  response.writeHead(statusCode, {
    "Content-Type": "text/plain; charset=utf-8",
    ...headers,
  });
  response.end(body);
}

function redirect(response, location) {
  response.writeHead(302, {
    Location: location,
  });
  response.end();
}

function renderResumeEntryPage(latestExamKey) {
  const latestExamPath = `/exam/${encodeURIComponent(latestExamKey)}`;
  const latestExamJson = JSON.stringify(latestExamKey);

  return `<!doctype html>
<html lang="ja">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>IPA 試験</title>
  </head>
  <body id="resumeEntry">
    <p>前回の続きへ移動しています。</p>
    <p><a href="${latestExamPath}">最新の試験を開く</a></p>
    <script>
      (function () {
        const lastExamStorageKey = "ipa-exam:last-exam";
        const fallbackExamKey = ${latestExamJson};

        function examQuestionStorageKey(examKeyValue) {
          return "ipa-exam:" + examKeyValue + ":current-question";
        }

        const savedExamKey = window.localStorage.getItem(lastExamStorageKey) || fallbackExamKey;
        const savedQuestion = savedExamKey ? window.localStorage.getItem(examQuestionStorageKey(savedExamKey)) : "";
        const hash = savedQuestion ? "#q" + savedQuestion : "";

        if (savedExamKey) {
          window.location.replace("/exam/" + encodeURIComponent(savedExamKey) + hash);
        }
      })();
    </script>
  </body>
</html>`;
}

async function serveFile(response, filePath, options = {}) {
  let stat;

  try {
    stat = await fsp.stat(filePath);
  } catch {
    send(response, 404, "Not found");
    return;
  }

  if (!stat.isFile()) {
    send(response, 404, "Not found");
    return;
  }

  const extension = path.extname(filePath).toLowerCase();
  response.writeHead(200, {
    "Cache-Control": options.cacheControl || "public, max-age=3600",
    "Content-Length": stat.size,
    "Content-Type": CONTENT_TYPES[extension] || "application/octet-stream",
  });
  fs.createReadStream(filePath).pipe(response);
}

function createRequestHandler(store) {
  return async function requestHandler(request, response) {
    const url = new URL(request.url, `http://${request.headers.host || "localhost"}`);
    const pathname = decodeURI(url.pathname);

    try {
      if (request.method !== "GET" && request.method !== "HEAD") {
        send(response, 405, "Method not allowed", { Allow: "GET, HEAD" });
        return;
      }

      if (pathname === "/health") {
        send(response, 200, JSON.stringify({ ok: true }), {
          "Content-Type": "application/json; charset=utf-8",
        });
        return;
      }

      if (pathname === "/" || pathname === "/exam") {
        const latestExamKey = store.latestExamKey();
        if (!latestExamKey) {
          send(response, 404, "No exams found");
          return;
        }

        response.writeHead(200, {
          "Cache-Control": "no-store",
          "Content-Type": CONTENT_TYPES[".html"],
        });
        response.end(renderResumeEntryPage(latestExamKey));
        return;
      }

      if (pathname.startsWith("/exam/")) {
        const examKey = decodeURIComponent(url.pathname.slice("/exam/".length));
        const exams = store.listExams();
        const exam = store.loadExam(examKey);

        if (!exam) {
          send(response, 404, "Exam not found");
          return;
        }

        const html = renderExamPage({ exams, exam });
        response.writeHead(200, {
          "Cache-Control": "no-store",
          "Content-Type": CONTENT_TYPES[".html"],
        });
        response.end(html);
        return;
      }

      if (pathname.startsWith("/assets/")) {
        const filePath = resolveUnderRoot(PUBLIC_ROOT, url.pathname.slice("/assets/".length));
        if (!filePath) {
          send(response, 403, "Forbidden");
          return;
        }

        await serveFile(response, filePath, { cacheControl: "no-cache" });
        return;
      }

      if (pathname.startsWith("/screenshots/")) {
        const filePath = resolveUnderRoot(
          SCREENSHOT_ROOT,
          url.pathname.slice("/screenshots/".length),
        );
        if (!filePath) {
          send(response, 403, "Forbidden");
          return;
        }

        await serveFile(response, filePath);
        return;
      }

      if (pathname.startsWith("/pdf/")) {
        const filePath = resolveUnderRoot(ARCHIVE_ROOT, url.pathname.slice("/pdf/".length));
        if (!filePath) {
          send(response, 403, "Forbidden");
          return;
        }

        await serveFile(response, filePath);
        return;
      }

      send(response, 404, "Not found");
    } catch (error) {
      console.error(error);
      send(response, 500, "Internal server error");
    }
  };
}

async function createServer(options = {}) {
  const store = await createStore(options);
  const server = http.createServer(createRequestHandler(store));

  server.on("close", () => {
    store.close();
  });

  return server;
}

async function main() {
  const server = await createServer();
  const host = DEFAULT_HOST;
  const port = DEFAULT_PORT;

  server.listen(port, host, () => {
    console.log(`IPA exam server listening on http://${host}:${port}`);
  });
}

if (require.main === module) {
  main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
}

module.exports = {
  createRequestHandler,
  createServer,
};
