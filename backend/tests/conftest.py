import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402
from app.models import Camera  # noqa: E402


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.upsert_cameras(c, [
        Camera(id="t:mad", name="Madrid", lat=40.4168, lon=-3.7038, source="t",
               image_url="https://example.com/mad.jpg", rehost=True),
        Camera(id="t:bcn", name="Barcelona", lat=41.3874, lon=2.1686, source="t", rehost=True,
               image_url="https://example.com/bcn.jpg"),
        Camera(id="t:fiji", name="Fiji", lat=-17.7, lon=179.5, source="t", rehost=False),
        Camera(id="t:samoa", name="Samoa", lat=-13.8, lon=-172.0, source="t", rehost=False),
        Camera(id="t:bad", name="Inválida", lat=0, lon=0, source="t"),
    ])
    return c
