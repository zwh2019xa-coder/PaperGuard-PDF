# 开发与验证

## 环境

Windows 11 x64，Windows PowerShell 5.1，官方 PDFMathTranslate 2.10.2 + BabelDOC 0.7.1 Windows 完整资源包。包内验证环境为 Python 3.13.3、PyMuPDF 1.28.2。无需向其他 Python 环境安装任何依赖。

- [发布页](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/releases/tag/v2.10.2) · [资源与校验值](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next/releases/expanded_assets/v2.10.2)
- `pdf2zh-v2.10.2-BabelDOC-v0.7.1-with-assets-win64.zip`
- SHA-256 `7ac1811b0f82078a86bcce88e185efff75fc55a3752c7f9c015186e5214b3c0b`

手动使用时请校验压缩包并完整解压，保留其中的内层 offline_assets 压缩包。选择包含 runtime、site-packages 和该资源包的目录。自动下载仅在用户确认后运行，文件与解压目录保存在数据目录的 dependencies 下。

翻译功能需要已登录的 Codex CLI。本地核对过的客户端命令行帮助版本为 0.180.0-alpha.5.1。使用 app-server 的模型目录和额度查询，以及 exec 的结构化输出和工具限制。客户端接口可能变更，不能保证其他版本兼容。没有 API 密钥回退。CLI 版本与上游运行时分开管理。

## 安装与重启检查

双击 Start.cmd 可以在提示框中确认下载，或手动选择已有目录。也可运行 `.\Start.ps1 -Install` 明确同意从官方 GitHub 下载、校验、解压并初始化，再运行 `.\Start.ps1 -Check` 检查已记录的安装路径。已有有效路径时不会重复下载安装。下载过程中出现网络中断时，未完成文件不会被加载。窗口正常启动还需要已登录的 Codex CLI。

## 本机检查

在源码根目录的 Windows PowerShell 中运行。已通过窗口绑定运行时的用户无须设置第一行。示例在终端输入运行时路径。最后一行需要先设置该路径。

```powershell
$env:PAPERGUARD_RUNTIME = (Read-Host '请输入完整的 pdf2zh 文件夹路径').Trim('"')
.\Start.ps1 -Check
.\Start.ps1 -Test
.\Start.ps1 -Smoke
.\Start.ps1 -Preview
& "$env:PAPERGUARD_RUNTIME\runtime\python.exe" -B -X utf8 tests\check_release.py
```

- `-Check` 解压或验证字体、布局模型并检查导入，不测试登录。
- `-Test` 运行基础检查和 Windows DPAPI 缓存测试。
- `-Smoke` 创建一页合成 PDF，使用固定测试译文导出两次，检查第二次仅使用缓存。
- `-Preview` 用模拟模型目录执行界面交互断言并保存 preview.png。
- 测试、合成样例及预览保存在数据目录下的 validation 中。默认数据目录为 `%LOCALAPPDATA%\PaperGuard-PDF`。可在新 PowerShell 窗口中设置 `PAPERGUARD_HOME` 为独立的绝对路径，必须在仓库和上游运行时之外。若更换位置，请重新选择运行时。
- CI 仅执行不需要完整资源包的核心测试、脚本语法及文件检查。完整测试在本地 Windows 执行，禁止给 CI 注入个人账号。

## 源码导览

| 文件 | 职责 |
| --- | --- |
| Start.cmd、Start.ps1、app/FetchRuntime.ps1 | 启动、运行时选择、可选下载和本地检查 |
| app/Window.ps1、app/translate.py | 图形界面、翻译调度、CLI 和文件导出 |
| app/journal.py、reading.py、structure.py、layout_pass.py | 版面、阅读顺序和参考文献 |
| app/tables_v2.py、table_cells.py、scientific.py | 单元格识别、数值与符号保护 |
| app/reuse.py、parallel.py、segments.py | 缓存、并发、分段 |
| app/column_guard.py、reflow.py、font_guard.py、embedded.py、links.py、quality.py | 重排修复、字体、链接及质检 |

## 发布前

人工审查变更和截图。运行 `tests/check_release.py`，其显式清单会拒绝未知文件、可疑凭据和绝对个人路径。新增文件需同步维护清单。只发布审核过的源码。脚本检查无法替代人工隐私审查。若要变更上游版本，重新核对许可、文件名、哈希、API、运行库和测试。发布前在干净环境上验证下载、登录、真实授权样本和缓存复排。
