"""Extract text tables with aligned horizontal rules, including booktabs tables.

Coordinates are in the unrotated page space used by PyMuPDF's text API.
Ambiguous regions are left to the regular document translator.
"""
from bisect import bisect_right
import re
from statistics import median


def _rules(page):
    groups = {}
    for path in page.get_cdrawings():
        for item in path["items"]:
            if item[0] == "l":
                (x0, y0), (x1, y1) = item[1:3]
            elif item[0] == "re":
                x0, y0, x1, y1 = item[1]
            else:
                continue
            if abs(x1 - x0) < 90 or abs(y1 - y0) > 1.6:
                continue
            edges = tuple(sorted((round(x0), round(x1))))
            groups.setdefault(edges, []).append((y0 + y1) / 2)
    for (left, right), ys in groups.items():
        rules = []
        for y in sorted(ys):
            if not rules or y - rules[-1] > 2:
                rules.append(y)
        if len(rules) >= 3:
            yield left, right, rules


def _lines(words, em):
    lines = []
    for word in sorted(words, key=lambda w: w[1] + w[3]):
        mid = (word[1] + word[3]) / 2
        if not lines or mid - lines[-1][0] > .48 * em:
            lines.append((mid, []))
        lines[-1][1].append(word)
    return [sorted(line) for _, line in lines]


def _join(lines):
    out = ""
    for line in lines:
        s = " ".join(w[4] for w in line).strip()
        if not s:
            continue
        if out.endswith(("-", "\u00ad")):
            # Keep identifier hyphens and title-case compounds such as X-Ray.
            if out.endswith("\u00ad") or (s[0].islower() and re.search(r"[a-z]{2}-$", out)):
                out = out[:-1]
        elif out:
            out += " "
        out += s
    return re.sub(r"\s*([→←⇒])\s*", r" \1 ", out).strip()


def _table(words, left, right, rules):
    if len(words) < 6:
        return
    em = median(w[3] - w[1] for w in words)
    if em < 3 or rules[1] - rules[0] > 4.5 * em:
        return
    # Intersect whitespace over all rows. Large spacing within justified
    # phrases, or between two words in just the header, is not a gutter.
    cuts = []
    end = min(w[0] for w in words)
    for w in sorted(words):
        if w[0] - end > .69 * em:
            cuts.append((w[0] + end) / 2)
        end = max(end, w[2])
    if not cuts:
        return
    bounds = [min(left, min(w[0] for w in words)), *cuts, max(right, end)]
    cols = len(bounds) - 1
    rows = []
    for index, (top, bottom) in enumerate(zip(rules, rules[1:])):
        band = [w for w in words if top <= (w[1] + w[3]) / 2 < bottom]
        if not band:
            return
        lines = _lines(band, em)
        grid = []
        for line in lines:
            cells = [[] for _ in range(cols)]
            for w in line:
                cells[bisect_right(cuts, w[0])].append(w)
            grid.append(cells)
        if index == 0 and (len(lines) > 3 or not all(map(any, zip(*grid)))):
            return
        starts = [(0, top)]
        # Explicit rules delimit grid rows. In an unruled body the first
        # column anchors each record. Continuations may fill *every* column.
        if index and len(rules) == 3:
            for i in range(1, len(lines)):
                if not grid[i][0] or sum(map(bool, grid[i])) < max(2, (cols+1)//2):
                    continue
                first = grid[i][0][0][4]
                prev = grid[i-1][0]
                above = max(w[3] for w in lines[i-1])
                below = min(w[1] for w in lines[i])
                if prev and (prev[-1][4].endswith("-") or
                             (first[:1].islower() and below - above < .36 * em)):
                    continue
                starts.append((i, (above + below) / 2))
        starts.append((len(grid), bottom))
        for (i, y0), (j, y1) in zip(starts, starts[1:]):
            rows.append((y0, y1, list(zip(*grid[i:j]))))
    if len(rows) < 3:
        return
    cells = []
    for c in range(cols):
        spans = []
        for r, (y0, y1, row) in enumerate(rows):
            data = [w for line in row[c] for w in line]
            if not data:
                continue
            spans.append((min(w[0] for w in data), max(w[2] for w in data)))
            cells.append(dict(row=r, col=c, text=_join(row[c]),
                              rect=[bounds[c], y0, bounds[c+1], y1],
                              size=median(w[3] - w[1] for w in data)))
        # Each column must show repeated left, centre or right alignment.
        if len(spans) < 3 or not any(
                max(v) - min(v) <= .7 * em for v in
                zip(*[(x, (x+y)/2, y) for x, y in spans[1:]])):
            return
    cells.sort(key=lambda cell: (cell["row"], cell["col"]))
    return dict(rect=[bounds[0], rules[0], bounds[-1], rules[-1]], cells=cells)


def detect(page):
    """Return non-overlapping tables, each with ordered, zero-based cells."""
    tables = []
    words = None
    for left, right, rules in _rules(page):
        if words is None:
            words = page.get_text("words")
        strip = [w for w in words if left <= (w[0]+w[2])/2 <= right]
        i = 0
        while i + 2 < len(rules):
            for j in range(min(i + 100, len(rules)-1), i+1, -1):
                region = [w for w in strip if rules[i] <= (w[1]+w[3])/2 < rules[j]]
                table = _table(region, left, right, rules[i:j+1])
                if not table:
                    continue
                if not any(left < x1 and right > x0 and rules[i] < y1 and rules[j] > y0
                           for x0, y0, x1, y1 in (t["rect"] for t in tables)):
                    tables.append(table)
                i = j
                break
            else:
                i += 1
    return sorted(tables, key=lambda t: (t["rect"][1], t["rect"][0]))
