import os
from datetime import date, time

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
st.set_page_config(page_title="RoomBook · 教室预约", layout="centered")
base = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
rooms = ["A101", "A102", "B201"]


def request(method, path, **kwargs):
    try:
        response = httpx.request(method, base + path, timeout=20, **kwargs)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail")
        except ValueError:
            detail = None
        st.error(detail if isinstance(detail, str) else f"请求失败（{exc.response.status_code}），请检查输入。")
    except httpx.RequestError:
        st.error("暂时连不上预约服务，请稍后刷新。")
    return None


def minutes(value):
    return value.hour * 60 + value.minute


def clock(value):
    return f"{value // 60:02}:{value % 60:02}"


st.title("教室预约")
selected = st.date_input("查看日期", date.today())
with st.form("reserve"):
    st.subheader("新增预约")
    title = st.text_input("活动名称", max_chars=80)
    room = st.selectbox("教室", rooms)
    left, right = st.columns(2)
    start = left.time_input("开始", time(9))
    end = right.time_input("结束", time(10))
    if st.form_submit_button("预约所选日期", type="primary"):
        payload = dict(day=str(selected), title=title, room=room, start=minutes(start), end=minutes(end))
        if request("POST", "/bookings", json=payload):
            st.success("预约成功。")

st.subheader("当日安排")
rows = request("GET", "/bookings", params={"day": str(selected)})
if rows:
    st.table([{"教室": r["room"], "活动": r["title"], "时段": clock(r["start"]) + "–" + clock(r["end"])} for r in rows])
    st.subheader("各教室已预约分钟数")
    totals = {room: 0 for room in rooms}
    for r in rows:
        totals[r["room"]] += r["end"] - r["start"]
    st.bar_chart([{"教室": k, "分钟": v} for k, v in totals.items()], x="教室", y="分钟")
elif rows == []:
    st.info("所选日期暂无预约。")

