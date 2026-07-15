import json
import os
import pandas as pd
from collections import Counter

def evaluate_quality(file_path):
    if not os.path.exists(file_path):
        print("❌ 找不到文件，请先运行 generate_cards.py")
        return

    data = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                data.append(json.loads(line.strip()))
            except: continue
    
    if not data: return

    df = pd.DataFrame(data)
    total = len(df)
    
    print(f"\n📊 --- LLM 提取深度质量报告 ---")
    print(f"有效样本量: {total}")

    # 1. 字段缺失率分析
    print("\n[1. 字段缺失率]")
    important_cols = ['title', 'problem', 'key_idea', 'method', 'innovation_type', 'best_fit_category', 'confidence_level']
    for col in df.columns:
        null_count = df[col].apply(lambda x: 1 if x is None or str(x).lower() in ['null', 'none', 'not mentioned'] else 0).sum()
        print(f" - {col:20}: {(null_count/total)*100:.1f}%")

    # 2. 领域分布 (Top 5)
    print("\n[2. 领域分布 (Top 5)]")
    if 'best_fit_category' in df.columns:
        print(df['best_fit_category'].value_counts().head(5))

    # 3. 置信度诊断
    print("\n[3. 置信度诊断]")
    if 'confidence_level' in df.columns:
        conf_series = pd.to_numeric(df['confidence_level'], errors='coerce')
        negative_count = (conf_series < 0).sum()
        avg_conf = conf_series[conf_series >= 0].mean()
        
        print(f" - 异常负值 (-1) 数量: {negative_count} (应为 0)")
        print(f" - 有效平均置信度: {avg_conf:.2f}")

    # 4. 长度校验
    print("\n[4. 字段长度校验 (平均字数)]")
    for col in ['problem', 'key_idea', 'method']:
        if col in df.columns:
            avg_len = df[col].astype(str).str.len().mean()
            print(f" - {col:20}: {avg_len:.1f}")

    print("\n" + "="*35)

if __name__ == "__main__":
    evaluate_quality('data/paper_cards.jsonl')
