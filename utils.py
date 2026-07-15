"""
通用工具模块
- 日志配置（文件 + 控制台）
- 重试装饰器（指数退避）
- 速率限制器
- 文件 I/O 助手
- HTML 抓取与解析（提取 Introduction / Conclusion）
- 论文合并与去重（增量更新用）
"""

import functools
import hashlib
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urljoin

# --- Windows 终端 UTF-8 修补（PyCharm / cmd 均生效）---
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


# ============================================================
# 日志配置
# ============================================================

def setup_logger(name: str = "lit_review", log_dir: str = "logs") -> logging.Logger:
    """配置双通道日志：控制台（INFO）+ 文件（DEBUG）"""
    Path(log_dir).mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    # 避免重复添加 handler
    if logger.handlers:
        return logger

    # 文件 handler —— DEBUG 级别
    fh = logging.FileHandler(
        os.path.join(log_dir, f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
        encoding="utf-8",
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(filename)s:%(lineno)d | %(message)s"
    ))

    # 控制台 handler —— INFO 级别
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter("%(levelname)s | %(message)s"))

    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


# ============================================================
# 重试装饰器（指数退避）
# ============================================================

def retry_with_backoff(
    max_retries: int = 3,
    base_delay: float = 1.0,
    backoff_factor: float = 2.0,
    exceptions: tuple = (Exception,),
    logger: Optional[logging.Logger] = None,
) -> Callable:
    """指数退避重试装饰器

    Args:
        max_retries: 最大重试次数
        base_delay: 基础延迟（秒）
        backoff_factor: 退避因子
        exceptions: 需要重试的异常类型
        logger: 日志记录器

    延迟序列: base_delay, base_delay*factor, base_delay*factor^2, ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries:
                        delay = base_delay * (backoff_factor ** attempt)
                        if logger:
                            logger.warning(
                                "%s 失败 (尝试 %d/%d)，%0.1f 秒后重试: %s",
                                func.__name__, attempt + 1, max_retries, delay, str(e)[:100]
                            )
                        time.sleep(delay)
                    else:
                        if logger:
                            logger.error("%s 已达最大重试次数 %d", func.__name__, max_retries)
            raise last_exception
        return wrapper
    return decorator


# ============================================================
# 速率限制器
# ============================================================

class RateLimiter:
    """简单的速率限制器 —— 确保两次调用间隔至少 min_interval 秒"""

    def __init__(self, min_interval: float = 3.0):
        self.min_interval = min_interval
        self._last_call = 0.0

    def wait(self):
        """等待直到满足最小间隔"""
        elapsed = time.time() - self._last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_call = time.time()


# ============================================================
# 文件 I/O 助手
# ============================================================

def save_json(data: Any, filepath: str, logger: Optional[logging.Logger] = None):
    """保存 JSON 文件，自动创建父目录"""
    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    if logger:
        logger.info("已保存 %s (%d 条记录)", filepath, len(data) if isinstance(data, list) else 1)


def load_json(filepath: str, default: Any = None) -> Any:
    """加载 JSON 文件，文件不存在时返回默认值"""
    if not os.path.exists(filepath):
        return default
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def dedup_by_key(items: list, key: str) -> list:
    """按指定键去重，保留首次出现的顺序。O(n) 时间复杂度"""
    seen = set()
    result = []
    for item in items:
        k = item.get(key)
        if k and k not in seen:
            seen.add(k)
            result.append(item)
    return result


def generate_id(title: str, authors: list) -> str:
    """基于标题 + 第一作者生成短哈希 ID（用于快速比对）"""
    raw = f"{title[:80]}|{authors[0] if authors else 'unknown'}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


# ============================================================
# 论文合并（增量更新核心）
# ============================================================

def merge_papers(
    existing: list[dict],
    new_papers: list[dict],
    dedup_key: str = "arxiv_id",
    logger: Optional[logging.Logger] = None,
) -> tuple[list[dict], int, int]:
    """将新论文合并到已有论文列表中，按指定键去重。

    规则：
    - 已有论文优先保留（不覆盖）
    - 新论文若 arxiv_id 已存在则跳过
    - 新论文追加到列表末尾

    Args:
        existing: 已有论文列表
        new_papers: 新抓取的论文列表
        dedup_key: 去重所用的键
        logger: 日志记录器

    Returns:
        (merged_list, added_count, skipped_count)
    """
    existing_ids = {p.get(dedup_key) for p in existing if p.get(dedup_key)}
    added = 0
    skipped = 0

    for paper in new_papers:
        pid = paper.get(dedup_key)
        if not pid:
            if logger:
                logger.warning("跳过缺少 %s 的论文: %s", dedup_key, paper.get("title", "?")[:60])
            skipped += 1
        elif pid in existing_ids:
            skipped += 1
        else:
            existing.append(paper)
            existing_ids.add(pid)
            added += 1

    if logger:
        logger.info("合并结果: +%d 篇新增, %d 篇跳过（已存在/无效）", added, skipped)

    return existing, added, skipped


def content_hash(text: str) -> str:
    """生成文本内容的短哈希，用于快速比对"""
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:16]


# ============================================================
# URL 抓取（带重试）
# ============================================================

@retry_with_backoff(
    max_retries=3,
    base_delay=2.0,
    backoff_factor=2.0,
    exceptions=(Exception,),
)
def fetch_url_with_retry(
    url: str,
    timeout: int = 30,
    headers: Optional[dict] = None,
) -> str:
    """带指数退避重试的 HTTP GET 请求，返回响应文本。

    Args:
        url: 目标 URL
        timeout: 超时时间（秒）
        headers: 自定义请求头

    Returns:
        响应文本内容

    Raises:
        requests.RequestException: 所有重试耗尽后抛出
    """
    import requests

    default_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
    }
    if headers:
        default_headers.update(headers)

    resp = requests.get(url, timeout=timeout, headers=default_headers)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


# ============================================================
# HTML 章节提取（Introduction / Conclusion）
# ============================================================

def extract_html_sections(
    html_text: str,
    arxiv_id: str = "",
    logger: Optional[logging.Logger] = None,
) -> dict[str, Optional[str]]:
    """从 arXiv HTML 版本中提取 Introduction 末尾段落和 Conclusion 段落。

    arXiv HTML 版常见结构：
    - <section id="S1"> 或 id="intro" → Introduction
    - <section id="S2" ... id="S{n}"> → 中间章节
    - <section id="Sn"> → 最后一章通常是 Conclusion
    - 也可能用 <h2> 或 class 标识

    提取策略（多级回退）：
    1. 优先找 id="introduction" / id="conclusion" 的元素
    2. 其次找包含 "Intro" / "Conclu" 的 section/div id
    3. 再用 LaTeX section 编号模式匹配（\\section{Introduction} 等）
    4. 最后尝试启发式定位：第一个 section → intro, 最后一个 → conclusion

    Args:
        html_text: arXiv HTML 页面全文
        arxiv_id: 论文 ID（用于日志）
        logger: 日志记录器

    Returns:
        {
            "introduction_last_paragraph": str or None,
            "conclusion_text": str or None,
            "has_html_version": bool,
        }
    """
    result = {
        "introduction_last_paragraph": None,
        "conclusion_text": None,
        "has_html_version": True,
    }

    if not html_text or len(html_text) < 500:
        result["has_html_version"] = False
        return result

    try:
        # 尝试用 lxml 或 html.parser 解析
        # lxml 更快更健壮，但 html.parser 是标准库无需安装
        try:
            from lxml import html as lxml_html
            tree = lxml_html.fromstring(html_text)
            use_lxml = True
        except ImportError:
            from html.parser import HTMLParser
            tree = None
            use_lxml = False

        intro_text = None
        conclusion_text = None

        if use_lxml:
            intro_text = _find_section_lxml(tree, ["introduction", "intro", "S1", "sec1"])
            conclusion_text = _find_section_lxml(
                tree, ["conclusion", "conclusions", "concl", "discussion", "summary"]
            )
            # 如果没找到 conclusion，尝试取最后一个 section
            if not conclusion_text:
                conclusion_text = _find_last_section_lxml(tree)

        if not intro_text and not conclusion_text:
            # 回退到正则匹配
            intro_text, conclusion_text = _find_sections_regex(html_text)

        # 提取 Introduction 最后一段
        if intro_text:
            paragraphs = _split_paragraphs(intro_text)
            if paragraphs:
                # 取最后一个非空段落（通常包含"本文贡献"）
                for para in reversed(paragraphs):
                    cleaned = para.strip()
                    if len(cleaned) > 100:  # 跳过太短的
                        result["introduction_last_paragraph"] = cleaned
                        break

        # 提取 Conclusion 全文（保留有意义的内容）
        if conclusion_text:
            paragraphs = _split_paragraphs(conclusion_text)
            meaningful = [p.strip() for p in paragraphs if len(p.strip()) > 50]
            if meaningful:
                result["conclusion_text"] = "\n\n".join(meaningful)
            else:
                result["conclusion_text"] = conclusion_text.strip()[:5000]

        if logger and not intro_text and not conclusion_text:
            logger.debug("HTML 章节提取为空: %s", arxiv_id)

    except Exception as e:
        if logger:
            logger.warning("HTML 解析失败 %s: %s", arxiv_id, str(e)[:100])
        result["has_html_version"] = False

    return result


def _find_section_lxml(tree, candidate_ids: list[str]) -> Optional[str]:
    """用 lxml 按 id 查找章节元素，返回内部文本"""
    # 尝试 id 精确匹配
    for cid in candidate_ids:
        elem = tree.xpath(f'//*[@id="{cid}"]')
        if elem:
            return _extract_text_content(elem[0])

    # 尝试 id 模糊匹配（包含关键词）
    for cid in candidate_ids:
        # XPath contains 不区分大小写需要用 translate
        lower_id = cid.lower()
        xpath = (
            f'//*[contains(translate(@id, "ABCDEFGHIJKLMNOPQRSTUVWXYZ", '
            f'"abcdefghijklmnopqrstuvwxyz"), "{lower_id}")]'
        )
        elems = tree.xpath(xpath)
        for elem in elems:
            # 排除 nav, footer, header 等
            tag = elem.tag.lower() if hasattr(elem, 'tag') else ''
            if tag not in ('nav', 'footer', 'header', 'aside', 'script', 'style'):
                text = _extract_text_content(elem)
                if text:
                    return text

    return None


def _find_last_section_lxml(tree) -> Optional[str]:
    """获取页面上最后一个 section/div 的文本（启发式找 Conclusion）"""
    # 找所有可能的 section 容器
    sections = tree.xpath(
        '//section[@id] | //div[contains(@class, "section")] | '
        '//div[contains(@class, "ltx_section")]'
    )
    if sections:
        # 取最后一个有实质内容的
        for elem in reversed(sections):
            text = _extract_text_content(elem)
            if text and len(text) > 200:
                return text
    return None


def _extract_text_content(elem) -> str:
    """从 lxml 元素中提取纯文本，保留段落结构"""
    # 移除脚本和样式
    try:
        from lxml import html as lxml_html
        for bad in elem.xpath('.//script | .//style | .//nav | .//footer | .//cite'):
            bad.getparent().remove(bad)
    except Exception:
        pass

    text = elem.text_content() if hasattr(elem, 'text_content') else ''
    # 合并多余空白但保留段落分隔
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]{2,}', ' ', text)
    return text.strip()


def _find_sections_regex(html_text: str) -> tuple[Optional[str], Optional[str]]:
    """正则回退方案：匹配 LaTeX section 标记和 HTML 标题。

    扫描模式：
    - HTML: <h2>Introduction</h2> ... <h2>Conclusion</h2>
    - LaTeX: \\section{Introduction} ... \\section{Conclusion}
    - 编号: 1. Introduction ... N. Conclusion
    """
    intro_text = None
    conclusion_text = None

    # 去除 HTML 标签获得纯文本（简单清理）
    clean = re.sub(r'<[^>]+>', ' ', html_text)
    clean = re.sub(r'&[a-z]+;', ' ', clean)
    clean = re.sub(r'\s+', ' ', clean)

    # 匹配 Introduction 章节（多种变体）
    intro_patterns = [
        r'(?:^|\n)\s*(?:1[\.\)]\s*)?Introduction\s*\n(.*?)(?=(?:\n\s*(?:[2-9]|[IVX]+)[\.\)]\s*|\n\s*[A-Z][a-z]+\s*\n))',
        r'\\section\*?\{Introduction\}\s*(.*?)(?=\\section)',
    ]

    conclusion_patterns = [
        r'(?:^|\n)\s*(?:\d+[\.\)]\s*)?(?:Conclusion|Conclusions?(?:\s+and\s+(?:Future\s+)?Work)?|Discussion|Summary)\s*\n(.*?)(?=(?:\n\s*\d+[\.\)]\s*[A-Z]|\n\s*Appendix|\n\s*Acknowledgments|$))',
        r'\\section\*?\{(?:Conclusion|Conclusions|Summary|Discussion)\}\s*(.*?)(?=\\section|\\appendix|\\begin\{thebibliography\}|$)',
    ]

    for pattern in intro_patterns:
        m = re.search(pattern, clean, re.DOTALL | re.IGNORECASE)
        if m:
            intro_text = m.group(1).strip()
            if len(intro_text) > 200:
                break

    for pattern in conclusion_patterns:
        m = re.search(pattern, clean, re.DOTALL | re.IGNORECASE)
        if m:
            conclusion_text = m.group(1).strip()
            if len(conclusion_text) > 100:
                break

    return intro_text, conclusion_text


def _split_paragraphs(text: str) -> list[str]:
    """将文本按段落分割，过滤掉纯数学公式和引用行"""
    # 按空行或显式换行分段
    paragraphs = re.split(r'\n\s*\n', text)
    result = []
    for para in paragraphs:
        para = para.strip()
        # 跳过过短段落
        if len(para) < 30:
            continue
        # 跳过纯公式段落（以 $$ 或 \[ 开头且无英文单词）
        if re.match(r'^[\s\$\$\{\}\[\]\\_^]+$', para):
            continue
        # 跳过纯引用段落
        if re.match(r'^\[[\d,\s\-–—]+\]', para):
            continue
        result.append(para)
    return result


# ============================================================
# ArXiv HTML URL 工具
# ============================================================

def get_arxiv_html_url(arxiv_id: str) -> str:
    """根据 arXiv ID 构造 HTML 版本 URL。

    arXiv HTML 实验性功能：https://arxiv.org/html/{id}
    仅部分论文有 HTML 版本（约 30-40% 的新论文）。
    """
    # 清理版本号后缀（如 2401.12345v2 → 2401.12345）
    clean_id = re.sub(r'v\d+$', '', arxiv_id)
    return f"https://arxiv.org/html/{clean_id}"


def check_html_available(arxiv_id: str, timeout: int = 10) -> bool:
    """快速检查某篇论文是否有 HTML 版本（HEAD 请求）"""
    try:
        import requests
        url = get_arxiv_html_url(arxiv_id)
        resp = requests.head(url, timeout=timeout, allow_redirects=True,
                             headers={"User-Agent": "Mozilla/5.0"})
        return resp.status_code == 200
    except Exception:
        return False
