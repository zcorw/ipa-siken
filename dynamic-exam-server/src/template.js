const fs = require("node:fs");

const templateCache = new Map();

function escapeHtml(value) {
  if (value === null || value === undefined) {
    return "";
  }

  return String(value).replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&":
        return "&amp;";
      case "<":
        return "&lt;";
      case ">":
        return "&gt;";
      case '"':
        return "&quot;";
      case "'":
        return "&#39;";
      default:
        return character;
    }
  });
}

function compileTemplate(source) {
  const matcher = /<%([=-]?)([\s\S]*?)%>/g;
  let cursor = 0;
  let body = "let __out = '';\n";
  body += "const __append = (value) => { __out += value == null ? '' : value; };\n";

  for (const match of source.matchAll(matcher)) {
    const [token, flag, code] = match;
    const literal = source.slice(cursor, match.index);

    if (literal) {
      body += `__append(${JSON.stringify(literal)});\n`;
    }

    if (flag === "=") {
      body += `__append(escapeHtml(${code.trim()}));\n`;
    } else if (flag === "-") {
      body += `__append(${code.trim()});\n`;
    } else {
      body += `${code}\n`;
    }

    cursor = match.index + token.length;
  }

  const trailing = source.slice(cursor);
  if (trailing) {
    body += `__append(${JSON.stringify(trailing)});\n`;
  }

  body += "return __out;";

  return new Function("locals", "escapeHtml", `with (locals) {\n${body}\n}`);
}

function renderTemplateFile(filePath, locals) {
  let compiled = templateCache.get(filePath);

  if (!compiled) {
    compiled = compileTemplate(fs.readFileSync(filePath, "utf8"));
    templateCache.set(filePath, compiled);
  }

  return compiled(locals, escapeHtml);
}

module.exports = {
  escapeHtml,
  renderTemplateFile,
};
