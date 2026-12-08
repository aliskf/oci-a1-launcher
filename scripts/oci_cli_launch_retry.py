#!/usr/bin/env python3
"""Launch an OCI A1.Flex instance from GitHub Actions.

Checks CreateComputeCapacityReport for each availability domain and only calls
instance launch when OCI reports AVAILABLE. Exits quietly when nothing is free.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

COMPARTMENT_ID = os.environ.get("OCI_COMPARTMENT_ID") or os.environ.get("OCI_CLI_TENANCY", "")
SUBNET_ID = os.environ.get("OCI_SUBNET_ID", "")
IMAGE_ID = os.environ.get("OCI_IMAGE_ID", "")
SHAPE = os.environ.get("OCI_SHAPE") or "VM.Standard.A1.Flex"
OCPUS = float(os.environ.get("OCI_OCPUS") or "2")
MEMORY_GB = float(os.environ.get("OCI_MEMORY_GB") or "12")
BOOT_VOLUME_GB = int(os.environ.get("OCI_BOOT_VOLUME_GB") or "200")
DISPLAY_NAME = os.environ.get("OCI_DISPLAY_NAME") or "oracle-a1"
HOSTNAME_LABEL = os.environ.get("OCI_HOSTNAME_LABEL") or DISPLAY_NAME
SSH_PUBLIC_KEY = os.environ.get("OCI_SSH_PUBLIC_KEY", "").strip()
OCI_AUTH = os.environ.get("OCI_CLI_AUTH", "api_key")
OCI_PROFILE = os.environ.get("OCI_CLI_PROFILE", "DEFAULT")
WEBHOOK_URL = os.environ.get("NOTIFY_WEBHOOK_URL", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()


def oci(args: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["oci", *args, "--auth", OCI_AUTH, "--profile", OCI_PROFILE, "--output", "json"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"OCI CLI timed out after {timeout}s: {' '.join(args[:3])}"
    return proc.returncode, proc.stdout.strip() or proc.stderr.strip()


def parse_json(raw: str) -> dict:
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        start = raw.find("{")
        if start >= 0:
            try:
                value = json.loads(raw[start:])
                return value if isinstance(value, dict) else {}
            except ValueError:
                pass
    return {"raw": raw}


def api(args: list[str], timeout: int = 180) -> tuple[int, dict, str]:
    rc, raw = oci(args, timeout)
    return rc, parse_json(raw), raw


def availability_domains() -> list[str]:
    rc, payload, raw = api([
        "iam", "availability-domain", "list", "-c", COMPARTMENT_ID,
    ])
    if rc != 0:
        raise RuntimeError(raw[:1000])
    return sorted(
        item["name"] for item in payload.get("data", [])
        if isinstance(item, dict) and item.get("name")
    )


def capacity_status(ad: str) -> str:
    rc, payload, raw = api([
        "compute", "compute-capacity-report", "create",
        "-c", COMPARTMENT_ID,
        "--availability-domain", ad,
        "--shape-availabilities", json.dumps([{
            "instanceShape": SHAPE,
            "instanceShapeConfig": {"ocpus": OCPUS, "memoryInGBs": MEMORY_GB},
        }], separators=(",", ":")),
    ])
    if rc != 0:
        return "ERROR"
    items = (payload.get("data") or {}).get("shape-availabilities") or []
    return str(items[0].get("availability-status") or "UNKNOWN") if items else "UNKNOWN"


def existing_instance() -> dict | None:
    rc, payload, _ = api([
        "compute", "instance", "list",
        "-c", COMPARTMENT_ID,
        "--display-name", DISPLAY_NAME,
    ])
    if rc != 0:
        return None
    for item in payload.get("data", []) or []:
        if item.get("display-name") == DISPLAY_NAME and item.get("lifecycle-state") not in {"TERMINATED", "TERMINATING"}:
            return item
    return None


def launch(ad: str) -> tuple[int, dict, str]:
    if not SSH_PUBLIC_KEY:
        raise RuntimeError("OCI_SSH_PUBLIC_KEY is empty")
    return api([
        "compute", "instance", "launch",
        "--availability-domain", ad,
        "--compartment-id", COMPARTMENT_ID,
        "--subnet-id", SUBNET_ID,
        "--source-details", json.dumps({
            "sourceType": "image",
            "imageId": IMAGE_ID,
            "bootVolumeSizeInGBs": BOOT_VOLUME_GB,
        }, separators=(",", ":")),
        "--shape", SHAPE,
        "--shape-config", json.dumps({
            "ocpus": OCPUS,
            "memoryInGBs": MEMORY_GB,
        }, separators=(",", ":")),
        "--display-name", DISPLAY_NAME,
        "--hostname-label", HOSTNAME_LABEL,
        "--assign-public-ip", "true",
        "--assign-private-dns-record", "true",
        "--metadata", json.dumps({"ssh_authorized_keys": SSH_PUBLIC_KEY}, separators=(",", ":")),
    ], 90)


def summary(message: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(message + "\n")


def telegram_notify(message: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    body = urllib.parse.urlencode({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except urllib.error.HTTPError as exc:
        print(f"Telegram notification failed: HTTP {exc.code}")
    except Exception as exc:
        print(f"Telegram notification failed: {type(exc).__name__}")


def notify(message: str) -> None:
    telegram_notify(message)
    if not WEBHOOK_URL:
        return
    body = json.dumps({"text": message, "content": message}).encode("utf-8")
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:
        print(f"Webhook notification failed: {type(exc).__name__}")


def require_config() -> None:
    required = {
        "OCI_COMPARTMENT_ID": COMPARTMENT_ID,
        "OCI_SUBNET_ID": SUBNET_ID,
        "OCI_IMAGE_ID": IMAGE_ID,
        "OCI_SSH_PUBLIC_KEY": SSH_PUBLIC_KEY,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError("Missing repository configuration: " + ", ".join(missing))


def main() -> int:
    require_config()
    inst = existing_instance()
    if inst:
        message = f"OCI instance already exists: {DISPLAY_NAME} ({inst.get('id')}) — no launch attempted."
        print(message)
        summary(message)
        return 0

    ads = availability_domains()
    if not ads:
        raise RuntimeError("No availability domains found")
    capacity = {ad: capacity_status(ad) for ad in ads}
    available = [ad for ad in ads if capacity[ad] == "AVAILABLE"]
    summary("Capacity: " + ", ".join(f"{ad}={capacity[ad]}" for ad in ads))
    print("Capacity: " + ", ".join(f"{ad}={capacity[ad]}" for ad in ads))
    if not available:
        return 0

    ad = available[0]
    rc, payload, raw = launch(ad)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else None
    if rc == 0 and data and str(data.get("id", "")).startswith("ocid1.instance."):
        message = f"OCI instance created in {ad}: {DISPLAY_NAME} ({data.get('id')})"
        print(message)
        summary(message)
        notify(message)
        return 0

    code = str(payload.get("code") or "")
    text = str(payload.get("message") or raw or "")
    combined = f"{code} {text}".lower()
    if re.search(r"out of capacity|out of host capacity|capacity for shape|no capacity|too many requests|throttl|rate.?limit", combined):
        print(f"{ad} became unavailable during launch: {text[:500]}")
        summary(f"{ad} became unavailable during launch: {text[:500]}")
        return 0

    raise RuntimeError(f"OCI launch failed: {code} {text[:1000]}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
