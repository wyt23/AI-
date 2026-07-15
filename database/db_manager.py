import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_workspace import resolve_project_config

def init_db(db_path):
    """初始化数据库并创建数据表"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 创建 papers 表，包含 LLM 提取的核心字段，title 设为 UNIQUE 防止重复插入
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS papers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT UNIQUE,
            problem TEXT,
            key_idea TEXT,
            method TEXT,
            dataset_or_scenario TEXT,
            metrics TEXT,
            results_summary TEXT,
            innovation_type TEXT,
            limitations TEXT,
            best_fit_category TEXT,
            confidence_level REAL,
            extraction_profile TEXT,
            extraction_topic TEXT,
            extraction_scope_hash TEXT
        )
    ''')
    cursor.execute("PRAGMA table_info(papers)")
    existing_columns = {row[1] for row in cursor.fetchall()}
    for column in ["extraction_profile", "extraction_topic", "extraction_scope_hash"]:
        if column not in existing_columns:
            cursor.execute(f"ALTER TABLE papers ADD COLUMN {column} TEXT")
    conn.commit()
    return conn

def normalize_text(value):
    """SQLite text columns need scalars; stringify nested extracted fields."""
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def normalize_confidence(value):
    try:
        return float(value or 0.5)
    except (TypeError, ValueError):
        return 0.5

def load_data_to_db(config_path="config.yaml"):
    """读取 JSONL 文件并装载进 SQLite"""
    config = resolve_project_config(config_path)
    db_path = config["output"].get("db_path", "database/papers.db")
    jsonl_path = config["output"].get("paper_cards", "data/paper_cards.jsonl")
    db_dir = os.path.dirname(db_path) or "."
    if not os.path.exists(db_dir):
        os.makedirs(db_dir)

    if not os.path.exists(jsonl_path):
        print(f"⚠️ 未找到数据文件: {jsonl_path}，请确认上游流水线已成功执行。")
        return

    conn = init_db(db_path)
    cursor = conn.cursor()
    success_count = 0

    print("⏳ 开始将 JSONL 数据装载至 SQLite 数据库...")
    with open(jsonl_path, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.strip(): 
                continue
            try:
                card = json.loads(line)
                
                # 处理可能为列表的字段 (比如 innovation_type)
                innovation = card.get('innovation_type', [])
                if isinstance(innovation, list):
                    innovation = ", ".join(innovation)

                # 使用 REPLACE INTO 确保同一篇论文不会被重复插入
                cursor.execute('''
                    REPLACE INTO papers
                    (title, problem, key_idea, method, dataset_or_scenario, metrics, results_summary, innovation_type, limitations, best_fit_category, confidence_level, extraction_profile, extraction_topic, extraction_scope_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    normalize_text(card.get('title')),
                    normalize_text(card.get('problem')),
                    normalize_text(card.get('key_idea')),
                    normalize_text(card.get('method')),
                    normalize_text(card.get('dataset_or_scenario')),
                    normalize_text(card.get('metrics')),
                    normalize_text(card.get('results_summary')),
                    normalize_text(innovation),
                    normalize_text(card.get('limitations')),
                    normalize_text(card.get('best_fit_category')),
                    normalize_confidence(card.get('confidence_level', 0.5)),
                    normalize_text(card.get('extraction_profile')),
                    normalize_text(card.get('extraction_topic')),
                    normalize_text(card.get('extraction_scope_hash'))
                ))
                success_count += 1
            except Exception as e:
                print(f"❌ 插入失败: {e}")

    conn.commit()
    conn.close()
    print(f"✅ 成功将 {success_count} 条记录装载进数据库 ({db_path})！")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="将论文 JSONL 卡片装载进 SQLite")
    parser.add_argument("--config", "-c", default="config.yaml", help="项目配置文件路径")
    args = parser.parse_args()
    load_data_to_db(args.config)
