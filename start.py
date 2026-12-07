"""Launch all three local processes and stop them together with Ctrl+C."""
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from dotenv import load_dotenv


def main():
    os.chdir(Path(__file__).resolve().parent)
    load_dotenv()
    port = os.getenv("BACKEND_PORT", "8000")
    web_port = os.getenv("FRONTEND_PORT", "8501")
    os.environ.setdefault("API_BASE_URL", "http://127.0.0.1:" + port)
    commands = [
        ["uvicorn", "backend.main:app", "--port", port],
        ["streamlit", "run", "frontend/app.py", "--server.address", "127.0.0.1",
         "--server.port", web_port, "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        ["maintenance.controller", "monitor"],
    ]
    children = []
    try:
        for command in commands:
            children.append(subprocess.Popen([sys.executable, "-m", *command]))
        if "--open" in sys.argv:
            time.sleep(2)
            webbrowser.open("http://127.0.0.1:" + web_port)
        print("RoomBook: http://127.0.0.1:" + web_port + "  |  Ctrl+C to stop", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise SystemExit("A component stopped. Check the messages above.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()

