#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Star Power 整点爬取脚本
依赖：pip install playwright
首次运行前执行：playwright install chromium
"""

import csv
import os
import re
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

# ========== 配置 ==========
URL = "https://i2.y.qq.com/n3/ocs/template/monthly_star/1Hu2t1/index.html?k=8338bd4d-8114-4248-849e-07ffb3cc6a2b_Yl3yl.Z1twxmk_page&ADTAG=nr_dfb_starpower&searchid=11658094526657496386,&hosteuin=oK6kowEAoK4z7K-5NKvPoeSk7n**"
CSV_FILE = "star_power_top10.csv"
HEADERS = ["时间", "排名", "排名变化", "歌曲", "歌手", "Power指数", "涨幅"]

# ========== 页面抓取与解析 ==========
def fetch_rendered_text():
    """用 Playwright 打开页面，等待渲染完成后返回 body 文本"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        page.goto(URL, wait_until="networkidle", timeout=60000)
        # 额外等待，确保榜单渲染完成
        page.wait_for_timeout(5000)
        text = page.inner_text("body")
        browser.close()
        return text


def parse_top10(text):
    """
    从渲染后的文本中解析 Top10。
    页面文本形态大致为：
    01
    致亲爱的自己
    梓渝
    Power指数：1530935
    ...
    返回: [{"rank":1, "song":"...", "artist":"...", "power":1530935}, ...]
    """
    # 按行清理，去掉空行
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    results = []

    i = 0
    while i < len(lines) and len(results) < 10:
        line = lines[i]
        # 匹配两位排名行，如 "01"、"02"
        if re.fullmatch(r"\d{2}", line):
            rank = int(line)
            # 接下来三行：歌曲名、歌手名、Power指数
            if i + 3 < len(lines):
                song = lines[i + 1]
                artist = lines[i + 2]
                power_line = lines[i + 3]

                # 匹配 "Power指数：1530935"（兼容全角/半角冒号及空格）
                m = re.search(r"Power指数[：:]\s*(\d+)", power_line)
                if m:
                    power = int(m.group(1))
                    results.append({
                        "rank": rank,
                        "song": song,
                        "artist": artist,
                        "power": power,
                    })
                    i += 4
                    continue
        i += 1

    return results


# ========== 历史数据读取与对比 ==========
def load_last_snapshot():
    """读取 CSV 中最近一次的时间戳和该次的所有行"""
    if not os.path.exists(CSV_FILE):
        return None, {}

    with open(CSV_FILE, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        return None, {}

    last_ts = max(r["时间"] for r in rows)
    snapshot = {}
    for r in rows:
        if r["时间"] == last_ts:
            try:
                snapshot[r["歌曲"]] = {
                    "rank": int(r["排名"]),
                    "power": int(r["Power指数"]),
                }
            except (ValueError, KeyError):
                pass
    return last_ts, snapshot


def compute_changes(current, last_snapshot):
    """
    为当前 Top10 补充排名变化和涨幅。
    - 排名变化 = 上次排名 - 本次排名（正数表示上升，负数表示下降，新进榜为 "NEW"）
    - 涨幅 = 本次 Power - 上次 Power（新进榜为 "—"）
    """
    enriched = []
    for item in current:
        song = item["song"]
        rank = item["rank"]
        power = item["power"]

        if song in last_snapshot:
            prev = last_snapshot[song]
            rank_change = prev["rank"] - rank  # 上升为正
            rank_change_str = f"+{rank_change}" if rank_change > 0 else str(rank_change)
            if rank_change == 0:
                rank_change_str = "0"

            power_gain = power - prev["power"]
            power_gain_str = f"+{power_gain}" if power_gain > 0 else str(power_gain)
            if power_gain == 0:
                power_gain_str = "0"
        else:
            rank_change_str = "NEW"
            power_gain_str = "—"

        enriched.append({
            "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "排名": rank,
            "排名变化": rank_change_str,
            "歌曲": song,
            "歌手": item["artist"],
            "Power指数": power,
            "涨幅": power_gain_str,
        })
    return enriched


def append_to_csv(rows):
    """追加写入 CSV，文件不存在时先写表头"""
    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)


# ========== 主流程 ==========
def main():
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 开始抓取...")

    text = fetch_rendered_text()
    current = parse_top10(text)

    if not current:
        print("未解析到任何数据，请检查页面结构或选择器。")
        # 可保存文本用于调试
        with open("debug_page.txt", "w", encoding="utf-8") as f:
            f.write(text)
        print("已保存渲染后文本到 debug_page.txt，请查看。")
        return

    _, last_snapshot = load_last_snapshot()
    enriched = compute_changes(current, last_snapshot)
    append_to_csv(enriched)

    print(f"已写入 {len(enriched)} 条记录到 {CSV_FILE}")
    # 打印简表方便确认
    for row in enriched:
        print(f"  {row['排名']:2d}  {row['排名变化']:>4}  {row['歌曲'][:20]:20}  {row['Power指数']:>10}  {row['涨幅']}")


if __name__ == "__main__":
    main()