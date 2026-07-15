import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from project_workspace import resolve_project_config


load_dotenv()

EXTRACTION_PROFILE = "project-aware-v2"

PROMPT_TEMPLATE = """你是一个严谨的 AI 研究文献综述助手。请围绕当前项目主题提取论文信息，不要把论文强行归入 RAG、检索增强生成或任何固定领域，除非论文原文本身明确属于该方向。

# 当前综述项目
【项目主题】: {topic}
【检索关键词】: {keywords}

# 待分析内容：
【标题】: {title}
【摘要】: {abstract}
【引言(贡献段)】: {intro}
【结论(局限与展望)】: {conclusion}

# 任务要求：
请判断这篇论文与当前项目主题的关系，并提取 11 个核心字段，以 JSON 格式输出。

# 字段要求:
1. title: 论文标题
2. problem: 论文要解决的核心问题或研究痛点 (30字内)
3. key_idea: 重点参考[引言]中的贡献说明，提取其核心想法 (30字内)
4. method: 识别具体方法、模型、系统、算法或分析框架 (30字内)
5. dataset_or_scenario: 数据集、实验环境、应用场景或任务设置
6. metrics: 评价指标；不要输出 null，若无明确线索请填 "Not reported"。核心逻辑：作者宣称的“最高水平”或“性能提升”通常对应一个评价维度。
   - 提取方式：
     a) 优先提取具体缩写：如 ROUGE, BLEU, F1, EM, MRR 等。
     b) 若无缩写，提取评价对象：如成功率、准确率、召回率、任务完成率、碰撞率、推理延迟、模型参数量、人类偏好等。
     c) 结合论文任务谨慎推断，不要使用与项目无关的固定指标。
     若论文不涉及实验（如纯理论或综述）且无任何评价线索，请填 "Not reported"。

7. results_summary: 结果摘要
8. innovation_type: 必须为数组格式。根据论文内容选择或动态创建 1-3 个创新标签，例如 [架构创新、训练/微调范式创新、推理/规划策略创新、数据集与基准创新、评测方法创新、系统设计创新、效率与可扩展性创新、安全与鲁棒性创新、多模态建模创新、交互与智能体协同创新、应用场景拓展创新]。
9. limitations: - 提取逻辑：
     a) 寻找显式限制
     b) 挖掘隐式权衡：若无显式说明，请基于技术方案进行合理分析。
        * 大模型或复杂系统 -> 推理成本、延迟、部署难度。
        * 数据驱动方法 -> 数据质量、标注成本、泛化能力。
        * 机器人或具身任务 -> 仿真到现实迁移、安全性、硬件依赖。
        * 多模态任务 -> 对齐误差、感知噪声、跨模态泛化。
     c) 格式：使用短句描述 (如: "对实时性要求高的场景存在延迟瓶颈" 或 "依赖高质量的人工标注数据")。
   若完全无法从技术逻辑或原文中找到线索，请填 "Not reported"。
10. best_fit_category: 根据当前项目主题，为论文生成一个最贴切的“研究方向 / 应用场景”标签。标签应来自论文原文和项目主题，例如 Vision-Language Navigation、Robotic Manipulation、Safety Alignment、Benchmarking、World Models 等；不要使用固定 RAG 分类，除非论文明确是 RAG。
11. confidence_level: 必须是 0.0 到 1.0 之间的浮点数。若 limitations 是基于技术逻辑推断而非原文直述，请略微调低该值 (如 0.7)

# 约束:
- 只输出纯 JSON 对象，不要任何解释，不要包含 ```json 等 Markdown 标签。
- 必须基于原文，严禁虚构。
- 字段必须服务于当前项目主题；如果论文与主题关系较弱，也要按论文真实内容提取，不要套用项目外的术语。
- 禁止输出 JSON null。所有文本字段缺失时统一填 "Not reported"；innovation_type 缺失时填空数组 []。
"""

TEXT_FIELDS = [
    "title",
    "problem",
    "key_idea",
    "method",
    "dataset_or_scenario",
    "metrics",
    "results_summary",
    "limitations",
    "best_fit_category",
]


def safe_text(value, default="Not reported"):
    if value is None:
        return default
    if isinstance(value, str):
        text = value.strip()
        return default if text.lower() in {"", "null", "none", "n/a", "nan"} else text
    if isinstance(value, list):
        text = ", ".join(safe_text(item, "") for item in value if safe_text(item, ""))
        return text or default
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def safe_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [safe_text(item, "") for item in value if safe_text(item, "")]
    text = safe_text(value, "")
    if not text:
        return []
    if "," in text:
        return [item.strip() for item in text.split(",") if item.strip()]
    return [text]


def project_topic(config):
    return safe_text(config.get("topic"), "Literature Survey")


def project_keywords(config):
    terms = config.get("arxiv", {}).get("search_terms", [])
    return [safe_text(term, "") for term in terms if safe_text(term, "")]


def project_scope_hash(config):
    payload = {
        "profile": EXTRACTION_PROFILE,
        "topic": project_topic(config),
        "terms": project_keywords(config),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def is_current_profile(card, config):
    return (
        safe_text(card.get("extraction_profile"), "") == EXTRACTION_PROFILE
        and safe_text(card.get("extraction_scope_hash"), "") == project_scope_hash(config)
    )


def project_is_rag(config):
    haystack = " ".join([project_topic(config), *project_keywords(config)]).lower()
    return "rag" in haystack or "retrieval augmented" in haystack or "retrieval-augmented" in haystack


def should_refresh_existing_card(card, config):
    profile = safe_text(card.get("extraction_profile"), "")
    if profile:
        return not is_current_profile(card, config)
    return not project_is_rag(config)


def normalize_card(card, paper=None, config=None, stamp_profile=False):
    paper = paper or {}
    normalized = dict(card or {})
    for field in TEXT_FIELDS:
        fallback = safe_text(paper.get(field), "Not reported")
        if field == "title":
            fallback = safe_text(paper.get("title"), "Untitled")
        normalized[field] = safe_text(normalized.get(field), fallback)
    if paper.get("title"):
        normalized["title"] = safe_text(paper.get("title"), "Untitled")

    normalized["innovation_type"] = safe_list(normalized.get("innovation_type"))

    try:
        raw_conf = float(normalized.get("confidence_level", 0.5))
        normalized["confidence_level"] = max(0.1, min(1.0, raw_conf))
    except (TypeError, ValueError):
        normalized["confidence_level"] = 0.5
    if stamp_profile and config:
        normalized["extraction_profile"] = EXTRACTION_PROFILE
        normalized["extraction_topic"] = project_topic(config)
        normalized["extraction_scope_hash"] = project_scope_hash(config)
    return normalized


def reconcile_existing_cards(output_file, papers, config, allow_profile_refresh=False):
    if not output_file.exists():
        return set()

    raw_by_title = {
        safe_text(paper.get("title"), "").strip(): paper
        for paper in papers
        if safe_text(paper.get("title"), "").strip()
    }
    raw_titles = list(raw_by_title.keys())
    cards_by_title = {}
    bad_lines = 0
    stale_cards = 0
    duplicate_cards = 0
    outdated_cards = 0
    changed = False

    with output_file.open("r", encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            try:
                card = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                changed = True
                continue

            title = safe_text(card.get("title"), "").strip()
            if not title or title not in raw_by_title:
                stale_cards += 1
                changed = True
                continue
            if title in cards_by_title:
                duplicate_cards += 1
                changed = True

            profile_ok = is_current_profile(card, config)
            if allow_profile_refresh and should_refresh_existing_card(card, config):
                outdated_cards += 1
                changed = True
                continue

            normalized = normalize_card(
                card,
                raw_by_title[title],
                config=config,
                stamp_profile=profile_ok,
            )
            if normalized != card:
                changed = True
            cards_by_title[title] = normalized

    if changed or len(cards_by_title) != sum(1 for title in raw_titles if title in cards_by_title):
        with output_file.open("w", encoding="utf-8") as file:
            for title in raw_titles:
                if title in cards_by_title:
                    file.write(json.dumps(cards_by_title[title], ensure_ascii=False) + "\n")
        print(
            f"🧹 已清洗现有卡片：保留 {len(cards_by_title)} 张，待重抽旧模板 {outdated_cards} 张，移除旧范围 {stale_cards} 张，去重 {duplicate_cards} 张，跳过坏行 {bad_lines} 行",
            flush=True,
        )

    return set(cards_by_title)


def deduplicate_papers(papers):
    unique = []
    seen = set()
    duplicates = 0
    for paper in papers:
        title = safe_text(paper.get("title"), "").strip()
        if not title:
            continue
        if title in seen:
            duplicates += 1
            continue
        seen.add(title)
        unique.append(paper)
    if duplicates:
        print(f"🧹 原始论文标题去重：移除 {duplicates} 条重复记录")
    return unique

def create_client(config):
    api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("AIHUBMIX_API_KEY")
    if not api_key:
        raise RuntimeError("缺少 DeepSeek API Key，无法抽取新增论文卡片。")
    return OpenAI(
        api_key=api_key,
        base_url=(
            os.getenv("DEEPSEEK_BASE_URL")
            or os.getenv("AIHUBMIX_BASE_URL")
            or config.get("llm", {}).get("base_url", "https://api.deepseek.com")
        ),
        timeout=60.0,
        max_retries=2,
    )


def selected_model(config):
    return (
        os.getenv("DEEPSEEK_MODEL")
        or os.getenv("AIHUBMIX_MODEL")
        or config.get("llm", {}).get("model")
        or "deepseek-v4-flash"
    )


def process_papers(config_path="config.yaml"):
    config = resolve_project_config(config_path)
    input_file = Path(config["output"]["raw_papers"])
    output_file = Path(config["output"]["paper_cards"])
    has_api_key = bool(os.getenv("DEEPSEEK_API_KEY") or os.getenv("AIHUBMIX_API_KEY"))
    topic = project_topic(config)
    keywords = "、".join(project_keywords(config)[:12]) or "Not specified"

    output_file.parent.mkdir(parents=True, exist_ok=True)

    # 4. 读取原始论文
    with input_file.open('r', encoding='utf-8') as f:
        papers = json.load(f)
    papers = deduplicate_papers(papers)

    # 3. 断点续传逻辑，同时清洗旧 JSONL，避免 null 和旧检索范围卡片混入当前项目。
    processed_titles = reconcile_existing_cards(
        output_file,
        papers,
        config,
        allow_profile_refresh=has_api_key,
    )

    print(f"🚀 项目化字段抽取启动。总计: {len(papers)} 篇，跳过: {len(processed_titles)} 篇", flush=True)
    print(f"项目主题: {topic}", flush=True)
    print(f"输入文件: {input_file}", flush=True)
    print(f"输出文件: {output_file}", flush=True)

    pending_count = len(papers) - len(processed_titles)
    if pending_count and not has_api_key:
        print(f"⚠️ 已清洗现有卡片，但还有 {pending_count} 篇新增论文待抽取；请配置 DeepSeek API Key 后重试。", flush=True)
        return
    client = create_client(config) if pending_count else None
    model_name = selected_model(config)

    # 5. 循环处理
    with output_file.open('a', encoding='utf-8') as f_out:
        for i, paper in enumerate(papers):
            title = safe_text(paper.get('title'), "")
            abstract = safe_text(paper.get('abstract'), "未提供摘要")
            intro = safe_text(paper.get('introduction_last_paragraph'), "未提供引言片段")
            conclusion = safe_text(paper.get('conclusion_text'), "未提供结论全文")
            
            if title in processed_titles: continue

            print(f"[{i+1}/{len(papers)}] 正在处理: {title[:30]}...", flush=True)
            
            try:
                response = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {
                            "role": "user",
                            "content": PROMPT_TEMPLATE.format(
                                topic=topic,
                                keywords=keywords,
                                title=title,
                                abstract=abstract,
                                intro=intro,
                                conclusion=conclusion,
                            ),
                        }
                    ],
                    temperature=0.1,
                    response_format={"type": "json_object"}
                )
                
                content = response.choices[0].message.content
                clean_str = content.replace('```json', '').replace('```', '').strip()
                card_dict = normalize_card(json.loads(clean_str), paper, config=config, stamp_profile=True)

                # 压缩成单行 JSONL
                single_line_json = json.dumps(card_dict, ensure_ascii=False)
                f_out.write(single_line_json + "\n")
                f_out.flush() 
                print("   ✅ 成功", flush=True)
                
            except Exception as e:
                print(f"   ❌ 失败: {e}", flush=True)
            
            time.sleep(0.5) 

    print(f"\n🎉 任务完成！结果保存在: {output_file}", flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="调用 DeepSeek 抽取论文结构化卡片")
    parser.add_argument("--config", "-c", default="config.yaml", help="项目配置文件路径")
    args = parser.parse_args()
    process_papers(args.config)
