# IPA 截图题库考试服务部署说明

本文说明如何部署 `dynamic-exam-server`。该服务是一个 Node.js 单体服务，使用模板渲染页面，通过 SQLite 读取试卷、题目截图和答案数据。

## 目录结构

```text
/opt/ipa-exam-server
├── dynamic-exam-server/              # Node.js 服务源码
├── experiments/question_screenshots/ # SQLite 数据库和题目截图
├── experiments/pdf_archive/          # 页面 PDF 链接使用的归档文件
├── tools/                            # 截图数据生成脚本
├── .dockerignore
└── .gitignore
```

服务默认依赖以下相对路径：

- `experiments/question_screenshots/question_screenshots.sqlite`
- `experiments/question_screenshots/<exam-month>/qXX.png`
- `experiments/pdf_archive/<fiscal-year>/<exam-month>/*.pdf`，用于页面中的 PDF 链接

注意：根目录下的 `IPA_修了試験_過去問題・解答/` 是原始 PDF 来源资料，已被 `.gitignore` 排除。Docker 构建不再依赖该目录，只依赖已整理到 `experiments/pdf_archive/` 的 PDF。

## 环境要求

本地运行：

- Node.js 20 或更高版本
- npm

Docker 部署：

- Docker 24 或更高版本
- 构建上下文必须使用仓库根目录 `/opt/ipa-exam-server`

## 本地运行

在仓库根目录执行：

```bash
cd /opt/ipa-exam-server/dynamic-exam-server
npm ci
npm start
```

默认访问地址：

```text
http://127.0.0.1:8781/
```

健康检查：

```bash
curl -fsS http://127.0.0.1:8781/health
```

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `HOST` | `127.0.0.1`，Docker 内为 `0.0.0.0` | 服务监听地址 |
| `PORT` | `8781` | 服务监听端口 |
| `IPA_SCREENSHOT_DB` | `../experiments/question_screenshots/question_screenshots.sqlite` | 自定义 SQLite 数据库路径 |

本地指定端口示例：

```bash
export PORT=8782
npm start
```

## Docker 构建

必须在仓库根目录执行，而不是在 `dynamic-exam-server/` 内执行：

```bash
cd /opt/ipa-exam-server
docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server:local .
```

当前镜像会打包：

- 服务源码、模板和样式
- `experiments/question_screenshots/` 中的 SQLite 和题目截图
- `experiments/pdf_archive/` 中的 PDF 归档

## Docker 运行

```bash
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

如果已有同名容器：

```bash
docker rm -f ipa-exam-server-local
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

访问：

```text
http://127.0.0.1:8781/
```

检查容器状态：

```bash
docker ps --filter "name=ipa-exam-server-local"
docker logs ipa-exam-server-local
```

健康检查：

```bash
curl -fsS http://127.0.0.1:8781/health
```

## 更新部署

当源码、样式、模板、SQLite 或截图变化后，重新构建镜像并重启容器：

```bash
cd /opt/ipa-exam-server
docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server:local .
docker rm -f ipa-exam-server-local
docker run -d --name ipa-exam-server-local -p 8781:8781 ipa-exam-server:local
```

验证页面和截图资源：

```bash
curl -fsS http://127.0.0.1:8781/ -o /dev/null
curl -fsS http://127.0.0.1:8781/screenshots/2026-06/q06.png -o /dev/null
```

## 测试

部署前建议运行测试：

```bash
cd /opt/ipa-exam-server/dynamic-exam-server
npm test
```

测试覆盖内容包括：

- SQLite 数据读取
- 页面模板渲染
- 静态资源服务
- Dockerfile 和 `.dockerignore` 基本结构
- UI 样式关键选择器

## Git 管理建议

建议提交：

- `dynamic-exam-server/` 源码、模板、样式、测试、`package.json`、`package-lock.json`、`Dockerfile`
- `experiments/question_screenshots/` 中的 SQLite 和截图
- `experiments/pdf_archive/` 中页面实际使用的 PDF
- `tools/` 中的截图生成脚本
- `.gitattributes`、`.gitignore` 和 `.dockerignore`
- `docs/` 中的部署文档

建议排除：

- `node_modules/`
- `.server.*`
- `server.*.log`
- `tmp/`
- `experiment_tmp/`
- `IPA_修了試験_過去問題・解答/`

## 使用 Git LFS 提交二进制文件

仓库已通过 `.gitattributes` 配置以下二进制文件使用 Git LFS：

```text
experiments/pdf_archive/**/*.pdf
experiments/question_screenshots/**/*.png
experiments/question_screenshots/*.sqlite
```

首次使用前，在本机安装并启用 Git LFS：

```bash
git lfs install
```

确认跟踪规则：

```bash
git lfs track
cat .gitattributes
```

添加并提交二进制数据：

```bash
git add .gitattributes
git add experiments/pdf_archive
git add experiments/question_screenshots
git commit -m "chore: add screenshot exam binary assets"
git lfs ls-files
git push
```

新环境拉取时：

```bash
git lfs install
git clone <repository-url> /opt/ipa-exam-server
cd /opt/ipa-exam-server
git lfs pull
```

注意：GitHub、GitLab 等平台通常对 LFS 存储和流量有配额限制，提交前应确认远程仓库的 LFS 配额足够。

## 常见问题

### Docker build 提示找不到 `experiments/pdf_archive`

请确认已拉取 Git LFS 文件：

```bash
git lfs pull
```

并确认目录存在：

```bash
test -d experiments/pdf_archive
```

### 容器启动后宿主机无法访问

确认端口映射存在：

```bash
docker ps --filter "name=ipa-exam-server-local"
```

输出中应包含：

```text
0.0.0.0:8781->8781/tcp
```

### 页面能打开但截图 404

确认构建时 `experiments/question_screenshots/` 已在仓库根目录，并且包含对应的 `qXX.png` 文件。
