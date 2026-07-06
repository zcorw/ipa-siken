const path = require("node:path");

const PROJECT_ROOT = path.resolve(__dirname, "..");
const WORKSPACE_ROOT = path.resolve(PROJECT_ROOT, "..");
const DEFAULT_DATABASE_PATH = path.join(
  WORKSPACE_ROOT,
  "experiments",
  "question_screenshots",
  "question_screenshots.sqlite",
);
const SCREENSHOT_ROOT = path.join(WORKSPACE_ROOT, "experiments", "question_screenshots");
const ARCHIVE_ROOT = path.join(WORKSPACE_ROOT, "experiments", "pdf_archive");
const LEGACY_ARCHIVE_ROOT_NAME = "IPA_修了試験_過去問題・解答";
const PUBLIC_ROOT = path.join(PROJECT_ROOT, "public");

function encodeUrlPath(relativePath) {
  return String(relativePath)
    .replace(/\\/g, "/")
    .split("/")
    .filter(Boolean)
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

function archiveRelativePath(localPath) {
  const value = String(localPath || "").replace(/\\/g, "/");
  const markers = [path.basename(ARCHIVE_ROOT), LEGACY_ARCHIVE_ROOT_NAME];

  for (const archiveName of markers) {
    const marker = `${archiveName}/`;
    const markerIndex = value.indexOf(marker);

    if (markerIndex >= 0) {
      return value.slice(markerIndex + marker.length);
    }
  }

  if (path.isAbsolute(localPath)) {
    return path.relative(ARCHIVE_ROOT, localPath).replace(/\\/g, "/");
  }

  return value;
}

function documentHref(localPath) {
  return `/pdf/${encodeUrlPath(archiveRelativePath(localPath))}`;
}

function screenshotHref(imagePath) {
  return `/screenshots/${encodeUrlPath(imagePath)}`;
}

function resolveUnderRoot(root, requestPath) {
  const decoded = decodeURIComponent(requestPath).replace(/\\/g, "/");
  const parts = decoded.split("/").filter((part) => part && part !== ".");

  if (parts.some((part) => part === "..")) {
    return null;
  }

  const resolved = path.resolve(root, ...parts);
  const relative = path.relative(root, resolved);

  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    return null;
  }

  return resolved;
}

module.exports = {
  ARCHIVE_ROOT,
  DEFAULT_DATABASE_PATH,
  PROJECT_ROOT,
  PUBLIC_ROOT,
  SCREENSHOT_ROOT,
  WORKSPACE_ROOT,
  documentHref,
  encodeUrlPath,
  resolveUnderRoot,
  screenshotHref,
};
