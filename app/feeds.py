"""Curated official feeds and default watchlist keywords for Cloud Infrastructure Leads."""

from __future__ import annotations

PROVIDERS: dict[str, dict[str, str]] = {
    "aws": {"label": "AWS", "color": "#FF9900"},
    "azure": {"label": "Azure", "color": "#0078D4"},
    "gcp": {"label": "Google Cloud", "color": "#4285F4"},
    "cloudflare": {"label": "Cloudflare", "color": "#F38020"},
    "terraform": {"label": "Terraform", "color": "#7B42BC"},
    "ansible": {"label": "Ansible", "color": "#EE0000"},
    "kubernetes": {"label": "Kubernetes", "color": "#326CE5"},
    "docker": {"label": "Docker", "color": "#2496ED"},
    "m365": {"label": "Microsoft 365", "color": "#5B5FC7"},
    "veeam": {"label": "Veeam", "color": "#00B336"},
    "meraki": {"label": "Cisco Meraki", "color": "#049FD9"},
    "paloalto": {"label": "Palo Alto", "color": "#FA582D"},
    "python": {"label": "Python", "color": "#3776AB"},
    "go": {"label": "Go", "color": "#00ADD8"},
    "custom": {"label": "Custom", "color": "#10B981"},
}

DEFAULT_SOURCES: list[dict[str, str]] = [
    # AWS
    {
        "name": "AWS What's New",
        "provider": "aws",
        "source_type": "rss",
        "url": "https://aws.amazon.com/about-aws/whats-new/recent/feed/",
    },
    {
        "name": "AWS News Blog",
        "provider": "aws",
        "source_type": "rss",
        "url": "https://aws.amazon.com/blogs/aws/feed/",
    },
    {
        "name": "AWS Architecture Blog",
        "provider": "aws",
        "source_type": "rss",
        "url": "https://aws.amazon.com/blogs/architecture/feed/",
    },
    # Microsoft Azure
    {
        "name": "Azure Updates",
        "provider": "azure",
        "source_type": "rss",
        "url": "https://www.microsoft.com/releasecommunications/api/v2/azure/rss",
    },
    {
        "name": "Microsoft Azure Blog",
        "provider": "azure",
        "source_type": "rss",
        "url": "https://azure.microsoft.com/en-us/blog/feed/",
    },
    # Google Cloud
    {
        "name": "Google Cloud Release Notes",
        "provider": "gcp",
        "source_type": "rss",
        "url": "https://cloud.google.com/feeds/gcp-release-notes.xml",
    },
    {
        "name": "Google Cloud Blog",
        "provider": "gcp",
        "source_type": "rss",
        "url": "https://cloudblog.withgoogle.com/rss/",
    },
    # Cloudflare
    {
        "name": "Cloudflare Changelog",
        "provider": "cloudflare",
        "source_type": "rss",
        "url": "https://developers.cloudflare.com/changelog/rss/index.xml",
    },
    {
        "name": "Cloudflare Blog",
        "provider": "cloudflare",
        "source_type": "rss",
        "url": "https://blog.cloudflare.com/rss/",
    },
    # Terraform
    {
        "name": "Terraform Core Releases",
        "provider": "terraform",
        "source_type": "github_release",
        "url": "https://github.com/hashicorp/terraform/releases.atom",
    },
    {
        "name": "Terraform AWS Provider Releases",
        "provider": "terraform",
        "source_type": "github_release",
        "url": "https://github.com/hashicorp/terraform-provider-aws/releases.atom",
    },
    {
        "name": "Terraform AzureRM Provider Releases",
        "provider": "terraform",
        "source_type": "github_release",
        "url": "https://github.com/hashicorp/terraform-provider-azurerm/releases.atom",
    },
    {
        "name": "Terraform Google Provider Releases",
        "provider": "terraform",
        "source_type": "github_release",
        "url": "https://github.com/hashicorp/terraform-provider-google/releases.atom",
    },
    {
        "name": "HashiCorp Blog",
        "provider": "terraform",
        "source_type": "rss",
        "url": "https://www.hashicorp.com/blog/feed.xml",
    },
    # Ansible
    {
        "name": "Ansible Core Releases",
        "provider": "ansible",
        "source_type": "github_release",
        "url": "https://github.com/ansible/ansible/releases.atom",
    },
    {
        "name": "Ansible Forum Announcements",
        "provider": "ansible",
        "source_type": "rss",
        "url": "https://forum.ansible.com/c/news-announcements/5.rss",
    },
    {
        "name": "Red Hat Ansible Platform",
        "provider": "ansible",
        "source_type": "rss",
        "url": "https://announcements.ansiblecloud.redhat.com/feed.atom",
    },
    # Veeam
    {
        "name": "Veeam Security Advisories",
        "provider": "veeam",
        "source_type": "rss",
        "url": "https://www.veeam.com/services/open/kb/security-feed",
    },
    {
        "name": "Veeam Knowledge Base Updates",
        "provider": "veeam",
        "source_type": "rss",
        "url": "https://www.veeam.com/services/open/kb/rss-feed",
    },
    {
        "name": "Veeam Official Blog",
        "provider": "veeam",
        "source_type": "rss",
        "url": "https://www.veeam.com/blog/feed",
    },
    # Cisco Meraki
    {
        "name": "Meraki Firmware Upgrades",
        "provider": "meraki",
        "source_type": "rss",
        "url": "https://community.cisco.com/kxiwq67737/rss/board?board.id=networking-firmwareupgrades",
    },
    {
        "name": "Cisco Networking Blog",
        "provider": "meraki",
        "source_type": "rss",
        "url": "https://blogs.cisco.com/networking/feed",
    },
    {
        "name": "Cisco Security Advisories",
        "provider": "meraki",
        "source_type": "rss",
        "url": "https://sec.cloudapps.cisco.com/security/center/psirtrss20/CiscoSecurityAdvisory.xml",
    },
    {
        "name": "Meraki Dashboard API Releases",
        "provider": "meraki",
        "source_type": "github_release",
        "url": "https://github.com/meraki/dashboard-api-python/releases.atom",
    },
    # Palo Alto Networks
    {
        "name": "Palo Alto Security Advisories",
        "provider": "paloalto",
        "source_type": "rss",
        "url": "https://security.paloaltonetworks.com/rss.xml",
    },
    {
        "name": "Palo Alto Unit 42",
        "provider": "paloalto",
        "source_type": "rss",
        "url": "https://unit42.paloaltonetworks.com/feed/",
    },
    {
        "name": "Palo Alto Networks Blog",
        "provider": "paloalto",
        "source_type": "rss",
        "url": "https://www.paloaltonetworks.com/blog/feed/",
    },
    {
        "name": "PAN-OS Terraform Provider Releases",
        "provider": "paloalto",
        "source_type": "github_release",
        "url": "https://github.com/PaloAltoNetworks/terraform-provider-panos/releases.atom",
    },
    # Kubernetes
    {
        "name": "Kubernetes Official CVE Feed",
        "provider": "kubernetes",
        "source_type": "rss",
        "url": "https://kubernetes.io/docs/reference/issues-security/official-cve-feed/feed.xml",
    },
    {
        "name": "Kubernetes Releases",
        "provider": "kubernetes",
        "source_type": "github_release",
        "url": "https://github.com/kubernetes/kubernetes/releases.atom",
    },
    {
        "name": "Kubernetes Blog",
        "provider": "kubernetes",
        "source_type": "rss",
        "url": "https://kubernetes.io/feed.xml",
    },
    # Docker
    {
        "name": "Docker Engine (Moby) Releases",
        "provider": "docker",
        "source_type": "github_release",
        "url": "https://github.com/moby/moby/releases.atom",
    },
    {
        "name": "Docker Compose Releases",
        "provider": "docker",
        "source_type": "github_release",
        "url": "https://github.com/docker/compose/releases.atom",
    },
    {
        "name": "Docker CLI Releases",
        "provider": "docker",
        "source_type": "github_release",
        "url": "https://github.com/docker/cli/releases.atom",
    },
    {
        "name": "Docker Buildx Releases",
        "provider": "docker",
        "source_type": "github_release",
        "url": "https://github.com/docker/buildx/releases.atom",
    },
    # Microsoft 365
    {
        "name": "Microsoft 365 Roadmap",
        "provider": "m365",
        "source_type": "rss",
        "url": "https://www.microsoft.com/releasecommunications/api/v2/m365/rss",
    },
    {
        "name": "Microsoft 365 Blog",
        "provider": "m365",
        "source_type": "rss",
        "url": "https://www.microsoft.com/en-us/microsoft-365/blog/feed/",
    },
    {
        "name": "Microsoft 365 Tech Community",
        "provider": "m365",
        "source_type": "rss",
        "url": "https://techcommunity.microsoft.com/t5/s/gxcuf89792/rss/board?board.id=microsoft_365blog",
    },
    # Python
    {
        "name": "Python Insider Blog",
        "provider": "python",
        "source_type": "rss",
        "url": "https://blog.python.org/feeds/posts/default",
    },
    {
        "name": "CPython Releases",
        "provider": "python",
        "source_type": "github_release",
        "url": "https://github.com/python/cpython/releases.atom",
    },
    {
        "name": "Python PEPs",
        "provider": "python",
        "source_type": "rss",
        "url": "https://peps.python.org/peps.rss",
    },
    {
        "name": "Python Software Foundation Blog",
        "provider": "python",
        "source_type": "rss",
        "url": "https://pyfound.blogspot.com/feeds/posts/default",
    },
    # Go
    {
        "name": "The Go Blog",
        "provider": "go",
        "source_type": "rss",
        "url": "https://go.dev/blog/feed.atom",
    },
    {
        "name": "Go Releases",
        "provider": "go",
        "source_type": "github_release",
        "url": "https://github.com/golang/go/releases.atom",
    },
    {
        "name": "Go govulncheck Releases",
        "provider": "go",
        "source_type": "github_release",
        "url": "https://github.com/golang/vuln/releases.atom",
    },
    {
        "name": "Go Tools Releases",
        "provider": "go",
        "source_type": "github_release",
        "url": "https://github.com/golang/tools/releases.atom",
    },
]

DEFAULT_WATCHLIST_KEYWORDS: list[str] = [
    "deprecation",
    "CVE",
    "Kubernetes",
    "Zero Trust",
    "Terraform",
    "PAN-OS",
    "firmware",
    "breaking",
    "GA",
]
