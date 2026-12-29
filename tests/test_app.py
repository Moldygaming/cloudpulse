"""Automated tests for CloudPulse backend, feed parser, and API endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.fetcher import build_source_url, classify_signals, clean_html, parse_feed_content
from app.main import create_app

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>AWS What's New</title>
    <item>
      <guid>aws-item-1</guid>
      <title>Amazon EKS v1.32 is now generally available with security improvements</title>
      <link>https://aws.amazon.com/about-aws/whats-new/2026/eks-1-32/</link>
      <description><![CDATA[<p>Amazon EKS now supports Kubernetes 1.32 and patches <b>CVE-2026-1234</b>.</p>]]></description>
      <pubDate>Wed, 23 Dec 2026 12:00:00 GMT</pubDate>
    </item>
    <item>
      <guid>aws-item-2</guid>
      <title>Deprecation notice: Legacy TLS 1.0 endpoint retiring soon</title>
      <link>https://aws.amazon.com/about-aws/whats-new/2026/tls-deprecation/</link>
      <description>End of support scheduled for Q2; migration required.</description>
      <pubDate>Tue, 22 Dec 2026 09:30:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


@pytest.fixture()
def client(tmp_path: Path):
    db_file = str(tmp_path / "test_cloudpulse.db")
    app = create_app(db_path=db_file, enable_scheduler=False, fetch_on_startup=False)
    with TestClient(app) as test_client:
        yield test_client


def test_clean_html_and_signals():
    cleaned = clean_html("<p>Hello <b>Cloud</b> &amp; <script>alert(1)</script>Infra</p>")
    assert cleaned == "Hello Cloud & Infra"

    signals = classify_signals(
        "Terraform v1.11.0 deprecation and CVE-2026-9999 security fix",
        "Now generally available.",
        source_type="github_release",
    )
    assert signals == ["security", "breaking", "release", "ga"]


def test_build_source_url_variants():
    url, q = build_source_url("rss", "https://blog.cloudflare.com/rss/")
    assert url == "https://blog.cloudflare.com/rss/"
    assert q is None

    gh_url, q = build_source_url("github_release", "opentofu/opentofu")
    assert gh_url == "https://github.com/opentofu/opentofu/releases.atom"
    assert q is None

    search_url, q = build_source_url("search", '"Terraform" OR "Ansible"')
    assert search_url.startswith("https://news.google.com/rss/search?q=")
    assert q == '"Terraform" OR "Ansible"'

    with pytest.raises(ValueError):
        build_source_url("rss", "http://127.0.0.1:8080/internal")

    with pytest.raises(ValueError):
        build_source_url("rss", "http://localhost/feed.xml")


def test_parse_feed_content():
    items = parse_feed_content(SAMPLE_RSS, source_type="rss")
    assert len(items) == 2
    assert items[0]["external_id"] == "aws-item-1"
    assert "security" in items[0]["signals"]
    assert "ga" in items[0]["signals"]
    assert "release" in items[0]["signals"]
    assert "breaking" in items[1]["signals"]
    assert "<p>" not in items[0]["summary"]


def test_health_and_seeded_defaults(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["sources_enabled"] >= 46

    sources_res = client.get("/api/sources")
    assert sources_res.status_code == 200
    providers = {s["provider"] for s in sources_res.json()["sources"]}
    assert {
        "aws",
        "azure",
        "gcp",
        "cloudflare",
        "terraform",
        "ansible",
        "kubernetes",
        "docker",
        "m365",
        "veeam",
        "meraki",
        "paloalto",
        "python",
        "go",
    }.issubset(providers)


def test_default_source_dismissal_persists_on_reinit(tmp_path: Path):
    from app.db import Database

    db_file = str(tmp_path / "upgrade_test.db")
    db = Database(db_file)
    initial_count = len(db.list_sources())
    veeam_src = next(s for s in db.list_sources() if s["provider"] == "veeam")

    assert db.delete_source(veeam_src["id"]) is True
    assert len(db.list_sources()) == initial_count - 1

    # Re-initializing DB (simulating container restart) keeps deleted default dismissed
    db_reloaded = Database(db_file)
    urls = {s["url"] for s in db_reloaded.list_sources()}
    assert veeam_src["url"] not in urls
    assert len(urls) == initial_count - 1


def test_items_filtering_state_and_briefing(client: TestClient):
    db = client.app.state.db
    aws_source = next(s for s in db.list_sources() if s["provider"] == "aws")
    parsed = parse_feed_content(SAMPLE_RSS)
    inserted = db.upsert_items(aws_source["id"], "aws", parsed)
    assert inserted == 2
    # Idempotency check
    assert db.upsert_items(aws_source["id"], "aws", parsed) == 0

    # List & filter by signal
    res = client.get("/api/items?provider=aws&signal=breaking")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 1
    assert "Deprecation" in data["items"][0]["title"]

    # Watchlist match detection
    res_all = client.get("/api/items?q=Kubernetes")
    assert res_all.json()["total"] == 1
    item = res_all.json()["items"][0]
    assert "Kubernetes" in item["matched_keywords"]
    assert "CVE" in item["matched_keywords"]

    # Bookmark & mark read
    patch_res = client.patch(
        f"/api/items/{item['id']}",
        json={"is_read": True, "is_bookmarked": True},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_read"] is True
    assert patch_res.json()["is_bookmarked"] is True

    # Filter bookmarked
    bm_res = client.get("/api/items?bookmarked_only=true")
    assert bm_res.json()["total"] == 1

    # Export Markdown briefing
    briefing = client.get("/api/export/briefing?timeframe=all")
    assert briefing.status_code == 200
    assert "# CloudPulse Infrastructure Briefing" in briefing.text
    assert "## AWS (2)" in briefing.text
    assert "Amazon EKS v1.32" in briefing.text


def test_sources_watchlist_and_settings_crud(client: TestClient):
    # Add GitHub release source without live network fetch
    create_res = client.post(
        "/api/sources",
        json={
            "name": "OpenTofu Releases",
            "provider": "terraform",
            "source_type": "github_release",
            "target": "opentofu/opentofu",
            "fetch_now": False,
        },
    )
    assert create_res.status_code == 201
    src = create_res.json()["source"]
    assert src["url"] == "https://github.com/opentofu/opentofu/releases.atom"

    # Duplicate rejected
    dup_res = client.post(
        "/api/sources",
        json={
            "name": "OpenTofu Dup",
            "provider": "terraform",
            "source_type": "github_release",
            "target": "opentofu/opentofu",
            "fetch_now": False,
        },
    )
    assert dup_res.status_code == 409

    # Disable then delete
    patch_res = client.patch(f"/api/sources/{src['id']}", json={"enabled": False})
    assert patch_res.status_code == 200
    assert patch_res.json()["enabled"] is False

    del_res = client.delete(f"/api/sources/{src['id']}")
    assert del_res.status_code == 200

    # Watchlist add & delete
    wl_add = client.post("/api/watchlist", json={"keyword": "WireGuard"})
    assert wl_add.status_code == 201
    kw_id = wl_add.json()["id"]
    assert client.delete(f"/api/watchlist/{kw_id}").status_code == 200

    # Settings update
    set_res = client.patch("/api/settings", json={"poll_interval_minutes": 15})
    assert set_res.status_code == 200
    assert set_res.json()["poll_interval_minutes"] == 15
