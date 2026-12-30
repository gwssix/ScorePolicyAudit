# SPDX-License-Identifier: MIT
"""Render the aggregate report locally. No external assets or services."""
from html import escape

CSS = """
*{box-sizing:border-box}
:root{--paper:#fff;--line:#d4e0e9;--ink:#102e49;--soft:#49627a;--blue:#195f8c;--red:#aa332b;--pale:#eff5fa}
body{margin:0;color:var(--ink);background:#f1f5f8;font:16px/1.55 system-ui,-apple-system,"Malgun Gothic",sans-serif}
html:lang(ko) body{word-break:keep-all;overflow-wrap:anywhere}
html:lang(en) span[lang=ko],html:lang(ko) span[lang=en]{display:none}
main{max-width:996px;margin:auto;padding:25px 28px}
header,nav,.pair{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
header{padding-bottom:15px;border-bottom:2px solid var(--ink)}
header strong{font-size:19px;letter-spacing:-.5px}
small{font-weight:500;color:var(--soft);font-size:14px}
nav{gap:6px}
button,nav a{font:inherit;font-size:14px;line-height:1.4;cursor:pointer;display:inline-block;
 border:1px solid #b3c7d7;color:var(--blue);background:white;padding:8px 13px;border-radius:7px;text-decoration:none}
button:hover,nav a:hover{background:#e8eff7}
button:focus-visible,a:focus-visible{outline:3px solid #b55736;outline-offset:3px}
.kicker{font-weight:700;font-size:14px;color:var(--blue);margin:20px 0 4px}
h1,h2,p{margin:0}
h1{font-size:clamp(24px,3.2vw,33px);line-height:1.26;letter-spacing:-.045em}
h2{font-size:20px;line-height:1.4;letter-spacing:-.025em}
p{margin-top:7px}
section{background:var(--paper);padding:21px 24px;border:1px solid var(--line);border-radius:15px;margin:15px 0}
.g{display:grid;grid-template-columns:repeat(4,1fr);margin:16px 0 5px;border-radius:10px;background:var(--pale)}
.g div{padding:13px 16px;color:#37546a;font-size:14px}
.g b{font-size:31px;line-height:1.2;letter-spacing:-1px;display:block;color:var(--ink);margin-top:4px}
.g .alert b,.alert{color:var(--red)}
table{border-collapse:collapse;width:100%;margin:15px 0 12px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:10px 8px;vertical-align:middle;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{text-align:left}
thead th{font-size:14px;line-height:1.35;background:var(--pale);color:#37546a;font-weight:600}
th{font-weight:600}
tbody th{font-size:15px}
.desc{font-weight:400;display:block;color:#455f71;font-size:13px}
.sub{font-size:14px;color:#455e74}
.note{border-left:3px solid #3779a6;padding:7px 12px;margin-top:13px;background:#f2f7fb}
footer{font-size:14px;padding:4px 0 18px}
footer p{color:var(--soft)}
code{font-family:Consolas,monospace;font-size:.93em}
@media(max-width:680px){
 main{padding:14px}
 nav{gap:5px}
 .g{grid-template-columns:repeat(2,1fr)}
 section{padding:14px 12px}
 th,td,thead th,tbody th{font-size:12px;padding:9px 3px;word-break:normal;overflow-wrap:anywhere}
 .desc{font-size:11px} .sub,small{font-size:13px}
 button,nav a{padding:7px 10px;font-size:13px}
 .rules thead th{font-size:11px;hyphens:none;overflow-wrap:normal}
 .rules tbody th{width:34%}
 .rules tbody td{font-size:13px}
 html:lang(ko) .rules th{word-break:keep-all}
 .rules tbody .desc{word-break:normal}
 .rules tbody th:first-child{text-align:left}
 h2{font-size:17px}
}
@page{size:A4;margin:13mm}
@media print{
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 body{background:white;font-size:10pt;line-height:1.36}
 main{padding:0}
 header{padding-bottom:9px}
 h1{font-size:18pt}
 h2{font-size:13pt}
 header strong{font-size:14pt}
 button,nav{display:none}
 .kicker{margin:10px 0 4px}
 section{margin:10px 0;padding:12px 14px;break-inside:avoid}
 .g{margin:10px 0 3px}
 .g div{padding:6px 9px;font-size:9pt}
 .g b{font-size:17pt}
 p{margin-top:5px}
 .sub,small,thead th,tbody th,footer,.kicker{font-size:9.2pt}
 .desc{font-size:8.6pt}
 table{margin:8px 0}
 th,td{padding:5px}
 .note{padding:5px 9px;margin-top:7px}
}
"""

SCRIPT = """
const toggle = document.getElementById('language');
const root = document.documentElement;
function choose(lang) {
  root.lang = lang;
  toggle.textContent = lang === 'en' ? '한국어' : 'English';
  toggle.lang = lang === 'en' ? 'ko' : 'en';
}
toggle.addEventListener('click', () => choose(root.lang === 'en' ? 'ko' : 'en'));
document.getElementById('print').addEventListener('click', () => window.print());
choose(navigator.language.toLowerCase().startsWith('ko') ? 'ko' : 'en');
"""


def both(en, ko):
    return '<span lang="en">' + escape(en) + '</span><span lang="ko">' + escape(ko) + '</span>'


def headings(pairs):
    return ''.join('<th scope="col">' + both(*p) + '</th>' for p in pairs)


def render_policies(info):
    if info["mode"] != "demo":
        return ""
    notes = {
        "Random": ("All rows have the same chance", "모든 행이 같은 확률"),
        "Closest": ("Nearest to the cutoff first", "임계값에 가까운 순"),
        "Highest": ("Highest score first", "높은 점수순"),
        "Highest-below": ("Highest score below the cutoff first", "임계값 미만에서 높은 점수순"),
    }
    head = headings([("Rule", "보류 규칙"), ("Slots / rows at boundary", "남은 자리 / 경계 행 수"), ("Expected FN", "기대 잔여 위음성"),
                     ("Expected FP", "기대 잔여 위양성")])
    rows = []
    for item in info["policies"]:
        key = item["rule"]
        rows.append(f'<tr><th scope="row">{escape(key)}<span class="desc">{both(*notes[key])}</span></th>'
                    f'<td>{item["slots"]} / {item["boundary"]}</td>'
                    f'<td>{item["fn"]:g}</td><td>{item["fp"]:g}</td></tr>')
    con = info["rule_comparison"]["contrast"]
    pct = [f'{float(con["probability"][k]):.0%}' for k in ("lt", "eq", "gt")]
    return f"""
<section class="rules">
  <h2>{both("Withhold one of four decisions on the left model", "왼쪽 모형에서 네 건 중 한 건을 보류하면")}</h2>
  <p class="sub">{both("The model and cutoff stay fixed. Three decisions remain. Counts below are expectations before review.",
                       "모형과 임계값은 그대로다. 세 건의 판정을 유지한다. 아래 수치는 검토 전에 남는 오류의 기댓값이다.")}</p>
  <table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
  <p>{both("Closest splits one slot between two equally close scores. Each has a 50% chance of being withheld.",
           "Closest에서는 임계값과 거리가 같은 두 건이 한 자리를 나눠 갖는다. 각 건의 보류 확률은 50%다.")}</p>
  <p class="note">{both(
      f"With a shared random ordering, Closest leaves fewer false positives than Random in {pct[0]} of orders, the same in {pct[1]} and more in {pct[2]}.",
      f"같은 무작위 순서를 적용하면 Closest의 잔여 위양성이 Random보다 적을 확률은 {pct[0]}, 같을 확률은 {pct[1]}, 많을 확률은 {pct[2]}다.")}</p>
</section>"""


def render(info):
    report = info["model"]
    demo = info["mode"] == "demo"
    fn = report["movement"]["threshold_errors"]["fn"]
    changes = report["movement"]["decision_changes"]
    count = report["left"]["n"]
    cutoff = str(report["left"]["cutoff"])
    cards = [
        (("Matched rows", "대응된 행"), count, ""),
        (("Decisions changed", "바뀐 판정"), changes, ""),
        (("New false negatives", "신규 위음성"), fn["introduced"], "alert" if fn["introduced"] else ""),
        (("Resolved false negatives", "해소된 위음성"), fn["resolved"], ""),
    ]
    grid = "".join(f'<div class="{cls}">{both(*lbl)}<b>{val:,}</b></div>' for lbl, val, cls in cards)
    head = headings([("Error", "오류 유형"), ("Left", "왼쪽"), ("New", "신규"),
                     ("Resolved", "해소"), ("Net", "순변화"), ("Right", "오른쪽")])
    rows = []
    for key, en, ko in (("fn", "False negatives (FN)", "위음성"), ("fp", "False positives (FP)", "위양성")):
        movement = report["movement"]["threshold_errors"][key]
        prior = report["left"]["metrics"][key]["value"]
        after = report["right"]["metrics"][key]["value"]
        cls = ' class="alert"' if movement["introduced"] else ''
        rows.append(f'<tr><th scope="row">{both(en, ko)}</th><td>{prior:,}</td>'
                    f'<td{cls}>{movement["introduced"]:,}</td><td>{movement["resolved"]:,}</td>'
                    f'<td>{movement["net"]:+,}</td><td>{after:,}</td></tr>')
    if demo:
        context = both("Synthetic example", "합성 예제")
        title = both("Two decisions changed. The error count stayed the same.",
                     "판정은 두 건 바뀌었고 오류 총수는 같았다")
        note = both("The right model caught A and missed C. The false negative count stayed at one. The two rows in changes.csv show why.",
                    "오른쪽 모형은 A를 찾아냈고 C를 새로 놓쳤다. 위음성은 한 건으로 유지됐다. changes.csv에서 두 행의 변화를 확인할 수 있다.")
        link = both("Synthetic inputs. All six saved runs replayed successfully.",
                    "합성 입력으로 저장한 여섯 실행을 모두 재생했다.")
    else:
        context = both("Paired inputs", "사용자 입력 비교")
        title = both(f"{changes:,} of {count:,} matched decisions changed",
                     f"대응된 {count:,}건 중 {changes:,}건의 판정이 바뀌었다")
        note = both("For each error type, right equals left plus new minus resolved. Net change can hide offsetting errors.",
                    "오류 유형마다 왼쪽 건수에 신규 건수를 더하고 해소 건수를 빼면 오른쪽 건수가 된다. 순변화만으로는 상쇄된 오류가 보이지 않는다.")
        link = both("Both saved runs replayed. Keep this directory private. Its records include the submitted inputs and individual results.",
                    "저장한 두 실행을 모두 재생했다. 이 폴더에는 입력 사본과 개별 결과가 있으므로 외부에 공유하지 않는다.")
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>ScorePolicyAudit 1.0.0 | Paired audit</title><style>{CSS}</style>
</head><body><main>
<header><strong>ScorePolicyAudit <small>v1.0.0</small></strong>
  <nav><button id="language" type="button">한국어</button>
    <button id="print" type="button">{both("Print", "인쇄")}</button>
    <a href="changes.csv" download>{both("Changes", "변경 행")} · CSV</a>
    <a href="audit.json" download>{both("Audit", "상세 결과")} · JSON</a>
  </nav>
</header>
<div class="kicker">{context} &nbsp; / &nbsp; {both("Left to right", "왼쪽에서 오른쪽으로")}</div>
<h1>{title}</h1>
<section>
  <div class="pair"><h2>{both("Decisions before withholding", "보류 전 판정과 오류")}</h2>
  <small>{both("Positive at or above", "양성 판정 기준 ≥")} {escape(cutoff)}</small></div>
  <div class="g">{grid}</div>
  <table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>
  <p>{note}</p>
  <p class="sub">{both("Rule probabilities apply only when the rule alone changes. They do not apply to this model comparison.",
                      "규칙별 확률은 보류 규칙만 달라질 때 계산한다. 이 모형 비교에는 적용되지 않는다.")}</p>
</section>
{render_policies(info)}
<footer><strong>{both("Input replay passed", "원본 재생 통과")}</strong> &nbsp; {link}
<p>{both("Replay checks the saved inputs and calculations. It cannot confirm whether the original labels or metadata are correct.",
         "재생은 저장한 입력과 계산의 일치 여부를 확인한다. 입력한 정답이나 메타데이터의 사실성은 별도로 점검해야 한다.")}</p></footer>
</main><script>{SCRIPT}</script></body></html>
"""
