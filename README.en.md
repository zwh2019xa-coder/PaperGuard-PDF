# PaperGuard PDF

Windows desktop beta for translating English scientific papers to Simplified Chinese. Export Chinese and side-by-side PDFs plus a page-level review report. [中文说明](README.md)

## Get started

1. On Windows 11 x64, install a compatible native [Codex CLI](https://developers.openai.com/codex/cli/) and sign in with your ChatGPT account. Model availability and usage limits vary. The UI and review reports are in Chinese.
2. Extract this repository, review the scripts and run **Start.cmd**. Approve an optional verified download of the official [PDFMathTranslate 2.10.2 Windows bundle with assets](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/releases/tag/v2.10.2) or point the picker to an extracted trusted `pdf2zh` directory. Keep several GB free.
3. Choose a text-based PDF you are authorized to submit. Review model and effort, then choose **开始翻译**. Follow **质检报告** and check the bilingual copy before quoting or using data.

**Privacy.** Layout processing is local. Translation and model review send extracted text and terminology to Codex and consume account usage. This is not an offline translator. The cache-only mode stops if translations are missing. Results under `%LOCALAPPDATA%\PaperGuard-PDF\output` and logs may contain sensitive information. Do not publish them.

The application aims to maintain reading order, preserve numeric cells, detect selected symbol and unit changes and skip bibliography entries. It can miss errors, especially in scans, equations, unusual fonts and long tables. No semantic accuracy rate has been established.

[Validation](docs/VALIDATION.md) · [Development](docs/DEVELOPMENT.md) · [Privacy](SECURITY.md) · [Acknowledgments](NOTICE.md) · [AGPL-3.0-only](LICENSE)
