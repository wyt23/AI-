#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import json
import csv
import argparse
import re
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from collections import defaultdict
import matplotlib.pyplot as plt
import pandas as pd
import subprocess
import matplotlib.font_manager as fm

from project_workspace import resolve_project_config


def choose_available_font(candidates):
    font_files = [
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for font_file in font_files:
        if os.path.exists(font_file):
            fm.fontManager.addfont(font_file)

    for font_name in candidates:
        try:
            fm.findfont(font_name, fallback_to_default=False)
            return font_name
        except ValueError:
            continue
    return None


def setup_fonts():
    candidates = [
        "PingFang SC",
        "Hiragino Sans GB",
        "STHeiti",
        "Heiti SC",
        "Songti SC",
        "Arial Unicode MS",
        "Noto Sans CJK SC",
        "WenQuanYi Micro Hei",
        "Microsoft YaHei",
        "SimHei",
    ]

    if os.getenv('GITHUB_ACTIONS') == 'true':
        try:
            subprocess.run(['sudo', 'apt-get', 'update'], check=True, capture_output=True)
            subprocess.run(['sudo', 'apt-get', 'install', '-y', 'fonts-wqy-microhei'], check=True, capture_output=True)

            font_path = '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc'
            if os.path.exists(font_path):
                fm.fontManager.addfont(font_path)
        except Exception as e:
            print(f"⚠️ 字体安装失败，图表可能缺失中文: {e}")

    chosen = choose_available_font(candidates)
    if chosen:
        plt.rcParams['font.family'] = 'sans-serif'
        plt.rcParams['font.sans-serif'] = [chosen, 'Arial Unicode MS', 'DejaVu Sans']
    else:
        plt.rcParams['font.sans-serif'] = ['DejaVu Sans']
        print("⚠️ 未找到中文字体，图表中文可能显示为方框。")

    # 解决负号显示问题
    plt.rcParams['axes.unicode_minus'] = False


setup_fonts()
# ==========================================
# 2. 初始化环境变量
load_dotenv()

API_KEY = os.getenv("DEEPSEEK_API_KEY") or os.getenv("AIHUBMIX_API_KEY")
BASE_URL = os.getenv("DEEPSEEK_BASE_URL") or os.getenv("AIHUBMIX_BASE_URL") or "https://api.deepseek.com"
MODEL = os.getenv("DEEPSEEK_MODEL") or os.getenv("AIHUBMIX_MODEL") or "deepseek-v4-flash"
REASONING_MODEL = os.getenv("REASONING_MODEL", MODEL)

client = None

INPUT_CARDS = "data/paper_cards.jsonl"
INPUT_RAW = "data/papers_raw.json"
OUTPUT_DIR = ""
OUTPUT_TAXONOMY = "taxonomy.json"
OUTPUT_CSV = "comparison.csv"
OUTPUT_TREND_JSON = "trend_analysis.json"
OUTPUT_TREND_LINE = "trend_line.png"
OUTPUT_PIE_CHART = "innovation_pie.png"
OUTPUT_FUTURE = "future_directions.json"
OUTPUT_ANNUAL_BAR = "annual_total.png"
OUTPUT_CATEGORY_HORIZONTAL = "category_horizontal.png"
OUTPUT_STACKED_AREA = "stacked_area.png"
OUTPUT_MD = "taxonomy.md"
OUTPUT_REVIEW = "review.md"
OUTPUT_REVIEW_QUALITY = "review_quality.json"
BATCH_SIZE = 15
CONFIDENCE_THRESHOLD = 0.4
CURRENT_TOPIC = "Literature Survey"
CURRENT_KEYWORDS = []


def safe_text(value, default=""):
    if value is None:
        return default
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ", ".join(safe_text(item) for item in value if safe_text(item))
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def safe_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [safe_text(item) for item in value if safe_text(item)]
    text = safe_text(value)
    return [text] if text else []


def safe_confidence(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def extract_json_object(text):
    content = safe_text(text).strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.MULTILINE).strip()
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for idx, char in enumerate(content):
        if char != "{":
            continue
        try:
            parsed, _end = decoder.raw_decode(content[idx:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM 返回的内容不包含合法 JSON")


def is_error_like_taxonomy_name(name):
    if not safe_text(name).strip():
        return False
    return bool(re.search(r"(error|no input|cannot merge|failed|exception|问题|错误)", safe_text(name), flags=re.IGNORECASE))


def validate_taxonomy_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("分类体系不是 JSON 对象")
    taxonomy = payload.get("taxonomy")
    if not isinstance(taxonomy, list) or not taxonomy:
        raise ValueError("分类体系缺少 taxonomy 列表")

    cleaned = []
    for item in taxonomy:
        if not isinstance(item, dict):
            continue
        name = safe_text(item.get("name")).strip()
        if not name or is_error_like_taxonomy_name(name):
            continue
        description = safe_text(item.get("description")).strip() or f"围绕“{CURRENT_TOPIC}”中的{name}方向。"
        subcategories = []
        for sub in item.get("subcategories") or []:
            if not isinstance(sub, dict):
                continue
            sub_name = safe_text(sub.get("name")).strip()
            if sub_name and not is_error_like_taxonomy_name(sub_name):
                subcategories.append(
                    {
                        "name": sub_name,
                        "description": safe_text(sub.get("description")).strip(),
                    }
                )
        cleaned.append(
            {
                "name": name,
                "description": description,
                "subcategories": subcategories,
            }
        )
    if not cleaned:
        raise ValueError("分类体系中没有可用类别")
    return {"taxonomy": cleaned}


def fallback_taxonomy_from_batches(all_batch_results):
    names = []
    seen = set()
    for text in all_batch_results:
        for line in safe_text(text).splitlines():
            match = re.match(r"^\s*(?:[-*]\s*)?(?:类别名称|Category(?:\s+Name)?)\s*[:：]\s*(.+?)\s*$", line, flags=re.IGNORECASE)
            if not match:
                continue
            name = re.sub(r"^[\"'“”]+|[\"'“”]+$", "", match.group(1).strip())
            key = name.lower()
            if name and key not in seen:
                seen.add(key)
                names.append(name)

    if not names:
        names = [
            "核心方法与模型",
            "系统实现与优化",
            "数据集与评测",
        ]

    taxonomy = [
        {
            "name": name,
            "description": f"围绕“{CURRENT_TOPIC}”中的{name}方向，基于批次聚类结果自动整理。",
            "subcategories": [],
        }
        for name in names[:6]
    ]
    return {"taxonomy": taxonomy}


def looks_like_generation_error_text(text):
    text = safe_text(text)
    if not text:
        return False
    error_markers = [
        r"(?m)^#{1,6}\s*.*Error",
        r"User did not provide clustering results",
        r"Cannot merge",
        r"Error: No Input",
        r"No Input",
        r"failed to parse",
        r"没有.*结果",
    ]
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in error_markers)


def project_topic(config=None):
    return safe_text((config or {}).get("topic"), "Literature Survey").strip() or "Literature Survey"


def project_keywords(config=None):
    terms = (config or {}).get("arxiv", {}).get("search_terms", [])
    return [safe_text(term).strip() for term in terms if safe_text(term).strip()]
	
def load_cards(path):
    papers = []
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line: continue
            card = json.loads(line)
            papers.append(card)
    print(f"成功读取 {len(papers)} 篇论文卡片")
    return papers

def load_raw_papers(path):
    title_to_abstract = {}
    title_to_year = {}
    title_to_authors = {}
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
        if isinstance(data, list):
            for item in data:
                title = item.get("title")
                if not title: continue
                abstract = item.get("abstract", "")
                if abstract: title_to_abstract[title] = abstract
                published = item.get("published", "")
                if published:
                    year = published[:4]
                    if year.isdigit():
                        title_to_year[title] = year
                authors = item.get("authors", [])
                if authors and isinstance(authors, list):
                    title_to_authors[title] = "; ".join(authors)
    print(f"成功建立映射：摘要 {len(title_to_abstract)} 篇，年份 {len(title_to_year)} 篇，作者 {len(title_to_authors)} 篇")
    return title_to_abstract, title_to_year, title_to_authors

def merge_data(cards, title_to_abstract, title_to_year, title_to_authors):
    for card in cards:
        title = safe_text(card.get("title"))
        card["abstract"] = title_to_abstract.get(title, "")
        card["year"] = title_to_year.get(title, "")
        card["authors"] = title_to_authors.get(title, "")
    return cards
	
def infer_complexity_by_rule(card):
    method = safe_text(card.get("method")).lower()
    high_keywords = [
        "multi-agent", "multi agent", "agentic", "graph", "knowledge graph",
        "graphrag", "kg-rag", "reinforcement learning", "rl", "policy optimization",
        "iterative", "monte carlo", "mcts", "process supervision", "full fine-tuning",
        "end-to-end", "large scale", "hierarchical", "heterogeneous graph", "neural symbolic"
    ]
    low_keywords = [
        "lora", "adapter", "lightweight", "efficient", "pruning", "training-free",
        "linear", "faiss", "hnsw", "hash", "sketch"
    ]
    if any(kw in method for kw in high_keywords):
        return "High"
    if any(kw in method for kw in low_keywords):
        return "Low"
    return "Medium"

def cluster_batch(batch):
    if client is None:
        return "Error: 缺少 DeepSeek API Key，无法生成聚类分析。"
    batch_text = ""
    for i, p in enumerate(batch, 1):
        batch_text += (
            f"\n论文 {i}:\n"
            f"标题: {safe_text(p.get('title'))}\n"
            f"问题: {safe_text(p.get('problem'))}\n"
            f"核心思想: {safe_text(p.get('key_idea'))}\n"
            f"方法: {safe_text(p.get('method'))}\n"
            f"摘要: {safe_text(p.get('abstract'))[:500]}\n"
        )
    keyword_text = "、".join(CURRENT_KEYWORDS[:12]) or "未指定"
    prompt = f"""你是一个研究领域专家。以下是一组关于“{CURRENT_TOPIC}”的论文（共{len(batch)}篇）。
项目检索关键词：{keyword_text}
请分析这些论文，找出它们的主要研究方向，归纳出2-4个主题类别。
对每个类别请输出：
- 类别名称（简短）
- 类别定义（一句话说明该类别在“{CURRENT_TOPIC}”中关注什么问题）
- 属于该类别的论文编号及标题（格式：论文编号: 标题）
输出格式示例：
类别名称: 任务规划与决策
类别定义: 面向当前主题中长程任务执行、决策规划或控制策略的方法。
论文列表: 论文1: xxx, 论文2: yyy
类别名称: 数据集与基准评测
类别定义: 构建或使用基准、指标与实验协议来评价当前主题方法。
论文列表: 论文3: zzz
请严格按照上述格式输出，不要输出无关内容。
"""
    try:
        response = client.chat.completions.create(
            model=MODEL, messages=[{"role": "user", "content": prompt}],
            temperature=0.3, max_tokens=1500
        )
        return response.choices[0].message.content
    except Exception as exc:
        error_text = f"Error: 聚类批次调用失败。{safe_text(exc)}"
        print(error_text, flush=True)
        return error_text

def merge_clusters(all_batch_results):
    if client is None:
        raise RuntimeError("缺少 DeepSeek API Key，无法合并分类体系。")
    combined_text = "\n\n=== 下一批次 ===\n\n".join(all_batch_results)
    prompt = f"""以下是多个批次对“{CURRENT_TOPIC}”相关论文的聚类结果。请将这些结果合并成一个统一的分类体系，合并相似的类别，重命名不清晰的类别，最终输出一个完整的分类体系（JSON格式）。
要求：
- 分类体系为两层：第一层是大的研究方向（3-6个），第二层是具体子类（若有需要）。
- 每个类别需包含名称和简要说明。
- 类别名称必须贴合“{CURRENT_TOPIC}”，不要套用固定 RAG 分类，除非输入论文确实属于 RAG。
- 输出必须是合法的JSON，格式如下：
{{
  "taxonomy": [
    {{
      "name": "任务规划与决策",
      "description": "...",
      "subcategories": [
        {{"name": "长程规划", "description": "..."}}
      ]
    }}
  ]
}}
以下是各批次的聚类结果：
{combined_text}
"""
    last_error = None
    for attempt in range(1, 4):
        try:
            kwargs = {
                "model": MODEL,
                "messages": [
                    {"role": "system", "content": "你只输出合法 JSON 对象，不输出 Markdown 或解释。"},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2 if attempt == 1 else 0.0,
                "max_tokens": 2000,
            }
            if attempt >= 2:
                kwargs["response_format"] = {"type": "json_object"}
            response = client.chat.completions.create(**kwargs)
            result = response.choices[0].message.content
            payload = extract_json_object(result)
            return validate_taxonomy_payload(payload)
        except Exception as exc:
            last_error = exc
            print(f"合并分类体系第 {attempt}/3 次失败：{exc}", flush=True)

    print(f"警告：DeepSeek 分类体系 JSON 多次失败，改用本地兜底分类。原因：{last_error}", flush=True)
    return fallback_taxonomy_from_batches(all_batch_results)

def generate_future_directions(papers):
    if client is None:
        return {"research_gaps": [{"gap": "分析未运行", "description": "缺少 DeepSeek API Key，暂未生成研究空白。", "future_directions": []}]}
    all_limitations = []
    for p in papers:
        lim = safe_text(p.get("limitations")).strip()
        if lim and lim.lower() not in ["not reported", "null", "none", ""]:
            if len(lim) > 500: lim = lim[:500] + "..."
            all_limitations.append(f"论文：{safe_text(p.get('title'))}\n局限性：{lim}")
    if not all_limitations:
        print("警告：未发现有效的 limitations 数据，将基于论文问题生成空白分析。")
        for p in papers:
            problem = safe_text(p.get("problem")).strip()
            if problem:
                all_limitations.append(f"论文：{safe_text(p.get('title'))}\n核心问题：{problem[:300]}")
    if not all_limitations:
        return {"research_gaps": [{"gap": "数据不足", "description": "无法从现有卡片中提取足够信息。", "future_directions": []}]}
    limitations_text = "\n---\n".join(all_limitations[:100])
    prompt = f"""你是一位“{CURRENT_TOPIC}”领域的资深研究员。以下是当前项目论文中作者自述的局限性（或核心问题）。请综合分析这些局限性，提炼出当前主题仍然存在的 **3-5 个核心研究空白**，并针对每个空白提出 **未来研究方向**。
要求：
- 每个空白应有清晰的名称和详细描述。
- 每个空白至少提出 2 个未来研究方向。
- 不要套用 RAG/检索增强生成术语，除非局限性文本本身明确涉及。
- 输出必须是一个 JSON 对象，格式如下：
{{
  "research_gaps": [
    {{
      "gap": "研究空白名称",
      "description": "详细描述",
      "future_directions": ["方向1", "方向2", "方向3"]
    }}
  ]
}}
局限性汇总：
{limitations_text}
"""
    try:
        response = client.chat.completions.create(
            model=REASONING_MODEL, messages=[{"role": "user", "content": prompt}],
            temperature=0.7, max_tokens=2000
        )
        result = response.choices[0].message.content
        start = result.find('{')
        end = result.rfind('}') + 1
        if start != -1 and end != -1:
            return json.loads(result[start:end])
        else:
            raise ValueError("No JSON found")
    except Exception as e:
        print(f"生成研究空白时出错：{e}")
        return {"research_gaps": [{"gap": "分析失败", "description": str(e), "future_directions": []}]}

def generate_comparison_csv(papers, output_path):
    rows = []
    for p in papers:
        confidence = safe_confidence(p.get("confidence_level"))
        if confidence < CONFIDENCE_THRESHOLD: continue
        innov_str = ", ".join(safe_list(p.get("innovation_type")))
        pros = safe_text(p.get("results_summary"))[:150]
        cons = safe_text(p.get("limitations"))
        complexity = infer_complexity_by_rule(p)
        row = {
            "Title": safe_text(p.get("title")),
            "Year": safe_text(p.get("year")),
            "Authors": safe_text(p.get("authors")),
            "Category": safe_text(p.get("best_fit_category")),
            "Method": safe_text(p.get("method")),
            "Complexity": complexity,
            "Scenario": safe_text(p.get("dataset_or_scenario")),
            "Pros": pros,
            "Cons": cons,
            "DataDriven": "Yes" if safe_text(p.get("dataset_or_scenario")) else "No",
            "InnovationType": innov_str,
            "Confidence": confidence,
        }
        rows.append(row)
    if not rows:
        rows.append(
            {
                "Title": "",
                "Year": "",
                "Authors": "",
                "Category": "",
                "Method": "",
                "Complexity": "",
                "Scenario": "",
                "Pros": "",
                "Cons": "",
                "DataDriven": "",
                "InnovationType": "",
                "Confidence": "",
            }
        )
    with open(output_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"对比表已保存到 {output_path}，共 {len(rows)} 行（过滤置信度 < {CONFIDENCE_THRESHOLD} 的论文）")

def load_trend_data(papers, title_to_year):
    cat_trend = defaultdict(lambda: defaultdict(int))
    innovation_counter = defaultdict(int)
    for p in papers:
        title = safe_text(p.get("title"))
        year = title_to_year.get(title, "unknown")
        if year == "unknown": continue
        cat = safe_text(p.get("best_fit_category"), "其他") or "其他"
        cat_trend[year][cat] += 1
        for innov in safe_list(p.get("innovation_type")):
            innovation_counter[innov] += 1
    cat_trend = {year: dict(cats) for year, cats in sorted(cat_trend.items())}
    innovation_dist = dict(sorted(innovation_counter.items(), key=lambda x: x[1], reverse=True))
    return cat_trend, innovation_dist

def generate_trend_json(cat_trend, innovation_dist, output_path):
    yearly_total = {year: sum(cats.values()) for year, cats in cat_trend.items()}
    trend_data = {
        "category_trend": cat_trend, "innovation_distribution": innovation_dist,
        "summary": {
            "total_papers": sum(yearly_total.values()), "years": list(cat_trend.keys()),
            "yearly_total": yearly_total, "dominant_categories": _get_dominant_categories(cat_trend)
        }
    }
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(trend_data, f, ensure_ascii=False, indent=2)
    print(f"趋势分析 JSON 已保存到 {output_path}")

def _get_dominant_categories(cat_trend, top_n=3):
    summary = {}
    for year, cats in cat_trend.items():
        sorted_cats = sorted(cats.items(), key=lambda x: x[1], reverse=True)
        summary[year] = [{"category": cat, "count": cnt} for cat, cnt in sorted_cats[:top_n]]
    return summary

def draw_trend_line_chart(cat_trend, output_path, top_n=5):
    all_cats = set()
    for year_cats in cat_trend.values(): all_cats.update(year_cats.keys())
    cat_total = {}
    for cat in all_cats:
        total = sum(cat_trend.get(year, {}).get(cat, 0) for year in cat_trend)
        cat_total[cat] = total
    top_cats = [cat for cat, _ in sorted(cat_total.items(), key=lambda x: x[1], reverse=True)[:top_n]]
    years = sorted(cat_trend.keys())
    plt.figure(figsize=(10, 6))
    for cat in top_cats:
        counts = [cat_trend[year].get(cat, 0) for year in years]
        plt.plot(years, counts, marker='o', label=cat)
    plt.xlabel("年份")
    plt.ylabel("论文数量")
    plt.title("{} 研究方向年度趋势 (Top {})".format(CURRENT_TOPIC[:30], top_n))
    plt.legend()
    plt.grid(True, linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"趋势折线图已保存到 {output_path}")

def draw_innovation_pie_chart(innovation_dist, output_path, top_n=8):
    sorted_items = sorted(innovation_dist.items(), key=lambda x: x[1], reverse=True)
    if len(sorted_items) > top_n:
        top_items = sorted_items[:top_n]
        other_sum = sum(cnt for _, cnt in sorted_items[top_n:])
        data = dict(top_items)
        data["其他"] = other_sum
    else:
        data = dict(sorted_items)
    plt.figure(figsize=(10, 8))
    labels = list(data.keys())
    sizes = list(data.values())
    explode = [0.05 if label == "其他" else 0 for label in labels]
    plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=90, explode=explode, shadow=True)
    plt.title("创新类型分布")
    plt.axis('equal')
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"创新类型饼图已保存到 {output_path}")

def plot_annual_total(cat_trend, output_path):
    years = sorted(cat_trend.keys())
    totals = [sum(cat_trend[year].values()) for year in years]
    plt.figure(figsize=(10, 6))
    plt.bar(years, totals, color='steelblue')
    plt.xlabel("年份")
    plt.ylabel("论文数量")
    plt.title("{} 论文年度发表量".format(CURRENT_TOPIC[:30]))
    for i, v in enumerate(totals):
        plt.text(i, v + 0.5, str(v), ha='center', va='bottom')
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"年度发表量柱状图已保存到 {output_path}")

def plot_category_horizontal_bar(cat_trend, output_path):
    category_total = defaultdict(int)
    for year, cats in cat_trend.items():
        for cat, cnt in cats.items(): category_total[cat] += cnt
    sorted_cats = sorted(category_total.items(), key=lambda x: x[1], reverse=True)
    cats = [item[0] for item in sorted_cats]
    counts = [item[1] for item in sorted_cats]
    plt.figure(figsize=(10, 8))
    plt.barh(cats, counts, color='darkorange')
    plt.xlabel("论文数量")
    plt.ylabel("技术类别")
    plt.title("各技术类别论文数量分布")
    for i, v in enumerate(counts):
        plt.text(v + 0.5, i, str(v), va='center')
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"水平柱状图已保存到 {output_path}")

def plot_stacked_area(cat_trend, output_path):
    years = sorted(cat_trend.keys())
    all_cats = set()
    for year_cats in cat_trend.values(): all_cats.update(year_cats.keys())
    cat_total = {}
    for cat in all_cats:
        total = sum(cat_trend.get(year, {}).get(cat, 0) for year in years)
        cat_total[cat] = total
    top_cats = [cat for cat, _ in sorted(cat_total.items(), key=lambda x: x[1], reverse=True)[:5]]
    other_cats = [cat for cat in all_cats if cat not in top_cats]
    data = {cat: [cat_trend[year].get(cat, 0) for year in years] for cat in top_cats}
    if other_cats:
        other_series = [sum(cat_trend[year].get(cat, 0) for cat in other_cats) for year in years]
        data["其他"] = other_series
    plt.figure(figsize=(12, 6))
    plt.stackplot(years, data.values(), labels=data.keys(), alpha=0.8)
    plt.xlabel("年份")
    plt.ylabel("论文数量")
    plt.title("每年各技术类别论文数量变化趋势（堆叠面积图）")
    plt.legend(loc='upper left')
    plt.grid(True, linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"堆叠面积图已保存到 {output_path}")

# 核心新增：自动生成完整综述
def format_count_map(count_map):
    if not count_map:
        return "暂无可统计数据"
    return "、".join(f"{key} 年 {value} 篇" for key, value in sorted(count_map.items()))


def build_review_evidence(papers, limit=48):
    """Create a compact, traceable and category-diverse evidence pack."""
    ranked = sorted(
        papers,
        key=lambda item: (safe_confidence(item.get("confidence_level")), safe_text(item.get("year"))),
        reverse=True,
    )
    selected = []
    category_counts = defaultdict(int)
    for paper in ranked:
        category = safe_text(paper.get("best_fit_category"), "未分类")
        if category_counts[category] >= 6 and len(selected) < max(12, limit // 2):
            continue
        selected.append(paper)
        category_counts[category] += 1
        if len(selected) >= limit:
            break
    evidence = []
    for index, paper in enumerate(selected, 1):
        source_id = f"P{index:03d}"
        evidence.append({
            "id": source_id,
            "title": safe_text(paper.get("title"), "Untitled"),
            "authors": safe_text(paper.get("authors"), "Unknown authors"),
            "year": safe_text(paper.get("year"), "n.d."),
            "category": safe_text(paper.get("best_fit_category"), "未分类"),
            "problem": safe_text(paper.get("problem"))[:240],
            "method": safe_text(paper.get("method"))[:260],
            "results": safe_text(paper.get("results_summary"))[:320],
            "limitations": safe_text(paper.get("limitations"))[:260],
            "confidence": round(safe_confidence(paper.get("confidence_level")), 3),
            "arxiv_id": safe_text(paper.get("arxiv_id")),
        })
    return evidence


def review_references(evidence):
    lines = ["## 参考文献", ""]
    for source in evidence:
        arxiv_id = source.get("arxiv_id")
        link = f" https://arxiv.org/abs/{arxiv_id}" if arxiv_id and arxiv_id != "Not reported" else ""
        lines.append(
            f"- [{source['id']}] {source['authors']} ({source['year']}). "
            f"*{source['title']}*.{link}"
        )
    return "\n".join(lines) + "\n"


def calculate_review_quality(review_text, evidence, generation_mode):
    allowed = {item["id"] for item in evidence}
    cited = set(re.findall(r"\[(P\d{3})\]", review_text)) & allowed
    factual_lines = [
        line for line in review_text.splitlines()
        if len(line.strip()) >= 30 and not line.lstrip().startswith(("#", "- [P", "!"))
    ]
    supported_lines = [line for line in factual_lines if re.search(r"\[P\d{3}\]", line)]
    coverage = len(supported_lines) / len(factual_lines) if factual_lines else 0.0
    source_ratio = len(cited) / len(evidence) if evidence else 0.0
    section_count = len(re.findall(r"^##\s+", review_text, flags=re.MULTILINE))
    structure = min(1.0, section_count / 7)
    overall = 0.50 * min(1.0, coverage * 1.5) + 0.30 * min(1.0, source_ratio * 2) + 0.20 * structure
    if generation_mode != "evidence_synthesis":
        overall = min(overall, 0.55)
    return {
        "generation_mode": generation_mode,
        "overall_score": round(overall, 3),
        "citation_coverage": round(coverage, 3),
        "cited_sources": len(cited),
        "evidence_sources": len(evidence),
        "section_count": section_count,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def synthesize_evidence_review(topic, project_name, evidence, trend_data, taxonomy_content, future_data):
    if client is None or len(evidence) < 5:
        return ""
    evidence_text = json.dumps(evidence, ensure_ascii=False, indent=2)
    trend_summary = json.dumps(trend_data.get("summary", {}), ensure_ascii=False)
    gaps = json.dumps(future_data.get("research_gaps", []), ensure_ascii=False)
    prompt = f"""你是一位严谨的学术综述作者。请为项目“{project_name}”撰写关于“{topic}”的中文技术综述。

你只能依据下方证据包、统计摘要、分类体系和研究空白进行综合，不得补写证据中没有的性能数字、结论或论文。每个关于具体方法、结果、优劣或研究判断的段落都必须使用 [P001] 格式引用来源；同一判断可引用多个来源。必须比较不同路线，解释共识、差异、适用条件和证据边界，而不是逐篇罗列。

输出要求：
- 只输出 Markdown 正文，不要代码围栏，不要输出参考文献章节（系统会自动附加）。
- 结构必须包含：摘要、1. 引言、2. 研究演进与趋势、3. 技术分类与核心路线、4. 方法对比与关键权衡、5. 证据冲突与研究局限、6. 研究空白与未来方向、7. 结论。
- 在趋势章节适当插入以下原样图片链接：![论文年度发表量](annual_total.png)、![研究方向年度趋势](trend_line.png)、![创新类型分布](innovation_pie.png)。
- 明确说明样本与检索范围限制；避免“全面证明”“必然”等过强措辞。
- 正文建议 3000-5000 中文字，信息密度优先。

统计摘要：{trend_summary}

分类体系：
{taxonomy_content}

研究空白候选：{gaps}

证据包：
{evidence_text}
"""
    response = client.chat.completions.create(
        model=REASONING_MODEL,
        messages=[
            {"role": "system", "content": "你只依据给定证据撰写可追溯的学术综述，所有具体论断均附来源编号。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.25,
        max_tokens=7000,
    )
    text = safe_text(response.choices[0].message.content).strip()
    allowed = {item["id"] for item in evidence}
    used = set(re.findall(r"\[(P\d{3})\]", text))
    invalid = used - allowed
    if invalid or len(used) < min(6, len(evidence)) or len(text) < 1800:
        raise ValueError(f"综述引用校验未通过：有效引用 {len(used)}，非法引用 {sorted(invalid)}")
    return text + "\n\n" + review_references(evidence)


def generate_full_review(output_dir, config=None, papers=None):
    print("开始自动生成完整综述文献...")
    
    with open(os.path.join(output_dir, OUTPUT_MD), 'r', encoding='utf-8') as f:
        taxonomy_content = f.read()
    with open(os.path.join(output_dir, OUTPUT_TREND_JSON), 'r', encoding='utf-8') as f:
        trend_data = json.load(f)
    with open(os.path.join(output_dir, OUTPUT_FUTURE), 'r', encoding='utf-8') as f:
        future_data = json.load(f)
    df_comparison = pd.read_csv(os.path.join(output_dir, OUTPUT_CSV))
    topic = (config or {}).get("topic") or CURRENT_TOPIC or "Literature Survey"
    project_name = (config or {}).get("project", {}).get("name", topic)

    evidence = build_review_evidence(papers or [])
    if evidence:
        try:
            synthesized = synthesize_evidence_review(
                topic, project_name, evidence, trend_data, taxonomy_content, future_data
            )
            if synthesized:
                output_path = os.path.join(output_dir, OUTPUT_REVIEW)
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(synthesized)
                quality = calculate_review_quality(synthesized, evidence, "evidence_synthesis")
                with open(os.path.join(output_dir, OUTPUT_REVIEW_QUALITY), 'w', encoding='utf-8') as f:
                    json.dump(quality, f, ensure_ascii=False, indent=2)
                print(f"证据化完整综述已生成，质量分：{quality['overall_score']:.2f}")
                return output_path
        except Exception as exc:
            print(f"警告：证据化综述生成失败，改用规则化兜底版本。原因：{exc}", flush=True)

    title = f"# {topic} 技术研究综述\n"
    abstract = """## 摘要
本文基于{}篇与“{}”相关的论文，系统梳理了该主题的研究分类体系、年度发展趋势、核心技术方法对比，并提炼了当前研究的核心空白与未来发展方向。本文所有分析内容均基于论文数据自动化生成，用于辅助快速了解该主题的研究现状。
""".format(trend_data['summary']['total_papers'], topic)
    
    introduction = """## 1. 引言
{} 是当前人工智能研究中的重要方向。不同论文可能分别关注模型架构、训练范式、任务规划、评测基准、系统部署或具体应用场景。自动化梳理该主题的论文，可以帮助研究者快速识别主流技术路线、代表性任务与尚未解决的问题。

本文围绕项目“{}”收集的{}篇论文开展结构化分析，旨在为相关研究者提供清晰的领域研究脉络、技术发展现状与未来研究方向参考。
""".format(topic, project_name, trend_data['summary']['total_papers'])
    
    trend_section = f"## 2. {topic} 研究发展趋势\n"
    yearly_total = trend_data['summary']['yearly_total']
    trend_section += "### 2.1 年度论文发表量趋势\n"
    trend_section += "从当前项目收录数据看，年度论文数量分布为：{}。由于该统计基于当前项目的检索范围和样本规模，适合用于观察主题内部趋势，而不应直接等同于全领域发表总量。\n".format(
        format_count_map(yearly_total)
    )
    trend_section += f"![论文年度发表量]({OUTPUT_ANNUAL_BAR})\n\n"
    trend_section += "### 2.2 核心技术类别发展趋势\n"
    dominant = trend_data['summary'].get('dominant_categories', {})
    if dominant:
        latest_year = sorted(dominant.keys())[-1]
        latest_items = dominant.get(latest_year, [])
        latest_desc = "、".join(f"{item['category']}（{item['count']}篇）" for item in latest_items)
        trend_section += f"在最新年份 {latest_year} 中，当前项目样本的主要类别包括：{latest_desc or '暂无'}。\n"
    else:
        trend_section += "当前样本规模较小，技术类别趋势主要用于快速浏览，不适合做强结论。\n"
    trend_section += f"![各技术类别论文数量分布]({OUTPUT_CATEGORY_HORIZONTAL})\n\n"
    trend_section += f"![研究方向年度趋势（Top 5）]({OUTPUT_TREND_LINE})\n\n"
    trend_section += f"![每年各技术类别论文数量变化趋势]({OUTPUT_STACKED_AREA})\n\n"
    trend_section += "### 2.3 创新类型分布\n"
    trend_section += "创新类型分布用于观察当前样本中不同技术贡献的相对占比，具体结论需结合单篇论文方法与应用场景进一步判断。\n"
    trend_section += f"![创新类型分布]({OUTPUT_PIE_CHART})\n\n"
    
    taxonomy_section = f"## 3. {topic} 研究分类体系\n"
    if looks_like_generation_error_text(taxonomy_content):
        taxonomy_section += "当前自动聚类结果出现问题，分类体系无法可靠生成。建议检查 DeepSeek API Key、项目配置和生成日志后重试。\n\n"
        taxonomy_section += "### 3.1 聚类结果异常\n"
        taxonomy_section += "无法从聚类输出中提取有效的分类体系。请查看后台日志或重新运行 `cluster_analysis.py`。\n\n"
    else:
        taxonomy_section += "基于当前项目论文的聚类分析，本文将该主题的研究方向划分为以下核心类别，每个类别均包含明确的研究范围与核心方向：\n\n"
        taxonomy_section += taxonomy_content + "\n"
    
    comparison_section = "## 4. 核心技术方法对比分析\n"
    comparison_section += "本文对全量论文进行了结构化的方法对比，从方法名称、复杂度、适用场景、优缺点、创新类型等多个维度进行了全面梳理，完整对比表见附件`comparison.csv`。以下为核心方法的整体特征总结：\n\n"
    complexity_dist = df_comparison['Complexity'].value_counts().to_dict()
    comparison_section += "### 4.1 方法复杂度分布\n"
    comparison_section += "在所有有效论文中，复杂度为「Medium」的方法共{}篇；「High」复杂度的方法共{}篇；「Low」复杂度的方法共{}篇。该复杂度判断来自规则化方法描述，用于辅助筛选重点阅读对象。\n".format(
        complexity_dist.get('Medium', 0), complexity_dist.get('High', 0), complexity_dist.get('Low', 0)
    )
    scenario_dist = df_comparison['Category'].value_counts().head(5).to_dict()
    comparison_section += "### 4.2 核心适用场景\n"
    comparison_section += "当前样本中的核心适用场景集中在以下方向：\n"
    for scenario, count in scenario_dist.items():
        comparison_section += f"- {scenario}：{count}篇论文\n"
    comparison_section += "\n"
    
    # 修改后：使用 enumerate 自动生成 5.1、5.2、5.3、5.4 编号
    future_section = "## 5. 研究空白与未来发展方向\n"
    future_section += "基于当前项目论文的局限性分析，本文提炼出该主题的{}个核心研究空白，并针对每个空白提出了对应的未来研究方向：\n\n".format(len(future_data['research_gaps']))
    for idx, gap in enumerate(future_data['research_gaps'], 1):
        future_section += f"### 5.{idx} {gap['gap']}\n"
        future_section += f"{gap['description']}\n\n"
        future_section += "**未来研究方向**：\n"
        for direction in gap['future_directions']:
            future_section += f"- {direction}\n"
        future_section += "\n"
    
    conclusion = "## 6. 结论\n"
    conclusion += """本项目围绕“{}”完成了从论文检索、结构化字段抽取、聚类分析、趋势图生成到综述写作的自动化流程。当前样本共包含{}篇论文，覆盖的年份分布为：{}。

从当前结果看，该主题的研究脉络可以通过分类体系、方法对比表和研究空白三类产物进行快速浏览。由于检索范围、关键词和样本数量会影响统计结果，后续可通过扩展关键词、增加回看天数或加入更多 arXiv 分类来获得更完整的综述视角。

本文所有分析内容均基于论文数据自动化生成，可为相关研究者提供有价值的参考。
""".format(topic, trend_data['summary']['total_papers'], format_count_map(yearly_total))
    
    reference = "## 参考文献\n"
    reference += "本文分析的全量论文清单及详细信息，可参考附件`comparison.csv`中的完整列表。\n"
    
    full_review = title + abstract + introduction + trend_section + taxonomy_section + comparison_section + future_section + conclusion + reference
    output_path = os.path.join(output_dir, OUTPUT_REVIEW)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(full_review)
    quality = calculate_review_quality(full_review, evidence, "structured_fallback")
    with open(os.path.join(output_dir, OUTPUT_REVIEW_QUALITY), 'w', encoding='utf-8') as f:
        json.dump(quality, f, ensure_ascii=False, indent=2)
    print(f"完整综述文献已生成，保存路径：{output_path}")
    return output_path

def generate_taxonomy_md(taxonomy, output_path):
    md_content = ""
    # 为一级分类添加数字序号（从1开始，对应综述的3.1、3.2...）
    for idx, category in enumerate(taxonomy['taxonomy'], 1):
        # 生成带数字的二级标题（如### 3.1 检索策略优化）
        md_content += f"### 3.{idx} {category['name']}\n"  
        md_content += f"{category['description']}\n\n"
        if 'subcategories' in category and category['subcategories']:
            for sub in category['subcategories']:
                # 子类别仍用无序列表（或改为1.、2.有序列表）
                md_content += f"- **{sub['name']}**：{sub['description']}\n"
            md_content += "\n"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(md_content)

def configure_paths(config_path):
    config = resolve_project_config(config_path)
    global INPUT_CARDS, INPUT_RAW, OUTPUT_DIR, MODEL, REASONING_MODEL, client, CURRENT_TOPIC, CURRENT_KEYWORDS

    INPUT_CARDS = config["output"]["paper_cards"]
    INPUT_RAW = config["output"]["raw_papers"]
    CURRENT_TOPIC = project_topic(config)
    CURRENT_KEYWORDS = project_keywords(config)
    output_root = Path(config["output"]["outputs_dir"])
    today = datetime.today().strftime('%Y-%m-%d')
    OUTPUT_DIR = str(output_root / today)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    base_url = os.getenv("DEEPSEEK_BASE_URL") or os.getenv("AIHUBMIX_BASE_URL") or config.get("llm", {}).get("base_url") or BASE_URL
    model = os.getenv("DEEPSEEK_MODEL") or os.getenv("AIHUBMIX_MODEL") or config.get("llm", {}).get("model") or MODEL
    MODEL = model
    REASONING_MODEL = os.getenv("REASONING_MODEL", model)
    api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("AIHUBMIX_API_KEY") or API_KEY
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0, max_retries=2) if api_key else None
    return config


def main(config_path="config.yaml"):
    config = configure_paths(config_path)
    today = datetime.today().strftime('%Y-%m-%d')
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"输出文件夹已创建：{OUTPUT_DIR}")

    cards = load_cards(INPUT_CARDS)
    title_to_abstract, title_to_year, title_to_authors = load_raw_papers(INPUT_RAW)
    merged_cards = merge_data(cards, title_to_abstract, title_to_year, title_to_authors)

    print("开始聚类分析...")
    batches = [merged_cards[i:i+BATCH_SIZE] for i in range(0, len(merged_cards), BATCH_SIZE)]
    batch_results = []
    for i, batch in enumerate(batches, 1):
        print(f"处理批次 {i}/{len(batches)}...")
        result = cluster_batch(batch)
        batch_results.append(result)
    taxonomy = merge_clusters(batch_results)
    with open(os.path.join(OUTPUT_DIR, OUTPUT_TAXONOMY), 'w', encoding='utf-8') as f:
        json.dump(taxonomy, f, ensure_ascii=False, indent=2)
    generate_taxonomy_md(taxonomy, os.path.join(OUTPUT_DIR, OUTPUT_MD))

    generate_comparison_csv(merged_cards, os.path.join(OUTPUT_DIR, OUTPUT_CSV))

    cat_trend, innovation_dist = load_trend_data(merged_cards, title_to_year)
    generate_trend_json(cat_trend, innovation_dist, os.path.join(OUTPUT_DIR, OUTPUT_TREND_JSON))
    plot_annual_total(cat_trend, os.path.join(OUTPUT_DIR, OUTPUT_ANNUAL_BAR))
    plot_category_horizontal_bar(cat_trend, os.path.join(OUTPUT_DIR, OUTPUT_CATEGORY_HORIZONTAL))
    draw_trend_line_chart(cat_trend, os.path.join(OUTPUT_DIR, OUTPUT_TREND_LINE))
    plot_stacked_area(cat_trend, os.path.join(OUTPUT_DIR, OUTPUT_STACKED_AREA))
    draw_innovation_pie_chart(innovation_dist, os.path.join(OUTPUT_DIR, OUTPUT_PIE_CHART))

    future_directions = generate_future_directions(merged_cards)
    with open(os.path.join(OUTPUT_DIR, OUTPUT_FUTURE), 'w', encoding='utf-8') as f:
        json.dump(future_directions, f, ensure_ascii=False, indent=2)

    # 自动生成最终综述
    generate_full_review(OUTPUT_DIR, config=config, papers=merged_cards)

    print("所有任务已完成！")
    print(f"所有输出文件均保存在：{OUTPUT_DIR}")
    print(f"完整综述文献路径：{os.path.join(OUTPUT_DIR, OUTPUT_REVIEW)}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成聚类、图表与完整综述")
    parser.add_argument("--config", "-c", default="config.yaml", help="项目配置文件路径")
    args = parser.parse_args()
    main(args.config)
