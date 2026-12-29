# CloudPulse — Cloud Infrastructure Radar

A self-hosted, containerized web application designed for Cloud Infrastructure Leads to stay current with updates, releases, deprecations, and security advisories across **AWS**, **Microsoft Azure**, **Google Cloud (GCP)**, **Cloudflare**, **Terraform**, **Ansible**, **Kubernetes**, **Docker**, **Microsoft 365**, **Veeam**, **Cisco Meraki**, **Palo Alto Networks**, **Python**, and **Go** — plus any custom RSS/Atom feeds, GitHub release streams, or periodic news search queries.

## Key Features

- **Pre-configured Official Feeds (46 sources)**:
  - **AWS**: AWS What's New, AWS News Blog, AWS Architecture Blog
  - **Azure**: Azure Updates, Microsoft Azure Blog
  - **Google Cloud**: GCP Release Notes, Google Cloud Blog
  - **Cloudflare**: Cloudflare Changelog, Cloudflare Blog
  - **Terraform**: Terraform Core Releases, AWS/AzureRM/Google Provider Releases (GitHub), HashiCorp Blog
  - **Ansible**: Ansible Core Releases (GitHub), Ansible Forum Announcements, Red Hat Ansible Platform
  - **Kubernetes**: Kubernetes Official CVE Feed, Kubernetes Releases (GitHub), Kubernetes Blog
  - **Docker**: Docker Engine (Moby), Docker Compose, Docker CLI, and Docker Buildx Releases (GitHub)
  - **Microsoft 365**: Microsoft 365 Roadmap, Microsoft 365 Blog, Microsoft 365 Tech Community
  - **Veeam**: Veeam Security Advisories, Veeam Knowledge Base Updates, Veeam Official Blog
  - **Cisco Meraki**: Meraki Firmware Upgrades, Cisco Networking Blog, Cisco Security Advisories (PSIRT), Meraki Dashboard API Releases
  - **Palo Alto Networks**: Palo Alto Security Advisories (PSIRT), Unit 42 Threat Research, Palo Alto Networks Blog, PAN-OS Terraform Provider Releases
  - **Python**: Python Insider Blog, CPython Releases (GitHub), Python PEPs, Python Software Foundation Blog
  - **Go**: The Go Blog, Go Releases (GitHub), Go govulncheck Releases (GitHub), Go Tools Releases (GitHub)
- **Periodic Background Polling**: Automatically fetches updates on a configurable interval (default every 30 minutes), adjustable via environment variables or directly in the UI, plus manual **Sync Now**.
- **Flexible Custom Monitoring**: Add additional RSS/Atom URLs, GitHub release feeds (`owner/repo`), or **Periodic News Search Queries** (monitored via Google News RSS without requiring API keys).
- **Automated Signal Classification**: Automatically tags updates as `SECURITY`, `BREAKING` (deprecations/EOL/retirements), `RELEASE`, or `GA` (launches & previews).
- **Watchlist Keywords & Filtering**: Highlight and filter updates matching custom keywords (e.g., `CVE`, `deprecation`, `Kubernetes`, `Zero Trust`), filter by provider/tool, signal, timeframe (`24h`/`7d`/`30d`/`All`), unread status, or bookmarks.
- **Executive Markdown Briefing**: Export filtered updates as a clean Markdown digest grouped by provider to share in Slack, Teams, or Confluence.
- **Persistent SQLite Storage**: All fetched history, read state, bookmarks, watchlists, and custom sources persist across container restarts in `/data/cloudpulse.db`.

## Quick Start (Docker Compose)

```bash
docker compose up -d --build
```

Open **http://localhost:8080** in your browser.

To stop:

```bash
docker compose down
```

## Standalone Docker

```bash
docker build -t cloudpulse:latest .
docker run -d \
  --name cloudpulse \
  -p 8080:8080 \
  -v cloudpulse-data:/data \
  -e POLL_INTERVAL_MINUTES=30 \
  --restart unless-stopped \
  cloudpulse:latest
```

## Configuration (Environment Variables)

| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `8080` | Host port mapped in `docker-compose.yml` |
| `POLL_INTERVAL_MINUTES` | `30` | Default background polling interval (5–1440 min; also editable in UI) |
| `DATABASE_PATH` | `/data/cloudpulse.db` | Path to SQLite database inside container |
| `FETCH_TIMEOUT_SECONDS` | `20` | Per-feed HTTP request timeout |
| `MAX_CONCURRENT_FETCHES` | `6` | Maximum simultaneous feed fetches |
| `MAX_ITEMS_PER_SOURCE` | `50` | Maximum items ingested per feed per poll |
| `FETCH_ON_STARTUP` | `true` | Immediately sync all enabled feeds on container startup |
| `LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

## Local Development & Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run tests
pytest -v

# Run locally
uvicorn app.main:app --reload --port 8080
```
