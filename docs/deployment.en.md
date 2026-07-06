# IPA Screenshot Exam Server Deployment Guide

This document explains how to deploy `dynamic-exam-server`. The service is a single Node.js application that renders server-side templates and reads exam metadata, question screenshots, and answers from SQLite.

## Repository Layout

```text
/opt/ipa-exam-server
├── dynamic-exam-server/              # Node.js service source
├── experiments/question_screenshots/ # SQLite database and question screenshots
├── experiments/pdf_archive/          # PDF archive used by page links
├── tools/                            # Screenshot data generation scripts
├── .dockerignore
└── .gitignore
```

The service uses these paths by default:

- `experiments/question_screenshots/question_screenshots.sqlite`
- `experiments/question_screenshots/<exam-month>/qXX.png`
- `experiments/pdf_archive/<fiscal-year>/<exam-month>/*.pdf`, used by PDF links in the UI

Note: the root-level `IPA_修了試験_過去問題・解答/` directory is raw PDF source material and is ignored by `.gitignore`. Docker builds no longer depend on it; they use the curated PDFs under `experiments/pdf_archive/`.

## Requirements

For local execution:

- Node.js 20 or later
- npm

For Docker deployment:

- Docker 24 or later
- The Docker build context must be the repository root: `/opt/ipa-exam-server`

## Local Run

Run from the repository root:

```bash
cd /opt/ipa-exam-server/dynamic-exam-server
npm ci
npm start
```

Default URL:

```text
http://127.0.0.1:8781/
```

Health check:

```bash
curl -fsS http://127.0.0.1:8781/health
```

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `HOST` | `127.0.0.1`, `0.0.0.0` inside Docker | Server bind address |
| `PORT` | `8781` | Server port |
| `IPA_SCREENSHOT_DB` | `../experiments/question_screenshots/question_screenshots.sqlite` | Custom SQLite database path |

Example with a custom local port:

```bash
export PORT=8782
npm start
```

## Docker Build

Run the build from the repository root, not from `dynamic-exam-server/`:

```bash
cd /opt/ipa-exam-server
docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server:local .
```

The current image packages:

- Service source, templates, and styles
- SQLite and question screenshots from `experiments/question_screenshots/`
- PDF archive from `experiments/pdf_archive/`

## Docker Run

```bash
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

If a container with the same name already exists:

```bash
docker rm -f ipa-exam-server-local
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

Open:

```text
http://127.0.0.1:8781/
```

Check container status:

```bash
docker ps --filter "name=ipa-exam-server-local"
docker logs ipa-exam-server-local
```

Health check:

```bash
curl -fsS http://127.0.0.1:8781/health
```

## Updating a Deployment

When source code, styles, templates, SQLite data, or screenshots change, rebuild the image and restart the container:

```bash
cd /opt/ipa-exam-server
docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server:local .
docker rm -f ipa-exam-server-local
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

Verify the page and a screenshot asset:

```bash
curl -fsS http://127.0.0.1:8781/ -o /dev/null
curl -fsS http://127.0.0.1:8781/screenshots/2026-06/q06.png -o /dev/null
```

## Tests

Run tests before deployment:

```bash
cd /opt/ipa-exam-server/dynamic-exam-server
npm test
```

The tests cover:

- SQLite data loading
- Page template rendering
- Static asset serving
- Dockerfile and `.dockerignore` structure
- Key UI style selectors

## Git Tracking Guidance

Recommended for git:

- `dynamic-exam-server/` source, templates, styles, tests, `package.json`, `package-lock.json`, and `Dockerfile`
- SQLite and screenshots under `experiments/question_screenshots/`
- PDFs actually used by the page under `experiments/pdf_archive/`
- Screenshot generation scripts under `tools/`
- `.gitattributes`, `.gitignore`, and `.dockerignore`
- Deployment docs under `docs/`

Recommended to exclude:

- `node_modules/`
- `.server.*`
- `server.*.log`
- `tmp/`
- `experiment_tmp/`
- `IPA_修了試験_過去問題・解答/`

## Committing Binary Files With Git LFS

The repository configures these binary files for Git LFS in `.gitattributes`:

```text
experiments/pdf_archive/**/*.pdf
experiments/question_screenshots/**/*.png
experiments/question_screenshots/*.sqlite
```

Install and enable Git LFS before the first commit:

```bash
git lfs install
```

Check the tracking rules:

```bash
git lfs track
cat .gitattributes
```

Add and commit the binary data:

```bash
git add .gitattributes
git add experiments/pdf_archive
git add experiments/question_screenshots
git commit -m "chore: add screenshot exam binary assets"
git lfs ls-files
git push
```

In a fresh environment:

```bash
git lfs install
git clone <repository-url> /opt/ipa-exam-server
cd /opt/ipa-exam-server
git lfs pull
```

Note: hosted Git providers such as GitHub and GitLab usually enforce LFS storage and bandwidth quotas. Confirm the remote repository quota before pushing these assets.

## Troubleshooting

### Docker build cannot find `experiments/pdf_archive`

Confirm the Git LFS files have been pulled:

```bash
git lfs pull
```

Then confirm the directory exists:

```bash
test -d experiments/pdf_archive
```

### The container starts but the host cannot access the service

Confirm the port mapping:

```bash
docker ps --filter "name=ipa-exam-server-local"
```

The output should include:

```text
0.0.0.0:8781->8781/tcp
```

### The page opens but screenshots return 404

Confirm `experiments/question_screenshots/` exists in the repository root at build time and contains the corresponding `qXX.png` files.
