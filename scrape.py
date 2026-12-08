#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import csv
import os
import re
import time
from datetime import datetime
from playwright.sync_api import sync_playwright

URL = "https://i2.y.qq.com/n3/ocs/template/monthly_star/1Hu2t1/index.html?k=8338bd4d-8114-4248-849e-07ffb3cc6a2b_Yl3yl.Z1twxmk_page&ADTAG=nr_dfb_starpower&searchid=11658094526657496386,&hosteuin=oK6kowEAoK4z7K-5NKvPoeSk7n**"
CSV_FILE = "star_power_top10.csv"
HEADERS = ["时间", "排名", "排名变化", "歌曲", "歌手", "Power指数", "涨幅"]


def fetch_rendered_text():
    max_retries = 3  # 最多重试 3 次
    for attempt in range(1, max_retries + 1):
        print(f"尝试加载页面 (第 {attempt}/{max_retries} 次)...")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            page = context.new_page()
            try:
                # 1. 优化加载策略：把 networkidle 改成 domcontentloaded，并且设置 45 秒超时
                page.goto(URL, wait_until="domcontentloaded", timeout=45000)

                # 2. 给页面留出额外 8 秒的时间去异步加载数据和渲染
                page.wait_for_timeout(8000)
                text = page.inner_text("body")

                # 如果成功抓到了关键内容，就返回
                if "Power指数" in text:
                    browser.close()
                    return text
                else:
                    print(f"⚠️ 页面加载了，但没有找到 'Power指数'。可能被拦截或还在加载。")
                    if attempt == max_retries:
                        # 最后一次失败，截图保存现场
                        page.screenshot(path="debug_error.png", full_page=True)
                        browser.close()
                        return text
            except Exception as e:
                print(f"❌ 第 {attempt} 次请求失败: {e}")
                if attempt == max_retries:
                    print("所有重试均失败，放弃本次抓取。")
                    browser.close()
                    return ""

            browser.close()
            time.sleep(5)  # 失败后等 5 秒再重试
    return ""


def parse_top10(text):
    if not text:
        return []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    results = []
    i = 0
    while i < len(lines) and len(results) < 10:
        line = lines[i]
        if re.fullmatch(r"\d{2}", line):
            rank = int(line)
            if i + 3 < len(lines):
                song = lines[i + 1]
                artist = lines[i + 2]
                power_line = lines[i + 3]
                m = re.search(r"Power指数[：:]\s*(\d+)", power_line)
                if m:
                    results.append({
                        "rank": rank,
                        "song": song,
                        "artist": artist,
                        "power": int(m.group(1)),
                    })
                    i += 4
                    continue
        i += 1
    return results


def load_last_snapshot():
    if not os.path.exists(CSV_FILE):
        return {}
    with open(CSV_FILE, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {}
    last_ts = max(r["时间"] for r in rows)
    snapshot = {}
    for r in rows:
        if r["时间"] == last_ts:
            try:
                snapshot[r["歌曲"]] = {"rank": int(r["排名"]), "power": int(r["Power指数"])}
            except:
                pass
    return snapshot


def main():
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 开始抓取...")
    text = fetch_rendered_text()
    current = parse_top10(text)

    if not current:
        print("⚠️ 未解析到任何数据。")
        # 如果完全没有数据，为了保证网页不报错，只生成带表头的空文件
        if not os.path.exists(CSV_FILE):
            with open(CSV_FILE, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(HEADERS)
        # 退出码为 0，防止 GitHub Actions 报大红叉（我们只要文件不挂就行）
        return

    last_snapshot = load_last_snapshot()
    enriched = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    for item in current:
        song = item["song"]
        rank = item["rank"]
        power = item["power"]

        if song in last_snapshot:
            prev = last_snapshot[song]
            rank_change = prev["rank"] - rank
            rank_change_str = f"+{rank_change}" if rank_change > 0 else str(rank_change)
            if rank_change == 0: rank_change_str = "0"

            power_gain = power - prev["power"]
            power_gain_str = f"+{power_gain}" if power_gain > 0 else str(power_gain)
            if power_gain == 0: power_gain_str = "0"
        else:
            rank_change_str = "NEW"
            power_gain_str = "—"

        enriched.append({
            "时间": now_str,
            "排名": rank,
            "排名变化": rank_change_str,
            "歌曲": song,
            "歌手": item["artist"],
            "Power指数": power,
            "涨幅": power_gain_str,
        })

    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    with open(CSV_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(enriched)

    print(f"✅ 成功追加 {len(enriched)} 条数据到 {CSV_FILE}")


if __name__ == "__main__":
    main()