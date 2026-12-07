import os
from datetime import date, time

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
st.set_page_config(page_title="RoomBook · Classroom Booking", layout="centered")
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
        st.error(detail if isinstance(detail, str) else f"Request failed (HTTP {exc.response.status_code}). Check your input.")
    except httpx.RequestError:
        st.error("The booking service is unavailable. Please refresh the page shortly.")
    return None


def minutes(value):
    return value.hour * 60 + value.minute


def clock(value):
    return f"{value // 60:02}:{value % 60:02}"


st.title("Classroom Booking")
selected = st.date_input("Schedule date", date.today())
with st.form("reserve"):
    st.subheader("New booking")
    title = st.text_input("Activity name", max_chars=80)
    room = st.selectbox("Room", rooms)
    left, right = st.columns(2)
    start = left.time_input("Start time", time(9))
    end = right.time_input("End time", time(10))
    if st.form_submit_button("Book for selected date", type="primary"):
        payload = dict(day=str(selected), title=title, room=room, start=minutes(start), end=minutes(end))
        if request("POST", "/bookings", json=payload):
            st.success("Booking confirmed.")

st.subheader("Daily schedule")
rows = request("GET", "/bookings", params={"day": str(selected)})
if rows:
    st.table([{"Room": r["room"], "Activity": r["title"], "Time slot": clock(r["start"]) + "–" + clock(r["end"])} for r in rows])
    st.subheader("Booked minutes by room")
    totals = {room: 0 for room in rooms}
    for r in rows:
        totals[r["room"]] += r["end"] - r["start"]
    st.bar_chart([{"Room": k, "Minutes": v} for k, v in totals.items()], x="Room", y="Minutes")
elif rows == []:
    st.info("No bookings for the selected date.")

