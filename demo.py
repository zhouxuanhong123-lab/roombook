"""Add three synthetic bookings for today through the running backend."""
import os
from datetime import date

import httpx
from dotenv import load_dotenv

load_dotenv()


def main():
    url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/") + "/bookings"
    examples = [("A101", "Python 学习小组", 540, 600), ("A101", "课程讨论", 600, 660),
                ("B201", "毕业设计交流", 840, 930)]
    with httpx.Client(timeout=20) as client:
        for room, title, start, end in examples:
            reply = client.post(url, json=dict(room=room, title=title, day=str(date.today()),
                                               start=start, end=end))
            if reply.status_code == 409:
                print(room, "时段已被占用")
            else:
                reply.raise_for_status()
                print(room, title, "已添加")


if __name__ == "__main__":
    main()

