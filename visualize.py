"""
可视化报告模块
- 终端中文友好输出（自动检测编码，安全打印）
- 生成 HTML 可视化报告（可直接在浏览器打开给老师看）
- 论文统计摘要（分类分布、时间线、作者统计）

用法:
    python visualize.py                      # 终端输出 + 生成 HTML 报告
    python visualize.py --html-only          # 仅生成 HTML 报告
    python visualize.py --terminal-only      # 仅终端输出
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

# ============================================================
# Windows 终端 UTF-8 修补
# ============================================================

def _fix_windows_encoding():
    """修复 Windows 终端 GBK 编码导致的中文乱码问题"""
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
        # 也设置环境变量（对子进程生效）
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")

_fix_windows_encoding()


def safe_print(*args, **kwargs):
    """UTF-8 安全打印"""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        for arg in args:
            if isinstance(arg, str):
                # 用 ASCII 字符 + 编码回退
                print(arg.encode("ascii", errors="replace").decode("ascii"), end=" ")
            else:
                print(arg, end=" ")
        print(**kwargs)


# ============================================================
# 配置加载
# ============================================================

def load_config(config_path: str = "config.yaml") -> dict:
    """加载 YAML 配置"""
    import yaml
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ============================================================
# 数据加载
# ============================================================

def load_papers(filepath: str) -> list[dict]:
    """加载论文 JSON 数据"""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


# ============================================================
# 终端统计输出
# ============================================================

def print_terminal_report(papers: list[dict], config: dict):
    """在终端打印论文统计报告"""
    width = 70

    print("\n" + "=" * width)
    print(f"   AI 辅助自动化文献综述系统 — 抓取结果报告")
    print("=" * width)
    print(f"   选题: {config.get('topic', 'N/A')}")
    print(f"   论文总数: {len(papers)} 篇")
    print(f"   生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * width)

    if not papers:
        print("\n  [警告] 未找到任何论文数据，请先运行 fetch_arxiv.py")
        return

    # --- 分类分布 ---
    print(f"\n{'─' * width}")
    print("   一、分类分布 (Categories)")
    print(f"{'─' * width}")
    cat_counts = Counter()
    for p in papers:
        for c in (p.get("categories") or []):
            cat_counts[c] += 1
    for cat, cnt in cat_counts.most_common(10):
        bar_len = int(cnt / max(cat_counts.values()) * 30)
        bar = "#" * bar_len + "-" * (30 - bar_len)
        print(f"   {cat:<12} {bar} {cnt}")

    # --- 时间线 ---
    print(f"\n{'─' * width}")
    print("   二、发表时间分布")
    print(f"{'─' * width}")
    month_counts = Counter()
    for p in papers:
        pub = p.get("published", "")
        if pub:
            month = pub[:7]
            month_counts[month] += 1
    for month in sorted(month_counts.keys()):
        bar_len = month_counts[month]
        bar = "#" * bar_len
        print(f"   {month}  {bar} {month_counts[month]}")

    # --- 主要研究方向 ---
    print(f"\n{'─' * width}")
    print("   三、研究方向概览（按标题关键词）")
    print(f"{'─' * width}")
    keywords = [
        "graph", "multi-hop", "agent", "efficient", "multimodal",
        "benchmark", "evaluation", "attack", "security", "chunking",
        "survey", "domain", "reasoning", "retrieval", "knowledge",
    ]
    kw_counts = Counter()
    for p in papers:
        title_lower = (p.get("title") or "").lower()
        for kw in keywords:
            if kw in title_lower:
                kw_counts[kw] += 1
    for kw, cnt in kw_counts.most_common(10):
        bar_len = cnt
        bar = "#" * bar_len
        print(f"   {kw:<15} {bar} {cnt}")

    # --- Top 论文 ---
    print(f"\n{'─' * width}")
    print("   四、论文列表")
    print(f"{'─' * width}")
    for i, p in enumerate(papers, 1):
        title = (p.get("title") or "")[:65]
        date = (p.get("published") or "")[:10]
        cats = ", ".join((p.get("categories") or [])[:2])
        author_list = p.get("authors") or []
        authors = author_list[0].split()[-1] if author_list else "Unknown"
        print(f"   [{i:2d}] {title}")
        print(f"        {date} | {cats} | {authors} et al.")

    print(f"\n{'=' * width}")
    print(f"   报告完毕。HTML 可视化文件请用浏览器打开 output/report.html")
    print(f"{'=' * width}\n")


# ============================================================
# HTML 可视化报告
# ============================================================

def generate_html_report(papers: list[dict], config: dict, output_path: str):
    """生成自包含 HTML 可视化报告（无需外部依赖）"""
    topic = config.get("topic", "Research Topic")
    total = len(papers)

    # --- 统计数据 ---
    cat_counts = Counter()
    for p in papers:
        for c in (p.get("categories") or []):
            cat_counts[c] += 1

    month_counts = Counter()
    for p in papers:
        month_counts[p["published"][:7]] += 1

    author_counts = Counter()
    for p in papers:
        for a in (p.get("authors") or []):
            author_counts[a] += 1

    # --- 生成分类分布 SVG 条形图 ---
    cats_sorted = cat_counts.most_common(10)
    max_cat = max(c[1] for c in cats_sorted) if cats_sorted else 1
    cat_bars_html = ""
    colors = ["#4C72B0", "#55A868", "#C44E52", "#8172B2", "#CCB974",
              "#64B5CD", "#8C8C8C", "#E8A735", "#6BAED6", "#A1D99B"]
    for idx, (cat, cnt) in enumerate(cats_sorted):
        pct = cnt / total * 100
        width = cnt / max_cat * 100
        color = colors[idx % len(colors)]
        cat_bars_html += f"""
        <div class="bar-row">
          <span class="bar-label">{cat}</span>
          <div class="bar-track">
            <div class="bar-fill" style="width:{width}%;background:{color};"></div>
          </div>
          <span class="bar-value">{cnt} ({pct:.0f}%)</span>
        </div>"""

    # --- 生成时间线 ---
    months_sorted = sorted(month_counts.keys())
    max_month = max(month_counts.values()) if month_counts else 1
    timeline_html = ""
    for month in months_sorted:
        cnt = month_counts[month]
        height = max(20, cnt / max_month * 120)
        timeline_html += f"""
          <div class="timeline-bar-wrapper">
            <div class="timeline-bar" style="height:{height}px;" title="{month}: {cnt}篇"></div>
            <span class="timeline-label">{month}</span>
            <span class="timeline-value">{cnt}篇</span>
          </div>"""

    # --- 论文表格行 ---
    table_rows_html = ""
    for i, p in enumerate(papers, 1):
        title = p.get("title") or ""
        arxiv_id = p.get("arxiv_id", "")
        date = (p.get("published") or "")[:10]
        cats = ", ".join((p.get("categories") or [])[:3])
        author_list = p.get("authors") or []
        authors = ", ".join(author_list[:3])
        if len(author_list) > 3:
            authors += f" 等 {len(author_list)} 人"
        abstract = (p.get("abstract") or "")[:200] + "..."

        # 根据分类给行上色
        primary = p.get("primary_category", p["categories"][0] if p["categories"] else "")
        row_class = ""
        if "CL" in primary:
            row_class = ""
        elif "IR" in primary:
            row_class = "row-ir"
        elif "AI" in primary:
            row_class = "row-ai"
        else:
            row_class = "row-other"

        table_rows_html += f"""
        <tr class="{row_class}">
          <td class="col-num">{i}</td>
          <td class="col-title">
            <a href="https://arxiv.org/abs/{arxiv_id}" target="_blank" title="在 arXiv 中打开">{title}</a>
          </td>
          <td class="col-date">{date}</td>
          <td class="col-cats">{cats}</td>
          <td class="col-authors">{authors}</td>
        </tr>"""

    # --- 作者排行 ---
    top_authors = author_counts.most_common(15)
    author_html = ""
    for rank, (author, cnt) in enumerate(top_authors, 1):
        author_html += f"""<li><span class="rank">#{rank}</span> {author} <span class="count">({cnt}篇)</span></li>"""

    # --- 组装完整 HTML ---
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>文献综述报告 — {topic}</title>
<style>
  /* ===== 基础样式 ===== */
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    background: #f5f7fa; color: #2c3e50; line-height: 1.6;
  }}

  /* ===== 头部 ===== */
  .header {{
    background: linear-gradient(135deg, #1a365d 0%, #2c5282 50%, #3182ce 100%);
    color: white; padding: 48px 40px 36px; text-align: center;
  }}
  .header h1 {{ font-size: 28px; font-weight: 600; margin-bottom: 8px; }}
  .header .subtitle {{ font-size: 16px; opacity: 0.85; }}
  .header .meta {{ margin-top: 16px; font-size: 13px; opacity: 0.7; }}

  /* ===== 统计卡片 ===== */
  .stats-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px; padding: 32px 40px; max-width: 1200px; margin: 0 auto;
  }}
  .stat-card {{
    background: white; border-radius: 10px; padding: 24px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.06); text-align: center;
  }}
  .stat-card .number {{
    font-size: 36px; font-weight: 700; color: #2c5282; margin-bottom: 4px;
  }}
  .stat-card .label {{ font-size: 13px; color: #718096; }}

  /* ===== 图表区域 ===== */
  .section {{
    max-width: 1200px; margin: 0 auto 24px; padding: 0 40px;
  }}
  .section-title {{
    font-size: 20px; font-weight: 600; color: #1a365d;
    margin-bottom: 16px; padding-bottom: 8px; border-bottom: 2px solid #e2e8f0;
  }}

  /* ===== 分类条形图 ===== */
  .chart-card {{
    background: white; border-radius: 10px; padding: 28px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.06); margin-bottom: 16px;
  }}
  .bar-row {{
    display: flex; align-items: center; margin-bottom: 10px; gap: 12px;
  }}
  .bar-label {{ width: 90px; font-size: 13px; font-weight: 500; text-align: right; flex-shrink: 0; }}
  .bar-track {{ flex: 1; height: 22px; background: #edf2f7; border-radius: 4px; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 4px; transition: width 0.6s ease; min-width: 2px; }}
  .bar-value {{ width: 70px; font-size: 12px; color: #718096; flex-shrink: 0; }}

  /* ===== 时间线 ===== */
  .timeline-container {{
    display: flex; align-items: flex-end; gap: 12px; height: 180px;
    padding: 12px 0; overflow-x: auto;
  }}
  .timeline-bar-wrapper {{
    display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 70px;
  }}
  .timeline-bar {{
    width: 36px; background: linear-gradient(to top, #3182ce, #63b3ed);
    border-radius: 4px 4px 0 0; min-height: 4px; transition: height 0.4s ease;
  }}
  .timeline-label {{ font-size: 10px; color: #718096; }}
  .timeline-value {{ font-size: 11px; font-weight: 600; color: #2c5282; }}

  /* ===== 两栏布局 ===== */
  .two-col {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 16px;
  }}
  @media (max-width: 768px) {{ .two-col {{ grid-template-columns: 1fr; }} }}

  /* ===== 作者排行 ===== */
  .author-list {{ list-style: none; }}
  .author-list li {{
    padding: 6px 0; border-bottom: 1px solid #f0f0f0; font-size: 14px;
  }}
  .author-list .rank {{
    display: inline-block; width: 30px; font-weight: 700; color: #3182ce;
  }}
  .author-list .count {{ color: #a0aec0; font-size: 12px; }}

  /* ===== 论文表格 ===== */
  .table-wrapper {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  thead th {{
    background: #1a365d; color: white; padding: 10px 12px;
    text-align: left; font-weight: 500; position: sticky; top: 0;
  }}
  tbody td {{ padding: 8px 12px; border-bottom: 1px solid #edf2f7; }}
  tbody tr:hover {{ background: #ebf8ff; }}
  .col-num {{ width: 36px; text-align: center; color: #a0aec0; }}
  .col-title a {{ color: #2c5282; text-decoration: none; }}
  .col-title a:hover {{ text-decoration: underline; }}
  .col-date {{ width: 100px; white-space: nowrap; }}
  .col-cats {{ width: 140px; font-size: 11px; }}
  .col-authors {{ font-size: 12px; color: #718096; max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  /* 论文行按分类着色 */
  tbody tr {{ border-left: 3px solid transparent; }}
  tbody tr.row-ir {{ border-left-color: #55A868; }}
  tbody tr.row-ai {{ border-left-color: #C44E52; }}

  /* ===== 底部 ===== */
  .footer {{
    text-align: center; padding: 32px; color: #a0aec0; font-size: 12px;
  }}

  /* ===== 搜索框 ===== */
  .search-box {{
    margin-bottom: 12px;
  }}
  .search-box input {{
    width: 100%; padding: 10px 16px; border: 1px solid #e2e8f0;
    border-radius: 6px; font-size: 14px; outline: none;
  }}
  .search-box input:focus {{ border-color: #3182ce; box-shadow: 0 0 0 2px rgba(49,130,206,0.2); }}
</style>
</head>
<body>

<!-- 头部 -->
<div class="header">
  <h1>文献综述自动化抓取报告</h1>
  <div class="subtitle">{topic}</div>
  <div class="meta">
    生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')} &nbsp;|&nbsp;
    数据来源: arXiv API &nbsp;|&nbsp;
    抓取论文数: {total} 篇
  </div>
</div>

<!-- 统计卡片 -->
<div class="stats-grid">
  <div class="stat-card">
    <div class="number">{total}</div>
    <div class="label">抓取论文总数</div>
  </div>
  <div class="stat-card">
    <div class="number">{len(cat_counts)}</div>
    <div class="label">覆盖分类数</div>
  </div>
  <div class="stat-card">
    <div class="number">{len(month_counts)}</div>
    <div class="label">覆盖月份</div>
  </div>
  <div class="stat-card">
    <div class="number">{len(author_counts)}</div>
    <div class="label">独立作者数</div>
  </div>
</div>

<!-- 分类分布 -->
<div class="section">
  <div class="section-title">分类分布 (arXiv Categories)</div>
  <div class="chart-card">
    {cat_bars_html}
  </div>
</div>

<!-- 时间线 + 研究方向 两栏 -->
<div class="section two-col">
  <div>
    <div class="section-title">论文发表时间线</div>
    <div class="chart-card">
      <div class="timeline-container">
        {timeline_html}
      </div>
    </div>
  </div>
  <div>
    <div class="section-title">高产作者 TOP 15</div>
    <div class="chart-card">
      <ul class="author-list">
        {author_html}
      </ul>
    </div>
  </div>
</div>

<!-- 论文列表表格 -->
<div class="section">
  <div class="section-title">论文列表（点击标题跳转 arXiv）</div>
  <div class="chart-card">
    <div class="search-box">
      <input type="text" id="searchInput" placeholder="按标题、作者或分类搜索..." onkeyup="filterTable()">
    </div>
    <div class="table-wrapper">
      <table id="paperTable">
        <thead>
          <tr>
            <th>#</th>
            <th>标题</th>
            <th>日期</th>
            <th>分类</th>
            <th>作者</th>
          </tr>
        </thead>
        <tbody>
          {table_rows_html}
        </tbody>
      </table>
    </div>
  </div>
</div>

<!-- 底部 -->
<div class="footer">
  AI 辅助自动化文献综述系统 &copy; {datetime.now().year} &nbsp;|&nbsp;
  数据来源: arXiv.org &nbsp;|&nbsp;
  本报告自动生成
</div>

<script>
// 表格搜索过滤
function filterTable() {{
  const input = document.getElementById('searchInput');
  const filter = input.value.toLowerCase();
  const table = document.getElementById('paperTable');
  const rows = table.getElementsByTagName('tr');

  for (let i = 1; i < rows.length; i++) {{
    const row = rows[i];
    const text = row.textContent.toLowerCase();
    if (text.includes(filter)) {{
      row.style.display = '';
    }} else {{
      row.style.display = 'none';
    }}
  }}
}}
</script>

</body>
</html>"""

    # 写入文件
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


# ============================================================
# 主入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="文献综述可视化报告生成")
    parser.add_argument("--html-only", action="store_true", help="仅生成 HTML 报告")
    parser.add_argument("--terminal-only", action="store_true", help="仅终端输出")
    parser.add_argument("--input", "-i", default="data/papers_raw.json", help="论文 JSON 文件")
    parser.add_argument("--output", "-o", default="output/report.html", help="HTML 报告输出路径")
    parser.add_argument("--config", "-c", default="config.yaml", help="配置文件路径")
    args = parser.parse_args()

    config = load_config(args.config)

    # 加载论文数据
    if not os.path.exists(args.input):
        print(f"\n  [!] 找不到数据文件: {args.input}")
        print(f"  请先运行: python fetch_arxiv.py --mock")
        print(f"  或: python fetch_arxiv.py --summary")
        return 1

    papers = load_papers(args.input)

    # 终端输出
    if not args.html_only:
        print_terminal_report(papers, config)

    # 生成 HTML
    if not args.terminal_only:
        output_path = generate_html_report(papers, config, args.output)
        print(f"\n  [OK] HTML 报告已生成: {os.path.abspath(output_path)}")
        print(f"  请用浏览器打开该文件即可查看可视化报告")

    return 0


if __name__ == "__main__":
    sys.exit(main())
