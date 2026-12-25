"""Offline source allowlist. Run from an unmodified source tree before packaging."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FILES = set("""
.gitignore .gitattributes .github/workflows/offline.yml .github/ISSUE_TEMPLATE/bug.md
README.md README.en.md LICENSE NOTICE.md SECURITY.md CONTRIBUTING.md CHANGELOG.md
Start.cmd Start.ps1 app/Window.ps1 app/FetchRuntime.ps1
docs/DEVELOPMENT.md docs/VALIDATION.md docs/preview.png
tests/check_release.py tests/integration.py tests/test_core.py
""".split())
FILES.update('app/' + name + '.py' for name in """
column_guard embedded font_guard journal layout_pass links parallel quality reading
reflow reuse scientific segments structure table_cells tables_v2 translate
""".split())

SENSITIVE = re.compile(
    r'(?i)(?:[a-z]:[\\/](?:users|software|documents|desktop)[\\/]|'
    r'/(?:home|users)/[a-z0-9_-]+/|'
    r'\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{18,}|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|bearer\s+[a-z0-9_.-]{20,}|'
    r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b)'
)


def check():
    actual = set()
    for path in ROOT.rglob('*'):
        name = path.relative_to(ROOT).as_posix()
        if name.split('/')[0] == '.git':
            continue
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ValueError('Links are not allowed')
        if not path.is_dir():
            actual.add(name)
    if FILES != actual:
        raise ValueError(f'Unexpected files: {actual - FILES}; missing files: {FILES - actual}')
    for name in sorted(FILES):
        path = ROOT / name
        data = path.read_bytes()
        if not data or len(data) > 350000:
            raise ValueError(f'Unexpected size: {name}')
        if name.endswith('.png'):
            if not data.startswith(b'\x89PNG\r\n\x1a\n') or any(
                marker in data for marker in (b'tEXt', b'iTXt', b'zTXt', b'eXIf')
            ):
                raise ValueError('Review screenshot metadata')
            continue
        text = data.decode('utf-8-sig')
        if SENSITIVE.search(text):
            raise ValueError(f'Inspect private data in {name}')
        if name.endswith('.py'):
            compile(text, name, 'exec')
        if name.endswith('.md'):
            for ref in re.findall(r'\]\(([^)]+)\)', text):
                if ref.startswith(('https://', '#')):
                    continue
                target = (path.parent / ref.split('#')[0]).resolve()
                if not target.is_relative_to(ROOT) or not target.is_file():
                    raise ValueError(f'Broken link in {name}: {ref}')
    print(f'PASS: {len(FILES)} public files, local links, code and privacy checks')


if __name__ == '__main__':
    check()
