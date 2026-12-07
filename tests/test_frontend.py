from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest


def test_frontend_booking():
    stored = []

    def respond(method, url, **kwargs):
        if method == "POST":
            stored.append(dict(kwargs["json"], id="demo"))
        return httpx.Response(201 if method == "POST" else 200,
                              request=httpx.Request(method, url),
                              json=stored[-1] if method == "POST" else stored)

    with patch("httpx.request", side_effect=respond):
        ui = AppTest.from_file("frontend/app.py").run(timeout=25)
        assert ui.info and not ui.exception
        ui.text_input[0].set_value("Algorithms Seminar")
        ui.button[0].click().run(timeout=25)
        assert not ui.exception
        assert ui.success[0].value == "Booking confirmed."
        assert stored[0]["room"] == "A101"
        assert ui.table[0].value.iloc[0]["Time slot"] == "09:00–10:00"

