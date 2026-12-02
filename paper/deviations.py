"""Render the deviation table (docs/STUDY_3DAY.md, section 3) as LaTeX for the appendix."""

import re
import sys
from pathlib import Path


def esc(text: str) -> str:
    text = text.replace("\\", r"\textbackslash{}")
    for a, b in (("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#"), ("$", r"\$"),
                 ("^", r"\^{}"), ("~", r"\~{}"), ("≈", r"$\approx$"), ("→", r"$\to$"),
                 ("∣", r"$\mid$"), ("≥", r"$\ge$"), ("≤", r"$\le$"), ("×", r"$\times$")):
        text = text.replace(a, b)
    text = re.sub(r"`([^`]*)`", r"\\texttt{\1}", text)
    text = re.sub(r"\*\*([^*]*)\*\*", r"\\textbf{\1}", text)
    return text


def main(src: str, out: str) -> None:
    md = Path(src).read_text(encoding="utf-8")
    section = md.split("## 3. Deviations", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| D")]
    body = []
    for line in rows:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        body.append(" & ".join(esc(c) for c in cells) + r" \\")
    tex = (r"{\scriptsize\setlength{\tabcolsep}{3pt}" "\n"
           r"\begin{longtable}{p{0.04\linewidth}p{0.15\linewidth}p{0.17\linewidth}"
           r"p{0.22\linewidth}p{0.3\linewidth}}" "\n"
           r"\toprule # & Preregistered & As run & Why & Effect / how reported \\ \midrule" "\n"
           r"\endhead" "\n" + "\n".join(body) + "\n" r"\bottomrule" "\n" r"\end{longtable}}" "\n")
    Path(out).write_text(tex, encoding="utf-8", newline="\n")
    print(f"{len(body)} deviations -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
