"""
文献抓取模块 v2
- 多关键词搜索 arXiv API
- 按分类 + 时间范围过滤
- 基于 arxiv_id 去重
- **增量更新**：按周回看窗口自动追加新论文，合并去重，不覆盖已有数据
- **HTML 内容增强**：抓取 arXiv HTML 版本，提取 Introduction 末尾段落 & Conclusion
- 支持 HTTP 代理（校园网/VPN 用户）
- 支持 Mock 模式（离线生成模拟数据，方便测试流水线）
- 保存为 papers_raw.json

用法:
    python fetch_arxiv.py                     # 首次全量抓取
    python fetch_arxiv.py --incremental        # 增量抓取（只拉最近 N 天新论文，合并到已有数据）
    python fetch_arxiv.py --incremental --weeks 2  # 增量抓取最近 2 周
    python fetch_arxiv.py --enrich             # 全量抓取 + HTML 内容增强
    python fetch_arxiv.py --incremental --enrich  # 增量抓取 + HTML 增强
    python fetch_arxiv.py --mock               # Mock 模式（离线测试用）
    python fetch_arxiv.py --dry-run            # 预览模式，不保存
    python fetch_arxiv.py --proxy 127.0.0.1:7890  # 使用代理
    python fetch_arxiv.py --summary            # 抓取后打印论文摘要列表
"""

import argparse
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import arxiv
import yaml
from tqdm import tqdm

from utils import (
    RateLimiter,
    content_hash,
    dedup_by_key,
    extract_html_sections,
    fetch_url_with_retry,
    get_arxiv_html_url,
    load_json,
    merge_papers,
    retry_with_backoff,
    save_json,
    setup_logger,
)
from project_workspace import resolve_project_config

# ============================================================
# 配置加载
# ============================================================

def load_config(config_path: str = "config.yaml") -> dict:
    """加载 YAML 配置文件"""
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ============================================================
# 搜索词构建
# ============================================================

def build_query(search_terms: list, categories: Optional[list] = None) -> str:
    """根据关键词和分类构建 arXiv API 搜索语句

    arXiv API 查询语法：
      - cat:cs.CL         按分类过滤
      - abs:"keyword"     按摘要搜索
      - AND / OR          布尔逻辑

    示例输出:
      (abs:"retrieval augmented generation" OR ti:"retrieval augmented generation")
      AND (cat:cs.CL OR cat:cs.IR)
    """
    term_clauses = []
    for term in search_terms:
        term_clauses.append(f'(abs:"{term}" OR ti:"{term}")')

    query = "(" + " OR ".join(term_clauses) + ")"

    if categories:
        cat_clauses = [f"cat:{cat}" for cat in categories]
        query += " AND (" + " OR ".join(cat_clauses) + ")"

    return query


# ============================================================
# 日期过滤
# ============================================================

def is_within_years(published: datetime, years_back: int) -> bool:
    """判断论文是否在最近 N 年内发表"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=years_back * 365)
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published >= cutoff


def is_within_days(published: datetime, days_back: int) -> bool:
    """判断论文是否在最近 N 天内发表"""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_back)
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published >= cutoff


# ============================================================
# 代理设置
# ============================================================

def setup_proxy(config: dict, logger=None):
    """为 arxiv 库和 requests 设置 HTTP/HTTPS 代理"""
    proxy_cfg = config.get("proxy", {})
    http_proxy = proxy_cfg.get("http", "")
    https_proxy = proxy_cfg.get("https", "")

    if http_proxy or https_proxy:
        if http_proxy:
            os.environ["HTTP_PROXY"] = http_proxy
        if https_proxy:
            os.environ["HTTPS_PROXY"] = https_proxy

        if logger:
            logger.info("已设置代理: HTTP=%s, HTTPS=%s",
                        http_proxy or "(未设置)", https_proxy or "(未设置)")
        return True
    return False


# ============================================================
# Mock 数据生成（离线测试用）
# ============================================================

# 模拟 RAG 领域论文标题池
_MOCK_TITLES = [
    "RAGFormer: Retrieval-Augmented Generation with Transformer-based Dual Encoders for Open-Domain QA",
    "Improving Dense Passage Retrieval with Contrastive Learning and Hard Negative Mining",
    "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection",
    "A Comprehensive Survey of Retrieval-Augmented Generation: Architectures, Training, and Applications",
    "REALM: Retrieval-Augmented Language Model Pre-Training for Knowledge-Intensive Tasks",
    "Atlas: Few-shot Learning with Retrieval Augmented Language Models",
    "KNN-LM: Generalization through Memorization via Nearest Neighbor Language Models",
    "RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval",
    "Dense Hierarchical Retrieval for Open-Domain Question Answering",
    "REPLUG: Retrieval-Augmented Black-Box Language Models",
    "RA-DIT: Retrieval-Augmented Dual Instruction Tuning",
    "In-Context Retrieval-Augmented Language Models without Training",
    "Active Retrieval Augmented Generation with Iterative Query Reformulation",
    "FLARE: Active Retrieval Augmented Generation for Long-Form Knowledge Tasks",
    "Generate rather than Retrieve: Large Language Models are Strong Context Generators",
    "Dense Passage Retrieval for Open-Domain Question Answering",
    "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
    "FiD: Leveraging Passage Retrieval with Fusion-in-Decoder for Open-Domain QA",
    "SAIL: Search-Augmented Instruction Learning with LLMs",
    "CRAG: Comprehensive RAG Benchmark for Evaluating Retrieval-Augmented Generation Systems",
    "ARES: Automated Evaluation Framework for Retrieval-Augmented Generation Systems",
    "RAGAS: Automated Evaluation of Retrieval Augmented Generation",
    "MultiHop-RAG: Benchmarking Retrieval-Augmented Generation for Multi-Hop Queries",
    "Adaptive Retrieval-Augmented Generation via Dynamic Query Expansion",
    "HyDE: Hypothetical Document Embeddings for Dense Retrieval without Training Data",
    "BGE: C-pack and M3-Embedding for Multi-Lingual, Multi-Functionality Retrieval",
    "ColBERTv2: Effective and Efficient Retrieval via Lightweight Late Interaction",
    "SPLADE v2: Sparse Lexical and Expansion Model for First-stage Ranking",
    "E5: Text Embeddings by Weakly-Supervised Multi-Task Pre-training",
    "GritLM: Generative Representational Instruction Tuning for Unified Embedding and Generation",
]

_MOCK_PROBLEMS = [
    "Large language models suffer from knowledge cutoff and factual hallucination when answering knowledge-intensive queries.",
    "Existing retrieval-augmented methods lack mechanisms to verify the relevance and faithfulness of retrieved passages.",
    "Current dense retrieval models exhibit limited generalization to out-of-domain queries and diverse retrieval scenarios.",
    "There is no standardized evaluation framework for systematically measuring RAG system performance across dimensions.",
    "Single-round retrieval often fails to capture the multi-faceted information need of complex reasoning tasks.",
]

_MOCK_METHODS = [
    "Dual-encoder architecture with late interaction and contrastive pre-training on mined query-passage pairs.",
    "Iterative retrieve-then-generate pipeline with self-critique mechanism to filter irrelevant passages.",
    "Tree-structured hierarchical retrieval with recursive summarization at each internal node.",
    "Instruction-tuned retriever with synthetic query generation and hard negative mining strategies.",
    "Multi-vector representations with token-level late interaction for efficient maximum inner product search.",
    "Fusion-in-Decoder architecture that processes all retrieved passages jointly in the encoder.",
]

_MOCK_DATASETS = [
    "Natural Questions (NQ), TriviaQA, MS MARCO, HotpotQA",
    "KILT benchmark, Wizard of Wikipedia, FEVER fact verification",
    "MuSiQue, StrategyQA, 2WikiMultihopQA, Bamboogle",
    "Custom curated datasets: PubMedQA, BioASQ, SciFact",
    "BEIR benchmark suite across 18 diverse retrieval tasks",
]

_MOCK_METRICS_GROUPS = [
    ["Exact Match (EM)", "F1 score", "Fidelity"],
    ["Recall@K", "MRR", "NDCG@10"],
    ["BLEU", "ROUGE-L", "BERTScore"],
    ["Faithfulness", "Answer Relevance", "Context Precision"],
    ["Latency (ms)", "Memory (GB)", "Throughput (qps)"],
]

_MOCK_AUTHORS = [
    ["Patrick Lewis", "Ethan Perez", "Aleksandra Piktus"],
    ["Akari Asai", "Sewon Min", "Zexuan Zhong"],
    ["Ofer Meshi", "Kelvin Guu", "Kenton Lee"],
    ["Yunfan Gao", "Yutao Zhu", "Zhicheng Dou"],
    ["Vladimir Karpukhin", "Barlas Oguz", "Sewon Min"],
    ["Ori Ram", "Yoav Levine", "Itay Dalmedigos"],
    ["Weijia Shi", "Sewon Min", "Michihiro Yasunaga"],
    ["Zhuyun Dai", "Vincent Y. Zhao", "Jamie Callan"],
    ["Liang Wang", "Nan Yang", "Furu Wei"],
    ["Shitao Xiao", "Zheng Liu", "Peitian Zhang"],
]

# 用于 Mock HTML 内容增强的模拟 Introduction/Conclusion
_MOCK_INTRO_LAST_PARAGRAPHS = [
    "In summary, our main contributions are threefold: (1) We propose a novel dual-encoder "
    "architecture that jointly optimizes retrieval and generation through a shared contrastive "
    "objective. (2) We introduce an adaptive hard negative mining strategy that significantly "
    "improves retrieval precision on out-of-domain queries. (3) Through extensive experiments "
    "on five benchmark datasets, we demonstrate that our approach achieves state-of-the-art "
    "performance, outperforming the strongest baseline by 8.3% on average across all metrics. "
    "The remainder of this paper is organized as follows: Section 2 reviews related work, "
    "Section 3 describes our proposed method, Section 4 presents experimental results, and "
    "Section 5 concludes with a discussion of limitations and future directions.",

    "To address these challenges, we present a framework that integrates iterative retrieval "
    "with self-critique mechanisms, enabling the model to verify the relevance of retrieved "
    "passages before generating responses. Our approach differs from prior work in three key "
    "aspects: first, it dynamically decides when retrieval is necessary rather than retrieving "
    "for every query; second, it employs a lightweight verifier module that filters irrelevant "
    "passages without requiring additional training; and third, it supports multi-turn retrieval "
    "for complex reasoning chains. We evaluate our method on a comprehensive suite of knowledge-"
    "intensive tasks and discuss the implications for real-world deployment.",

    "The key insight of this work is that retrieval quality is more important than retrieval "
    "quantity. While previous approaches typically retrieve 10-20 passages per query, we show "
    "that carefully selected top-3 passages, combined with a faithfulness-aware generation "
    "decoder, can achieve comparable or better results. Our contributions include: (i) a novel "
    "retrieval scoring function that accounts for both semantic relevance and factual consistency, "
    "(ii) an efficient passage re-ranking algorithm with sub-linear complexity, and (iii) the "
    "first systematic study of the retrieval-quality-to-generation-faithfulness relationship.",
]

_MOCK_CONCLUSIONS = [
    "In this paper, we proposed a novel approach to retrieval-augmented generation that addresses "
    "the fundamental challenge of retrieval-quality-to-generation-faithfulness alignment. Our "
    "experiments on Natural Questions, TriviaQA, and MS MARCO demonstrate consistent improvements "
    "over existing methods, with an average gain of 5.2% in exact match and 3.8% in F1 score.\n\n"
    "Despite these promising results, our approach has several limitations. First, the current "
    "implementation relies on a fixed number of retrieved passages (k=10), which may be suboptimal "
    "for queries requiring multi-hop reasoning. Second, the faithfulness verifier module was "
    "trained on English Wikipedia data and may not generalize well to other domains or languages. "
    "Third, the end-to-end system introduces approximately 200ms of additional latency compared "
    "to non-augmented generation, which may be problematic for real-time applications.\n\n"
    "For future work, we plan to explore dynamic k-selection strategies that adaptively determine "
    "the number of passages to retrieve based on query complexity. We also intend to investigate "
    "cross-lingual transfer of the faithfulness verification component, and to develop model "
    "compression techniques to reduce inference latency. Furthermore, extending our framework to "
    "support multimodal retrieval (text + images + tables) is an exciting direction.",

    "This work introduced a comprehensive framework for evaluating retrieval-augmented generation "
    "systems across multiple dimensions: faithfulness, answer relevance, context precision, and "
    "retrieval quality. Our benchmark, consisting of 8,000 carefully curated test instances "
    "spanning 12 domains, reveals that current RAG systems exhibit significant variance across "
    "these dimensions, with no single system dominating all metrics.\n\n"
    "The main limitations of our study are: (1) the benchmark focuses exclusively on English-"
    "language content, limiting its applicability to multilingual scenarios; (2) the evaluation "
    "metrics rely on automated scoring using GPT-4 as a judge, which introduces potential biases "
    "and may not fully capture human preferences; (3) the test instances are drawn from existing "
    "datasets and may not represent the full diversity of real-world user queries.\n\n"
    "Future work should extend the benchmark to cover more languages and modalities, develop "
    "human-evaluation protocols that complement automated metrics, and investigate the correlation "
    "between individual metric scores and downstream task performance. We release all code, data, "
    "and evaluation prompts to facilitate further research in this area.",

    "We demonstrated that hierarchical tree-structured retrieval significantly outperforms flat "
    "retrieval for multi-hop and compositional queries. Our RAPTOR framework achieves an average "
    "improvement of 12.7% over the best flat retrieval baseline across three multi-hop QA "
    "benchmarks, while maintaining comparable latency through efficient index structures.\n\n"
    "Several important limitations remain. The tree construction process requires an initial "
    "full-corpus summarization pass, which is computationally expensive for large document "
    "collections (>1M documents). Additionally, the current tree structure is static and does "
    "not adapt to query patterns—performance degrades when the query distribution shifts over "
    "time. Finally, our evaluation focused on question answering; the effectiveness of "
    "hierarchical retrieval for other generation tasks (summarization, dialogue) is unexplored.\n\n"
    "In future work, we aim to develop incremental tree update algorithms that can efficiently "
    "incorporate new documents without full re-indexing. We also plan to investigate query-aware "
    "tree traversal strategies and extend the framework to support cross-document reasoning "
    "for tasks such as systematic review generation and legal document analysis.",
]


def generate_mock_papers(count: int = 25) -> list[dict]:
    """生成模拟论文数据（对应 config 中的 mock.paper_count）

    模拟数据覆盖 RAG 领域的多个子方向：
    - 检索方法 (dense retrieval, sparse retrieval, hybrid)
    - 增强策略 (iterative, adaptive, active, self-reflective)
    - 评估框架 (benchmarks, metrics, analysis)
    - 训练范式 (pre-training, instruction tuning, RLHF)
    - 应用场景 (QA, fact-checking, dialogue, code generation)

    所有数据均为算法生成的虚构数据，不会与真实论文重复。
    """
    random.seed(42)
    now = datetime.now(timezone.utc)

    papers = []
    for i in range(count):
        # 模拟近 2 年的论文分布
        days_ago = random.randint(1, 730)
        pub_date = now - timedelta(days=days_ago)

        # 根据标题确定子类别
        title_idx = i % len(_MOCK_TITLES)
        if i >= len(_MOCK_TITLES):
            title = f"RAG-{i:03d}: A Novel Approach to Retrieval-Augmented Generation for "
            title += random.choice([
                "Multi-hop Reasoning", "Low-Resource Languages",
                "Code Generation", "Scientific Discovery",
                "Conversational AI", "Fact Verification",
                "Long-Form Generation", "Domain Adaptation",
            ])
        else:
            title = _MOCK_TITLES[title_idx]

        paper = {
            "arxiv_id": f"240{random.randint(1,9):01d}.{random.randint(10000,99999):05d}",
            "title": title,
            "abstract": _generate_mock_abstract(title),
            "authors": random.choice(_MOCK_AUTHORS),
            "published": pub_date.isoformat(),
            "updated": (pub_date + timedelta(days=random.randint(0, 30))).isoformat(),
            "categories": random.sample(
                ["cs.CL", "cs.IR", "cs.AI", "cs.LG"],
                k=random.randint(1, 3)
            ),
            "primary_category": random.choice(["cs.CL", "cs.IR", "cs.AI"]),
            "pdf_url": f"https://arxiv.org/pdf/{2400000 + i:07d}",
            "comment": "",
            "journal_ref": "",
            "doi": f"10.48550/arXiv.{2400000 + i:07d}",
            # Mock HTML 内容增强字段（模拟 AI 可以更好分类的数据）
            "introduction_last_paragraph": random.choice(_MOCK_INTRO_LAST_PARAGRAPHS),
            "conclusion_text": random.choice(_MOCK_CONCLUSIONS),
            "has_html_version": True,
        }
        papers.append(paper)

    return papers


def _generate_mock_abstract(title: str) -> str:
    """为模拟论文生成贴近真实的摘要"""
    templates = [
        (
            "Retrieval-Augmented Generation (RAG) has emerged as a promising paradigm "
            "for addressing the knowledge limitations of large language models (LLMs). "
            "In this paper, we propose a novel approach that {method}. "
            "We conduct extensive experiments on {dataset}, demonstrating that our method "
            "achieves state-of-the-art performance with an improvement of {gain}% over the "
            "strongest baseline. Our analysis further reveals that {insight}. "
            "We release our code and models at https://github.com/rag-project."
        ),
        (
            "Despite the success of retrieval-augmented generation, existing methods face "
            "challenges in {challenge}. This work introduces {title}, a framework that "
            "integrates {method} with large language models through a novel training paradigm. "
            "Experimental results on {dataset} show consistent gains across {n_metrics} "
            "evaluation metrics compared to previous approaches. We also provide ablation "
            "studies analyzing the contribution of each component."
        ),
        (
            "We present a systematic study of retrieval-augmented generation systems, "
            "focusing on the interplay between retrieval quality and generation faithfulness. "
            "Our key contribution is {contribution}, which addresses the fundamental "
            "limitation of current RAG pipelines. Through experiments on {dataset} and "
            "{dataset2}, we demonstrate {result}. We identify several failure modes "
            "and provide recommendations for future research directions."
        ),
    ]

    template = random.choice(templates)
    title_short = title[:60]

    return template.format(
        method=random.choice(_MOCK_METHODS),
        dataset=random.choice(_MOCK_DATASETS),
        gain=round(random.uniform(1.5, 15.0), 1),
        insight=random.choice([
            "the quality of retrieved passages is more important than quantity",
            "multi-step retrieval significantly reduces hallucination rates",
            "instruction-tuned retrievers generalize better to unseen query types",
            "adaptive retrieval strategies can reduce computational overhead by 40%",
            "combining sparse and dense retrieval yields complementary benefits",
        ]),
        challenge=random.choice([
            "retrieving relevant passages for complex multi-hop queries",
            "ensuring the faithfulness of generated content to retrieved evidence",
            "balancing retrieval quality with inference latency",
            "adapting to domain shifts between retrieval and generation training data",
        ]),
        title=title_short,
        n_metrics=random.choice([3, 5, 7]),
        contribution=random.choice([
            "a novel training objective that jointly optimizes retrieval and generation",
            "an adaptive retrieval mechanism that decides when and what to retrieve",
            "a hierarchical index structure for efficient multi-granularity retrieval",
            "an evaluation protocol for measuring factual consistency in RAG outputs",
        ]),
        dataset2=random.choice(_MOCK_DATASETS),
        result=random.choice([
            "that our method reduces hallucination by 37% while improving answer recall",
            f"a {round(random.uniform(2, 10), 1)}% improvement in exact match over the previous SOTA",
            "that retrieval quality correlates strongly with generation faithfulness (r=0.83)",
            "that our approach requires 60% fewer retrieved passages for comparable performance",
        ]),
    )


# ============================================================
# arXiv API 搜索
# ============================================================

@retry_with_backoff(
    max_retries=3,
    base_delay=2.0,
    backoff_factor=2.0,
    exceptions=(Exception,),
)
def search_arxiv_batch(
    query: str,
    max_results: int,
    sort_by: arxiv.SortCriterion = arxiv.SortCriterion.SubmittedDate,
    sort_order: arxiv.SortOrder = arxiv.SortOrder.Descending,
) -> list[dict]:
    """执行一次 arXiv 搜索，返回原始论文字典列表

    Args:
        query: arXiv API 查询字符串
        max_results: 本次搜索最大返回数
        sort_by: 排序方式（Relevance / SubmittedDate / LastUpdatedDate）
        sort_order: 升序/降序（默认按提交日期降序 —— 最新优先）

    Returns:
        [{"arxiv_id": ..., "title": ..., "abstract": ..., ...}, ...]
    """
    client = arxiv.Client(page_size=min(max_results, 100))

    search = arxiv.Search(
        query=query,
        max_results=max_results,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    papers = []
    for result in client.results(search):
        papers.append({
            "arxiv_id": result.entry_id.split("/")[-1],
            "title": result.title.strip(),
            "abstract": result.summary.strip().replace("\n", " "),
            "authors": [author.name for author in result.authors],
            "published": result.published.isoformat(),
            "updated": result.updated.isoformat(),
            "categories": list(result.categories),
            "primary_category": result.primary_category,
            "pdf_url": result.pdf_url,
            "comment": getattr(result, "comment", ""),
            "journal_ref": getattr(result, "journal_ref", ""),
            "doi": getattr(result, "doi", ""),
            # HTML 内容字段（后续由 enrich_papers_with_html 填充）
            "introduction_last_paragraph": None,
            "conclusion_text": None,
            "has_html_version": False,
        })

    return papers


# ============================================================
# HTML 内容增强（Introduction / Conclusion 提取）
# ============================================================

def enrich_papers_with_html(
    papers: list[dict],
    html_config: dict,
    logger=None,
) -> dict:
    """为论文列表中的每篇论文抓取 arXiv HTML 版本，提取 Introduction 末尾和 Conclusion。

    这是解决 AI 分析数据质量问题的关键步骤：
    - 摘要通常只写"做了什么"不写"不足之处"
    - Introduction 末尾段通常列出本文贡献（contributions）
    - Conclusion 通常包含 Limitations 和 Future Work
    - 这些信息让 AI 能更准确地分类论文和对 limitations 做判断

    Args:
        papers: 论文列表（会被原地修改，增加 introduction_last_paragraph / conclusion_text 字段）
        html_config: config["html_fetch"] 配置节
        logger: 日志记录器

    Returns:
        {"fetched": N, "failed": N, "skipped": N, "enriched": N}
    """
    max_papers = html_config.get("max_papers_per_run", 30)
    timeout = html_config.get("timeout", 15)
    delay = html_config.get("request_delay", 2.0)
    new_only = html_config.get("new_papers_only", True)

    # 确定需要处理的论文范围
    papers_to_process = []
    for p in papers:
        # 如果已有 HTML 数据，跳过
        if p.get("introduction_last_paragraph") or p.get("conclusion_text"):
            continue
        # 如果只处理新论文（无 HTML 标记的），跳过已有 has_html_version 标记的
        if new_only and p.get("has_html_version") is not None and not p.get("has_html_version"):
            continue
        papers_to_process.append(p)

    # 限制数量
    if len(papers_to_process) > max_papers:
        if logger:
            logger.info("HTML 增强：待处理 %d 篇 → 限制为 %d 篇",
                       len(papers_to_process), max_papers)
        papers_to_process = papers_to_process[:max_papers]

    stats = {"fetched": 0, "failed": 0, "skipped": 0, "enriched": 0}
    total = len(papers_to_process)

    if total == 0:
        if logger:
            logger.info("HTML 增强：无需处理的论文")
        return stats

    if logger:
        logger.info("HTML 增强：开始处理 %d 篇论文...", total)

    rate_limiter = RateLimiter(min_interval=delay)

    for paper in tqdm(papers_to_process, desc="HTML 增强", unit="篇"):
        arxiv_id = paper.get("arxiv_id", "")
        if not arxiv_id:
            stats["skipped"] += 1
            continue

        url = get_arxiv_html_url(arxiv_id)
        rate_limiter.wait()

        try:
            html_text = fetch_url_with_retry(url, timeout=timeout)
            sections = extract_html_sections(html_text, arxiv_id=arxiv_id, logger=logger)

            if sections["introduction_last_paragraph"]:
                paper["introduction_last_paragraph"] = sections["introduction_last_paragraph"]
            if sections["conclusion_text"]:
                paper["conclusion_text"] = sections["conclusion_text"]
            paper["has_html_version"] = sections["has_html_version"]

            if sections["introduction_last_paragraph"] or sections["conclusion_text"]:
                stats["enriched"] += 1
            stats["fetched"] += 1

        except Exception as e:
            paper["has_html_version"] = False
            stats["failed"] += 1
            if logger:
                logger.debug("HTML 抓取失败 %s: %s", arxiv_id, str(e)[:80])

    if logger:
        logger.info(
            "HTML 增强完成: %d 篇抓取, %d 篇成功提取, %d 篇失败, %d 篇跳过",
            stats["fetched"], stats["enriched"], stats["failed"], stats["skipped"]
        )

    return stats


# ============================================================
# 主抓取逻辑
# ============================================================

def fetch_papers(
    config: dict,
    incremental: bool = False,
    dry_run: bool = False,
    use_mock: bool = False,
    enrich_html: bool = False,
    lookback_days: Optional[int] = None,
    logger=None,
) -> list[dict]:
    """主抓取函数

    Args:
        config: 配置字典
        incremental: 是否增量模式（只抓最近 N 天，合并到已有数据）
        dry_run: 预览模式（不保存，仅打印）
        use_mock: 是否使用 Mock 数据（离线测试）
        enrich_html: 是否启用 HTML 内容增强
        lookback_days: 增量模式回看天数（覆盖 config 中的值）
        logger: 日志记录器

    Returns:
        去重后的论文列表（增量模式下包含已有论文）
    """
    # --- Mock 模式：生成模拟数据 ---
    if use_mock:
        mock_cfg = config.get("mock", {})
        paper_count = mock_cfg.get("paper_count", 25)
        incr_cfg = config.get("incremental", {})
        output_path = config["output"]["raw_papers"]
        auto_merge = incr_cfg.get("auto_merge", True)

        if logger:
            logger.info("=" * 60)
            logger.info("Mock 模式：生成 %d 篇模拟论文（离线测试）", paper_count)
            logger.info("=" * 60)

        new_papers = generate_mock_papers(paper_count)

        # 增量模式：合并到已有数据
        if incremental and auto_merge:
            existing_papers = load_json(output_path, default=[])
            if logger:
                logger.info("增量模式：已加载 %d 篇已有论文", len(existing_papers))
            papers, added, skipped = merge_papers(
                existing_papers, new_papers,
                dedup_key="arxiv_id", logger=logger,
            )
        else:
            papers = new_papers

        if not dry_run:
            save_json(papers, output_path, logger)

            if incremental:
                last_fetch_file = incr_cfg.get("last_fetch_file", "data/.last_fetch")
                Path(last_fetch_file).parent.mkdir(parents=True, exist_ok=True)
                with open(last_fetch_file, "w", encoding="utf-8") as f:
                    f.write(datetime.now(timezone.utc).isoformat())
                if logger:
                    logger.info("已更新抓取时间戳: %s", last_fetch_file)

        return papers

    # --- 真实抓取模式 ---
    arxiv_cfg = config["arxiv"]
    incr_cfg = config.get("incremental", {})

    # 确定回看天数
    if lookback_days is None:
        lookback_days = incr_cfg.get("lookback_days", 7)

    # 设置代理
    setup_proxy(config, logger)

    # --- 增量模式：加载已有论文 ---
    existing_papers = []
    existing_ids = set()
    output_path = config["output"]["raw_papers"]
    auto_merge = incr_cfg.get("auto_merge", True)

    if incremental and auto_merge:
        existing_papers = load_json(output_path, default=[])
        existing_ids = {p.get("arxiv_id") for p in existing_papers if p.get("arxiv_id")}
        if logger:
            logger.info("增量模式：已加载 %d 篇已有论文", len(existing_papers))
            logger.info("回看窗口：最近 %d 天", lookback_days)

    # --- 构建查询 ---
    query = build_query(
        arxiv_cfg["search_terms"],
        arxiv_cfg.get("categories", []),
    )
    if logger:
        logger.info("搜索查询: %s", query)
        if incremental:
            logger.info("时间范围: 最近 %d 天（增量）", lookback_days)
        else:
            logger.info("时间范围: 最近 %d 年（全量）", arxiv_cfg["years_back"])

    # --- 多轮抓取 ---
    rate_limiter = RateLimiter(min_interval=arxiv_cfg.get("request_delay", 4.0))
    all_new_papers = []
    batch_size = int(arxiv_cfg.get("batch_size", 80) or 80)
    target_papers = int(arxiv_cfg.get("target_papers", 120) or 120)
    if incremental and lookback_days and lookback_days >= 365:
        batch_size = max(batch_size, min(target_papers, 160))
    years_back = arxiv_cfg["years_back"]

    # 搜索策略
    if incremental:
        # 增量模式：优先按最新提交日期排序
        search_rounds = [
            {
                "name": "按最新提交日期（增量窗口）",
                "sort_by": arxiv.SortCriterion.SubmittedDate,
                "max_results": batch_size,
            },
            {
                "name": "按相关性排序（补充）",
                "sort_by": arxiv.SortCriterion.Relevance,
                "max_results": batch_size,
            },
        ]
    else:
        # 全量模式：相关性和最新日期兼顾
        search_rounds = [
            {
                "name": "按相关性排序（覆盖更广时间范围）",
                "sort_by": arxiv.SortCriterion.Relevance,
                "max_results": batch_size,
            },
            {
                "name": "按最新提交日期排序（补全最新论文）",
                "sort_by": arxiv.SortCriterion.SubmittedDate,
                "max_results": batch_size,
            },
        ]

    for round_idx, round_cfg in enumerate(search_rounds):
        rate_limiter.wait()

        if logger:
            logger.info("第 %d 轮：%s，请求 %d 篇",
                        round_idx + 1, round_cfg["name"], round_cfg["max_results"])

        try:
            batch = search_arxiv_batch(
                query=query,
                max_results=round_cfg["max_results"],
                sort_by=round_cfg["sort_by"],
                sort_order=arxiv.SortOrder.Descending,
            )
        except Exception as e:
            if logger:
                logger.error("第 %d 轮抓取失败: %s", round_idx + 1, str(e)[:150])
            if round_idx == 0:
                print(f"\n{'='*60}")
                print("  网络连接失败，无法访问 arXiv API。")
                print("  建议: python fetch_arxiv.py --mock  (离线测试)")
                print(f"{'='*60}")
            continue

        valid_count = 0
        for paper in batch:
            pub_date = datetime.fromisoformat(paper["published"])

            if incremental:
                # 增量模式：只保留最近 N 天且不在已有集合中的论文
                if not is_within_days(pub_date, lookback_days):
                    continue
                if paper["arxiv_id"] in existing_ids:
                    continue
            else:
                # 全量模式：按年份过滤
                if not is_within_years(pub_date, years_back):
                    continue

            all_new_papers.append(paper)
            valid_count += 1

        if logger:
            logger.info("  返回 %d 篇，过滤后保留 %d 篇（累计新增 %d 篇）",
                        len(batch), valid_count, len(all_new_papers))

        # 如果已经达到项目目标数量，提前停止。
        if len(dedup_by_key(all_new_papers, "arxiv_id")) >= target_papers:
            break

    # --- 内部去重 ---
    new_papers = dedup_by_key(all_new_papers, "arxiv_id")
    if logger:
        logger.info("新抓取论文内部去重: %d → %d 篇",
                    len(all_new_papers), len(new_papers))
    if len(new_papers) > target_papers:
        if logger:
            logger.info("按项目目标篇数截断: %d → %d 篇", len(new_papers), target_papers)
        new_papers = new_papers[:target_papers]

    # --- HTML 内容增强（在合并前对新论文做）---
    if enrich_html and new_papers:
        html_config = config.get("html_fetch", {})
        if html_config.get("enabled", False) or enrich_html:
            # 命令行 --enrich 覆盖配置文件设置
            enrich_papers_with_html(new_papers, html_config, logger)

    # --- 增量模式：合并到已有数据 ---
    if incremental and auto_merge:
        papers, added, skipped = merge_papers(
            existing_papers, new_papers,
            dedup_key="arxiv_id", logger=logger,
        )
    else:
        papers = new_papers
        if logger:
            logger.info("全量模式：共 %d 篇论文", len(papers))

    # --- 保存 ---
    if not dry_run:
        save_json(papers, output_path, logger)

        # 更新时间戳
        if incremental:
            last_fetch_file = incr_cfg.get("last_fetch_file", "data/.last_fetch")
            Path(last_fetch_file).parent.mkdir(parents=True, exist_ok=True)
            with open(last_fetch_file, "w", encoding="utf-8") as f:
                f.write(datetime.now(timezone.utc).isoformat())
            if logger:
                logger.info("已更新抓取时间戳: %s", last_fetch_file)

    return papers


# ============================================================
# 论文内容增强（命令行单独调用：对已有 papers_raw.json 补充 HTML 数据）
# ============================================================

def enrich_existing_papers(config: dict, logger=None) -> dict:
    """对已有的 papers_raw.json 中缺少 HTML 内容的论文进行补充抓取。

    用法: python fetch_arxiv.py --enrich-existing
    """
    output_path = config["output"]["raw_papers"]
    html_config = config.get("html_fetch", {})

    papers = load_json(output_path, default=[])
    if not papers:
        if logger:
            logger.warning("未找到已有论文数据: %s", output_path)
        return {"fetched": 0, "failed": 0, "skipped": 0, "enriched": 0}

    if logger:
        logger.info("对已有 %d 篇论文进行 HTML 内容增强...", len(papers))

    stats = enrich_papers_with_html(papers, html_config, logger)

    if stats["enriched"] > 0:
        save_json(papers, output_path, logger)
        if logger:
            logger.info("已更新 %s（%d 篇论文增加了 HTML 内容）",
                       output_path, stats["enriched"])

    return stats


# ============================================================
# CLI 入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="AI 辅助文献综述系统 —— 文献抓取模块 v2"
    )
    parser.add_argument(
        "--incremental", "-i", action="store_true",
        help="增量模式：抓取最近 N 天新论文，合并到已有数据（不覆盖）"
    )
    parser.add_argument(
        "--weeks", "-w", type=int, default=None,
        help="增量模式回看周数（例如 --weeks 2 表示最近 2 周，覆盖 config 中的 lookback_days）"
    )
    parser.add_argument(
        "--enrich", "-e", action="store_true",
        help="启用 HTML 内容增强：抓取 arXiv HTML 版本，提取 Introduction/Conclusion"
    )
    parser.add_argument(
        "--enrich-existing", action="store_true",
        help="仅对已有的 papers_raw.json 补充 HTML 内容（不抓取新论文）"
    )
    parser.add_argument(
        "--mock", "-m", action="store_true",
        help="Mock 模式：生成模拟论文数据（离线测试用，不联网）"
    )
    parser.add_argument(
        "--dry-run", "-n", action="store_true",
        help="预览模式：不保存文件，仅打印结果"
    )
    parser.add_argument(
        "--config", "-c", default="config.yaml",
        help="配置文件路径（默认 config.yaml）"
    )
    parser.add_argument(
        "--summary", "-s", action="store_true",
        help="抓取后打印论文摘要列表"
    )
    parser.add_argument(
        "--proxy", "-p",
        help="HTTP/HTTPS 代理地址，例如: 127.0.0.1:7890"
    )
    args = parser.parse_args()

    # 加载配置。项目配置中的相对路径以 project.yaml 所在目录为准。
    config = resolve_project_config(args.config)

    # 命令行 --proxy 覆盖配置文件中的代理设置
    if args.proxy:
        config.setdefault("proxy", {})
        config["proxy"]["http"] = f"http://{args.proxy}"
        config["proxy"]["https"] = f"http://{args.proxy}"

    # 计算回看天数
    lookback_days = None
    if args.weeks:
        lookback_days = args.weeks * 7

    # 初始化日志
    log_dir = config["output"].get("log_dir", "logs")
    logger = setup_logger(log_dir=log_dir)

    logger.info("=" * 60)
    logger.info("文献抓取模块 v2 启动")
    logger.info("选题: %s", config["topic"])
    logger.info("=" * 60)

    # Mock 模式优先
    use_mock = args.mock or config.get("mock", {}).get("enabled", False)

    # --enrich-existing 模式：只补充 HTML 不抓新论文
    if args.enrich_existing:
        logger.info("模式: 仅 HTML 内容增强（不抓取新论文）")
        stats = enrich_existing_papers(config, logger)
        print(f"\nHTML 增强统计: {stats}")
        return 0

    # 执行抓取
    papers = fetch_papers(
        config=config,
        incremental=args.incremental,
        dry_run=args.dry_run,
        use_mock=use_mock,
        enrich_html=args.enrich,
        lookback_days=lookback_days,
        logger=logger,
    )

    # 打印摘要
    if args.summary and papers:
        print("\n" + "=" * 70)
        print(f"抓取结果概览（共 {len(papers)} 篇）")
        print("=" * 70)
        for i, paper in enumerate(papers, 1):
            pub_date = paper["published"][:10]
            has_html = " [HTML+]" if paper.get("introduction_last_paragraph") else ""
            print(f"\n[{i}] {paper['title']}")
            print(f"    日期: {pub_date} | 分类: {', '.join(paper['categories'][:3])}{has_html}")
            abstract = paper["abstract"][:200].replace("\n", " ")
            print(f"    摘要: {abstract}...")
            if paper.get("introduction_last_paragraph"):
                intro = paper["introduction_last_paragraph"][:150]
                print(f"    Introduction: {intro}...")
            if paper.get("conclusion_text"):
                concl = paper["conclusion_text"][:150]
                print(f"    Conclusion: {concl}...")

    # 输出统计
    logger.info("=" * 60)
    logger.info("抓取完成！模式: %s", "Mock 模拟" if use_mock else "真实 API")
    logger.info("总论文数: %d", len(papers))
    if papers:
        # HTML 增强统计
        enriched_count = sum(1 for p in papers if p.get("introduction_last_paragraph"))
        logger.info("含 Introduction 数据: %d 篇", enriched_count)
        enriched_conc = sum(1 for p in papers if p.get("conclusion_text"))
        logger.info("含 Conclusion 数据: %d 篇", enriched_conc)

        # 按分类统计
        cat_counts = {}
        for p in papers:
            for c in (p.get("categories") or []):
                cat_counts[c] = cat_counts.get(c, 0) + 1
        top_cats = sorted(cat_counts.items(), key=lambda x: -x[1])[:5]
        if top_cats:
            logger.info("Top-5 分类分布: %s",
                       ", ".join(f"{c}({n})" for c, n in top_cats))

        # 按月份统计
        month_counts = {}
        for p in papers:
            pub = p.get("published", "")
            if pub:
                month = pub[:7]
                month_counts[month] = month_counts.get(month, 0) + 1
        if month_counts:
            logger.info("论文时间跨度: %s ~ %s",
                       min(month_counts.keys()), max(month_counts.keys()))
            logger.info("每月平均论文数: %.1f 篇",
                       len(papers) / max(len(month_counts), 1))

    return 0


if __name__ == "__main__":
    sys.exit(main())
