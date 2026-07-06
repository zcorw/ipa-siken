# IPA Screenshot Exam Server

一个基于 IPA 修了試験过往试卷的截图式考试页面服务。项目使用 SQLite 记录试卷、题目截图和答案关系，Node.js 服务按需渲染考试页面，不依赖 OCR 文本来展示题干。

English deployment guide: [docs/deployment.en.md](docs/deployment.en.md)

中文部署说明：[docs/deployment.zh-CN.md](docs/deployment.zh-CN.md)

## 功能概览

- 动态切换不同考试试卷
- 每次只显示一道题，通过上一题、下一题和问题一览切换
- 题目区域展示 PDF 矩形截图
- 选项按钮固定为 `ア、イ、ウ、エ`
- 选择选项后立即提示 `正解です。` 或 `不正解です。`
- 可显示或隐藏正确答案
- Docker 容器化部署

## 目录结构

```text
.
├── dynamic-exam-server/              # Node.js 服务源码、模板、样式和测试
├── experiments/question_screenshots/ # SQLite 数据库和题目截图
├── experiments/pdf_archive/          # 页面 PDF 链接使用的归档文件
├── tools/                            # 截图数据生成脚本
├── docs/                             # 部署文档
├── .dockerignore
└── .gitignore
```

本地还可能存在 `IPA_修了試験_過去問題・解答/`。该目录保存原始 PDF 来源资料，已被 git 排除；服务和 Docker 镜像使用的是整理后的 `experiments/pdf_archive/`。

## 快速启动

```powershell
cd dynamic-exam-server
npm ci
npm start
```

默认访问：

```text
http://127.0.0.1:8781/
```

健康检查：

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8781/health
```

## Docker

从仓库根目录构建镜像：

```powershell
docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server:local .
```

运行容器：

```powershell
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

如果容器已存在：

```powershell
docker rm -f ipa-exam-server-local
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

## 测试

```powershell
cd dynamic-exam-server
npm test
```

测试覆盖 SQLite 读取、页面渲染、静态资源服务、Dockerfile 结构和关键样式选择器。

## 数据说明

服务默认读取：

- `experiments/question_screenshots/question_screenshots.sqlite`
- `experiments/question_screenshots/<exam-month>/qXX.png`
- `experiments/pdf_archive/<fiscal-year>/<exam-month>/*.pdf`

可通过环境变量覆盖数据库路径：

```powershell
$env:IPA_SCREENSHOT_DB = "D:\path\to\question_screenshots.sqlite"
npm start
```

## Git LFS

PDF、截图 PNG 和 SQLite 是二进制文件，仓库通过 `.gitattributes` 配置 Git LFS 跟踪：

```text
experiments/pdf_archive/**/*.pdf
experiments/question_screenshots/**/*.png
experiments/question_screenshots/*.sqlite
```

首次提交前执行：

```bash
git lfs install
git add .gitattributes experiments/pdf_archive experiments/question_screenshots
git lfs ls-files
```

## 更多文档

- [中文部署说明](docs/deployment.zh-CN.md)
- [English Deployment Guide](docs/deployment.en.md)

## FE public question screenshots

Place the raw FE public PDFs under `FE公開問題/<year>/`, then extract the
per-question screenshots into the same SQLite data set used by the exam page:

```powershell
python tools\extract_fe_public_question_screenshots.py
```

This script requires `pdfplumber` and `Pillow` in the Python environment. In
Codex local runtime, use the bundled Python if the system Python does not have
those packages.

The generated data is stored under:

```text
experiments/question_screenshots/question_screenshots.sqlite
experiments/question_screenshots/fe-public-*/
experiments/pdf_archive/FE公開問題/
```

The dynamic exam page can load these exams through the normal exam selector.
Generated PDF, PNG, and SQLite files are tracked through Git LFS.
