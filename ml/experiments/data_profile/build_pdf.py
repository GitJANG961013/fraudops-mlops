"""03 리포트 md → 보기 좋은 PDF (headless Chrome, mermaid 그림 렌더링).
사용: python build_pdf.py <md 경로> <pdf 경로> [chrome 경로]
"""
import re, subprocess, sys, tempfile
from pathlib import Path
import markdown

MD, PDF = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
CHROME = sys.argv[3] if len(sys.argv) > 3 else r"C:\Program Files\Google\Chrome\Application\chrome.exe"
GH = "https://github.com/GitJANG961013/fraudops-mlops/blob/main/"
text = MD.read_text(encoding="utf-8")

# 1) 제목·요약 블록을 표지용으로 떼어 낸다
title = re.search(r"^# (.+)$", text, re.M).group(1)
meta = text.split("\n", 3)[2].strip()
body = text[text.index("> **질문**"):]
summary, body = body.split("\n---\n", 1)
summary = "\n".join(l[2:] if l.startswith("> ") else l.lstrip(">") for l in summary.splitlines())

# 2) mermaid 블록 → <pre class="mermaid">, 링크 → GitHub, 그림 → 절대 경로
blocks = []
def keep(m):
    blocks.append(m.group(1)); return f"\n\nMERMAIDBLOCK{len(blocks) - 1}\n\n"
body = re.sub(r"```mermaid\n(.*?)```", keep, body, flags=re.S)
img_dir = MD.parent
body = re.sub(r"!\[([^\]]*)\]\((03-data-profile/[^)]+)\)", lambda m: f'<figure><img src="{(img_dir / m.group(2)).as_uri()}"/></figure>', body)
def link(m):
    label, href = m.group(1), m.group(2)
    if href.startswith("http"):
        return m.group(0)
    p = (img_dir / href).resolve()
    try:
        rel = p.relative_to(MD.parents[2]).as_posix()
    except ValueError:
        return label
    return f"[{label}]({GH}{rel})"
body = re.sub(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)", link, body)
meta = re.sub(r"\[`?([^\]`]+)`?\]\([^)]+\)", r"\1", meta)

# python-markdown 은 목록 앞 빈 줄이 필요하다 (Notion·GitHub 는 없어도 됨)
def fix_lists(s):
    out, prev = [], ""
    isitem = lambda l: re.match(r"\s*(- |\d+\. )", l)
    for l in s.splitlines():
        if isitem(l) and not l.startswith(" ") and prev.strip() and not isitem(prev) and not prev.startswith("  "):
            out.append("")
        out.append(l); prev = l
    return "\n".join(out)
body, summary = fix_lists(body), fix_lists(summary)
body = re.sub(r"^([ \t]+)- ", lambda m: " " * max(4, len(m.group(1))) + "- ", body, flags=re.M)
md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
html_body = md.convert(body)
html_sum = markdown.markdown(summary, extensions=["tables", "sane_lists"])
for i, b in enumerate(blocks):
    html_body = html_body.replace(f"<p>MERMAIDBLOCK{i}</p>", f'<div class="mm"><pre class="mermaid">{b}</pre></div>')
# 전체 흐름: 작은 mermaid 대신 단계 띠로 (표지 아래에 바로 보이게)
STEPS = [("1", "데이터 형식", "2개 표 · 422칸 · 12그룹"), ("2", "결측치", "셀 44% · 결측이 신호"), ("3", "그 밖의 특성", "불균형·범주·분포·중복·시간"),
         ("4", "모델 조건 → 선정", "부스팅 트리"), ("5", "확인 실험 13개", "특성 처리만 바꿔 재학습"), ("6", "기존 결과 대조", "02 결과서 순위"),
         ("7", "분할·학습 전략", "시간순 · 재학습")]
strip = '<div class="steps">' + "".join(f'<div class="st"><div class="n">{n}</div><div class="t">{a}</div><div class="s">{b}</div></div>' for n, a, b in STEPS) + "</div>"
html_body = re.sub(r'(<h2>전체 흐름</h2>\s*)<div class="mm">.*?</div>', lambda m: m.group(1) + strip, html_body, count=1, flags=re.S)
# 큰 장(1~8)은 새 페이지에서 시작
html_body = re.sub(r"<h2>(\d\. )", r'<h2 class="pb">\1', html_body)
# 쉬운 설명 → 초록 상자
html_body = re.sub(r"<blockquote>\s*<p><strong>쉬운 설명</strong>", '<blockquote class="easy"><p><strong>쉬운 설명</strong>', html_body)
# 참고 링크 URL 은 짧게 보이도록 a 태그로
html_body = re.sub(r"— (https?://[^\s<]+)", r'— <a href="\1">\1</a>', html_body)

KPI = [("44.2%", "셀 결측률", "422칸 중 405칸에 결측"), ("13,553", "card1 고유값", "원-핫 시 17,100칸"),
       ("0.914", "기간 구별 AUC", "학습 vs 테스트 분포 차이"), ("±0.007", "LightGBM AP 변동", "전처리 바꿔도 거의 그대로"),
       ("0.169→0.436", "LR AP 변동", "전처리에 크게 흔들림")]
kpi_html = "".join(f'<div class="kpi"><div class="v">{v}</div><div class="k">{k}</div><div class="d">{d}</div></div>' for v, k, d in KPI)

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm;
  @bottom-center { content: counter(page) " / " counter(pages); font: 9px 'Malgun Gothic'; color: #8a94a6; }
  @top-right { content: "FraudOps · 모델 선정 리포트 (03)"; font: 9px 'Malgun Gothic'; color: #8a94a6; } }
@page :first { @top-right { content: none; } }
* { box-sizing: border-box; }
body { font-family: 'Malgun Gothic', 'Noto Sans KR', sans-serif; color: #1f2633; font-size: 10.3px; line-height: 1.62; margin: 0; }
.cover { padding: 4mm 0 2mm; }
.badge { display: inline-block; background: #e8efff; color: #2a5bd7; font-weight: 700; font-size: 10px; padding: 3px 9px; border-radius: 10px; letter-spacing: .3px; }
.cover h1 { font-size: 25px; line-height: 1.3; margin: 10px 0 6px; color: #0f1d3a; }
.meta { color: #6b7385; font-size: 9.5px; border-bottom: 2px solid #0f1d3a; padding-bottom: 9px; margin-bottom: 12px; }
.kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 7px; margin: 10px 0 12px; }
.kpi { border: 1px solid #dfe5ef; border-top: 3px solid #2a6fdb; border-radius: 6px; padding: 8px 9px; background: #fbfcfe; }
.kpi:nth-child(4) { border-top-color: #1f9d6b; } .kpi:nth-child(5) { border-top-color: #e8833a; }
.kpi .v { font-size: 17px; font-weight: 800; color: #0f1d3a; white-space: nowrap; }
.kpi .k { font-weight: 700; font-size: 9.5px; margin-top: 1px; } .kpi .d { color: #6b7385; font-size: 8.5px; }
.summary { background: #f3f6fc; border-left: 4px solid #2a6fdb; border-radius: 4px; padding: 6px 13px; }
.summary p { margin: 6px 0; } .summary ol { margin: 4px 0; padding-left: 18px; }
h2 { font-size: 16.5px; color: #0f1d3a; margin: 22px 0 8px; padding: 6px 0 6px 10px; border-left: 5px solid #2a6fdb; background: linear-gradient(90deg, #eef3fd, #fff 70%); break-after: avoid; }
h2.pb { break-before: page; margin-top: 0; }
h3 { break-after: avoid; }
h3 { font-size: 12.5px; color: #1b3a78; margin: 14px 0 5px; border-bottom: 1px solid #dfe5ef; padding-bottom: 3px; }
p { margin: 5px 0; } ul, ol { margin: 4px 0; padding-left: 18px; } li { margin: 2px 0; }
strong { color: #0f1d3a; }
blockquote { margin: 8px 0; padding: 6px 12px; background: #f3f6fc; border-left: 4px solid #2a6fdb; border-radius: 4px; }
blockquote.easy { background: #eef9f3; border-left-color: #1f9d6b; }
blockquote.easy strong:first-child { color: #137a52; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9px; break-inside: auto; }
th { background: #0f1d3a; color: #fff; font-weight: 700; padding: 5px 6px; text-align: left; }
td { border-bottom: 1px solid #e3e8f0; padding: 2.6px 6px; vertical-align: top; }
tr:nth-child(even) td { background: #f8fafd; } tr { break-inside: avoid; }
figure { margin: 8px 0; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 76mm; border: 1px solid #edf0f5; border-radius: 4px; }
.mm { margin: 8px 0; padding: 8px; border: 1px solid #e3e8f0; border-radius: 6px; background: #fcfdff; text-align: center; break-inside: avoid; }
.mm svg { max-width: 100% !important; height: auto; max-height: 105mm; }
code { font-family: Consolas, monospace; background: #f1f3f7; padding: 0 3px; border-radius: 3px; font-size: 9px; }
pre:not(.mermaid) { background: #f1f3f7; padding: 8px; border-radius: 5px; font-size: 8.5px; white-space: pre-wrap; }
pre:not(.mermaid) code { background: none; padding: 0; }
a { color: #2a5bd7; text-decoration: none; word-break: break-all; }
hr { display: none; }
.steps { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; margin: 8px 0; }
.st { position: relative; background: #0f1d3a; color: #fff; padding: 7px 6px 7px 8px; border-radius: 5px; min-height: 58px; }
.st:nth-child(n+4) { background: #2a5bd7; } .st:nth-child(n+5) { background: #1f9d6b; } .st:nth-child(n+6) { background: #5b6b86; }
.st .n { font-size: 15px; font-weight: 800; opacity: .55; line-height: 1; } .st .t { font-weight: 700; font-size: 9.5px; margin-top: 3px; } .st .s { font-size: 8px; opacity: .85; }
"""
html = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{title}</title><style>{CSS}</style>
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script></head><body>
<section class="cover"><span class="badge">FraudOps · ML 평가 리포트 03</span><h1>{title}</h1><div class="meta">{meta}</div>
<div class="kpis">{kpi_html}</div><div class="summary">{html_sum}</div></section>
{html_body}
<script>mermaid.initialize({{startOnLoad: true, theme: 'base', securityLevel: 'loose',
  themeVariables: {{fontFamily: 'Malgun Gothic', fontSize: '13px', primaryColor: '#eef3fd', primaryBorderColor: '#2a6fdb', primaryTextColor: '#0f1d3a', lineColor: '#6b7385', clusterBkg: '#f8fafd', clusterBorder: '#c9d3e3'}},
  flowchart: {{htmlLabels: true, curve: 'basis', useMaxWidth: true}}}});</script></body></html>"""
with tempfile.TemporaryDirectory() as td:
    h = Path(td) / "report.html"
    h.write_text(html, encoding="utf-8")
    (PDF.parent / (PDF.stem + ".debug.html")).write_text(html, encoding="utf-8") if "--html" in sys.argv else None
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=20000",
                    "--run-all-compositor-stages-before-draw", f"--print-to-pdf={PDF}", h.as_uri()], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print("saved", PDF)
