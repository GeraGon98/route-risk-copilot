"""Publish static web/ to Amplify Hosting (manual ZIP deployment)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_WEB = _ROOT / "web"
_FIXTURE_EVENT_ID = "usgs#aka2026yltogv"
def _run(args: list[str], *, profile: str, region: str) -> str:
    cmd = ["aws", *args, "--profile", profile, "--region", region, "--output", "json"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stderr or result.stdout, file=sys.stderr)
        raise SystemExit(result.returncode)
    return result.stdout


def stack_outputs(stack_name: str, profile: str, region: str) -> dict[str, str]:
    raw = _run(
        [
            "cloudformation",
            "describe-stacks",
            "--stack-name",
            stack_name,
        ],
        profile=profile,
        region=region,
    )
    stacks = json.loads(raw)["Stacks"]
    outputs = stacks[0].get("Outputs") or []
    return {row["OutputKey"]: row["OutputValue"] for row in outputs}


def config_js(api_base: str) -> str:
    payload = {"apiBase": api_base.rstrip("/"), "fixtureEventId": _FIXTURE_EVENT_ID}
    body = json.dumps(payload, indent=2)
    return f"window.ROUTE_RISK_CONFIG = {body};\n"


_EXCLUDE = {"config.js", "config.example.js"}


def _web_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(_WEB.rglob("*")):
        if not path.is_file():
            continue
        if path.name in _EXCLUDE:
            continue
        files.append(path)
    if not any(p.name == "index.html" for p in files):
        raise SystemExit("missing web/index.html")
    return files


def build_zip(dest: Path, api_base: str) -> None:
    cfg = config_js(api_base)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in _web_files():
            arcname = path.relative_to(_WEB).as_posix()
            zf.write(path, arcname=arcname)
        zf.writestr("config.js", cfg)


def put_zip(url: str, zip_path: Path) -> None:
    data = zip_path.read_bytes()
    request = urllib.request.Request(
        url,
        data=data,
        method="PUT",
        headers={"Content-Type": "application/zip"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120):
            pass
    except urllib.error.HTTPError as exc:
        print(f"ZIP upload failed: {exc.code} {exc.reason}", file=sys.stderr)
        raise SystemExit(1) from exc


def wait_job(app_id: str, branch: str, job_id: str, profile: str, region: str) -> None:
    deadline = time.time() + 600
    while time.time() < deadline:
        raw = _run(
            ["amplify", "get-job", "--app-id", app_id, "--branch-name", branch, "--job-id", job_id],
            profile=profile,
            region=region,
        )
        job = json.loads(raw)["job"]["summary"]
        status = job.get("status", "")
        if status == "SUCCEED":
            print(f"Deployment SUCCEED: job {job_id}")
            return
        if status in {"FAILED", "CANCELLED"}:
            raise SystemExit(f"Amplify job {job_id} ended with {status}")
        time.sleep(5)
    raise SystemExit(f"Timed out waiting for Amplify job {job_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy web/ ZIP to Amplify demo branch")
    parser.add_argument("--stack-name", default="RouteRiskCopilot")
    parser.add_argument("--profile", default="hackathon-cf")
    parser.add_argument("--region", default="us-east-2")
    args = parser.parse_args()

    outs = stack_outputs(args.stack_name, args.profile, args.region)
    api_base = outs.get("ApiEndpoint", "")
    app_id = outs.get("AmplifyAppId", "")
    branch = outs.get("AmplifyBranch", "demo")
    web_url = outs.get("WebUrl", "")
    if not api_base or not app_id:
        raise SystemExit("Stack outputs missing ApiEndpoint or AmplifyAppId — deploy CDK first")

    zip_path = _ROOT / ".publish-web.zip"
    build_zip(zip_path, api_base)

    create_raw = _run(
        ["amplify", "create-deployment", "--app-id", app_id, "--branch-name", branch],
        profile=args.profile,
        region=args.region,
    )
    create = json.loads(create_raw)
    job_id = create["jobId"]
    upload_url = create["zipUploadUrl"]
    put_zip(upload_url, zip_path)

    _run(
        [
            "amplify",
            "start-deployment",
            "--app-id",
            app_id,
            "--branch-name",
            branch,
            "--job-id",
            job_id,
        ],
        profile=args.profile,
        region=args.region,
    )
    wait_job(app_id, branch, job_id, args.profile, args.region)
    zip_path.unlink(missing_ok=True)
    print(f"Published UI to {web_url or '(see Amplify console)'}")


if __name__ == "__main__":
    main()