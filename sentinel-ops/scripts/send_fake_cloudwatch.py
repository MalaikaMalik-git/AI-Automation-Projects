"""Send the same signed CloudWatch alarm twice, then store one stub Slack channel.

Run from the repo root:

    py -3 scripts\\send_fake_cloudwatch.py
"""

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("SENTINEL_API", "http://localhost:8000")
CHANNEL = "C-local-stub"

ALARM = {
    "AlarmName": "api-latency-high",
    "AlarmArn": "arn:aws:cloudwatch:us-east-1:123456789012:alarm:api-latency-high",
    "NewStateValue": "ALARM",
    "NewStateReason": "Threshold Crossed: 1 out of the last 1 datapoints was greater than the threshold.",
    "StateChangeTime": "2026-11-14T12:00:00.000+0000",
}


def secret() -> str:
    from_env = os.environ.get("CLOUDWATCH_WEBHOOK_SECRET")
    if from_env:
        return from_env
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("CLOUDWATCH_WEBHOOK_SECRET="):
                return line.split("=", 1)[1].strip()
    return "dev-cloudwatch-secret"


def signed_request(method: str, path: str, body: bytes) -> tuple[int, dict]:
    digest = hmac.new(secret().encode("utf-8"), body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(
        API + path,
        data=body,
        method=method,
        headers={
            "Content-Type": "application/json",
            "X-Sentinel-Signature": f"sha256={digest}",
        },
    )
    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload


def patch_channel(incident_id: str) -> tuple[int, dict]:
    body = json.dumps({"slack_channel_id": CHANNEL}).encode("utf-8")
    request = urllib.request.Request(
        f"{API}/incidents/{incident_id}/slack",
        data=body,
        method="PATCH",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def main() -> None:
    body = json.dumps(ALARM, separators=(",", ":")).encode("utf-8")
    first_status, first = signed_request("POST", "/webhook/cloudwatch", body)
    print(f"first  HTTP {first_status}  {json.dumps(first)}")
    if first.get("created") and first.get("id"):
        patch_status, patched = patch_channel(first["id"])
        print(f"patch  HTTP {patch_status}  slack_channel_id={patched.get('slack_channel_id')}")
    second_status, second = signed_request("POST", "/webhook/cloudwatch", body)
    print(f"second HTTP {second_status}  {json.dumps(second)}")
    ok = first_status == 201 and first.get("created") is True and second_status == 200 and second.get("created") is False
    print("PASS" if ok else "FAIL")


if __name__ == "__main__":
    main()