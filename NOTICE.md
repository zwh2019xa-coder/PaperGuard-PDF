# 许可与来源 / Notices

PaperGuard PDF 是独立的 Windows 前端与科研排版、质检实现。项目源码以 GNU Affero General Public License version 3 only（SPDX: AGPL-3.0-only）提供，详见 [LICENSE](LICENSE)。使用、修改或再发布时请保留适用的著作权和许可声明，并遵守许可中有关源代码提供及网络交互的要求。项目按现状提供。

本仓库通过 Python 接口调用以下项目，没有分发其运行时、模型、字体或安装包。用户可选择自行安装，或通过首次启动入口下载上游原始完整包。各依赖的源码、版权、许可和附带资源条款以相应版本为准。

| 上游项目 | 本地验证版本 | 用途 |
| --- | --- | --- |
| [PDFMathTranslate-next](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/tree/v2.10.2) · AGPL v3 | 2.10.2 | 翻译适配接口和 Windows 运行时 |
| [BabelDOC](https://github.com/funstory-ai/BabelDOC) · AGPL v3 | 0.7.1 | 版面检测、PDF 翻译流程、字体资源 |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | 1.28.2 | 文本提取、页面和图形操作 |
| [Codex CLI](https://github.com/openai/codex) | 兼容的独立客户端 | 账户登录、模型目录和翻译请求 |

AGPL 全文取自 PDFMathTranslate-next 2.10.2 所附 LICENSE，保持原文。Codex 客户端与云端服务需另行获得，服务条款、账户权限、额度及商标归其各自权利人。此发布包不包含论文、登录材料、第三方资源包或可执行二进制文件。界面示例来源于本项目的离线预览。

“PaperGuard PDF” 在本仓库专指科研 PDF 英中翻译工具，与其他名为 PaperGuard 的论文审查、扫描或检测项目没有关联。
