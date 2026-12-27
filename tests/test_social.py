import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from geokit import issues, report, social  # noqa: E402
from tests.server import start  # noqa: E402


@pytest.fixture(scope="module")
def site():
    srv, url = start()
    yield url
    srv.shutdown()


def test_image_size():
    from tests.server import png
    assert social.image_size(png(1200, 630)) == ("png", 1200, 630)
    assert social.image_size(b"<svg xmlns='x'></svg>")[0] == "svg"


def test_social_scan(site):
    d = social.run([site + "/share", site + "/"])
    assert report.kind(d) == "social"
    share, home = d["social_pages"]
    assert share["image"]["width"] == 1200 and share["image"]["format"] == "png"
    pv = {p["platform"]: p for p in share["previews"]}
    # og:image is relative: Slack resolves it, Facebook and X don't
    assert pv["slack"]["layout"] == "large" and pv["slack"]["title"] == "Technical SEO and GEO audits"
    assert pv["facebook"]["layout"] == "text" and pv["x"]["layout"] == "text"
    assert pv["linkedin"]["layout"] == "none"            # LinkedInBot gets 403 on /share
    assert any(p["code"] == "linkedin_blocked" for p in pv["linkedin"]["problems"])
    assert pv["google"]["title"].endswith("…")           # long <title> cut at about 60 characters
    codes = {c["code"] for c in share["checks"]}
    assert {"og_image_relative", "og_url_mismatch", "tags_in_body"} <= codes
    hv = {p["platform"]: p for p in home["previews"]}
    assert hv["facebook"]["layout"] == "text" and hv["imessage"]["layout"] == "icon"
    assert "missing_og_image" in {c["code"] for c in home["checks"]}
    assert 0 <= d["summary"]["score"] <= 100 and share["score"] > home["score"]
    iss = issues.from_run(d, "social")
    assert any(i["id"] == "social:linkedin_blocked" and i["priority"] == "critical" for i in iss)
