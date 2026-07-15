#!/usr/bin/env python3
"""
从 CrossRef 拉取期刊文章并保存为与现有流水线兼容的 papers_raw.json 结构。

用法示例:
  .\.venv\Scripts\python.exe fetch_crossref.py --journal "Nature" --rows 50 --out data/papers_raw_crossref.json

说明：CrossRef API 不需要密钥，按期刊名或 ISSN 拉取条目并做最小字段映射。
"""

import argparse
import json
import time
from datetime import datetime
from html import unescape
import requests


def fetch_journal(issn=None, journal=None, rows=100, cursor=None):
    if issn:
        url = f"https://api.crossref.org/journals/{issn}/works?rows={rows}"
    else:
        q = requests.utils.quote(journal)
        url = f"https://api.crossref.org/works?query.container-title={q}&rows={rows}"
    if cursor:
        url += f"&cursor={cursor}"
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.json()


def to_paper(item):
    title = (item.get('title') or [''])[0]
    abstract = item.get('abstract') or ''
    # CrossRef may return HTML-like abstracts; unescape for safety
    abstract = unescape(abstract)
    doi = item.get('DOI', '')
    pub = item.get('issued', {}).get('date-parts', [[None]])[0]
    year = pub[0] if pub and pub[0] else None
    authors = []
    for a in item.get('author', []):
        given = a.get('given', '') or ''
        fam = a.get('family', '') or ''
        name = (given + ' ' + fam).strip()
        if not name:
            name = a.get('name') or ''
        if name:
            authors.append(name)

    return {
        'title': title,
        'abstract': abstract,
        'doi': doi,
        'year': year,
        'authors': authors,
        'source': 'crossref',
        'url': item.get('URL', ''),
        'subjects': item.get('subject', []),
        'fetched_at': datetime.utcnow().isoformat() + 'Z'
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--issn', help='目标期刊 ISSN')
    p.add_argument('--journal', help='期刊名（container-title）')
    p.add_argument('--rows', type=int, default=100)
    p.add_argument('--out', default='data/papers_raw_crossref.json')
    args = p.parse_args()

    if not args.issn and not args.journal:
        print('请提供 --issn 或 --journal')
        return

    print('Fetching from CrossRef...', flush=True)
    data = fetch_journal(issn=args.issn, journal=args.journal, rows=args.rows)
    items = data.get('message', {}).get('items', [])
    papers = [to_paper(it) for it in items]

    # Save as JSON array (compatible with轻量的 papers_raw 格式)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(papers, f, ensure_ascii=False, indent=2)

    print(f'Saved {len(papers)} papers to {args.out}', flush=True)


if __name__ == '__main__':
    main()
