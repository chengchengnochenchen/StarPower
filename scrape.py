#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import csv
import os
import re
import time
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

URL = "https://i2.y.qq.com/n3/ocs/template/monthly_star/1Hu2t1/index.html?k=8338bd4d-8114-4248-849e-07ffb3cc6a2b_Yl3yl.Z1twxmk_page&ADTAG=nr_dfb_starpower&searchid=11658094526657496386,&hosteuin=oK6kowEAoK4z7K-5NKvPoeSk7n**"
CSV_FILE = "star_power_top10.csv"
HEADERS = ["时间", "排名", "排名变化", "歌曲", "歌手", "Power指数", "涨幅"]
BEIJING_TZ = timezone(timedelta(hours=8))

def fetch_rendered_data():
    """
    利用 Playwright 拦截浏览器发出的真实请求，直接截获接口返回的 JSON 数据。
    这样可以绕过签名验证，速度极快。
    """
    max_retries = 3
    for attempt in range(1, max_retries + 1):
        print(f"尝试加载页面 (第 {attempt}/{max_retries} 次)...")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 800}
            )
            # 拦截无用资源，加速页面加载
            context.route("**/*", lambda route: route.abort() if route.request.resource_type in ["image", "media", "font"] else route.continue_())

            page = context.new_page()
            
            # 核心：设置一个拦截器，等待包含 "GetTrackInfo" 的响应
            try:
                with page.expect_response(lambda response: "GetTrackInfo" in response.url and response.status == 200, timeout=15000) as response_info:
                    # 加载页面，使用 domcontentloaded 即可，不需要等完全渲染
                    page.goto(URL, wait_until="domcontentloaded", timeout=30000)

                # 拿到响应对象
                response = response_info.value
                json_data = response.json()

                # 检查数据是否有效
                if json_data.get("code") == 0 and "req_0" in json_data:
                    rank_list = json_data["req_0"]["data"]["rankList"]
                    print("✅ 成功拦截接口数据！")
                    browser.close()
                    return rank_list
                else:
                    print("⚠️ 拦截到了接口，但数据结构不符。")

            except Exception as e:
                print(f"❌ 第 {attempt} 次拦截失败: {e}")
                # 如果超时没拦截到，刷新一下页面再试
                page.wait_for_timeout(2000)

            browser.close()
            time.sleep(3)
    return []

def parse_top10(rank_list):
    if not rank_list:
        return []

    results = []
    for item in rank_list[:10]:
        # 注意：这里只有 songID，没有歌名和歌手，后面需要补全
        results.append({
            "rank": item["rank"],
            "songID": item["songID"],
            "power": item["power"],
        })
    return results

def load_last_snapshot():
    if not os.path.exists(CSV_FILE):
        return {}
    rows = []
    try:
        with open(CSV_FILE, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except UnicodeDecodeError:
        with open(CSV_FILE, encoding="gb18030", errors="ignore") as f:
            rows = list(csv.DictReader(f))
    if not rows:
        return {}
    try:
        last_ts = max(r["时间"] for r in rows if r.get("时间"))
    except Exception:
        return {}
    snapshot = {}
    for r in rows:
        if r.get("时间") == last_ts:
            try:
                # 注意：这里原来存的是歌曲名，现在你的数据里只有 songID，需要你本地做个映射
                # 如果不想做映射，可以继续用之前的 Playwright 解析 DOM 的方式，只是速度慢点。
                # 如果你有 songID 到歌名的映射表，可以在这里用 r["歌曲"] 替换成 songID
                song_id = r.get("歌曲") or "UNKNOWN"
                snapshot[song_id] = {"rank": int(r["排名"]), "power": int(r["Power指数"])}
            except:
                pass
    return snapshot

def main():
    print(f"[{datetime.now(BEIJING_TZ):%Y-%m-%d %H:%M:%S}] 开始抓取...")
    rank_list = fetch_rendered_data()
    current = parse_top10(rank_list)

    if not current:
        print("⚠️ 未解析到任何数据。")
        return

    last_snapshot = load_last_snapshot()
    enriched = []
    now_str = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M")

    for item in current:
        song = item.get("songID", "UNKNOWN")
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
            "歌手": "未知", # 因为接口里没有歌手，只能填未知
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
