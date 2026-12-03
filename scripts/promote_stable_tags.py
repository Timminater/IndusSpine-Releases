"""Promote the two registry manifests selected by the latest stable public release."""
import base64
import hashlib
import io
import json
import os
import re
import tarfile
import urllib.error
import urllib.request

REPO = "Timminater/IndusSpine-Releases"
ACCEPT = ", ".join(["application/vnd.oci.image.index.v1+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.docker.distribution.manifest.v2+json"])


def get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=30) as response:
        return response.read(), response.headers


def main():
    release = json.loads(get("https://api.github.com/repos/" + REPO + "/releases/latest")[0])
    tag = release["tag_name"]
    if release["draft"] or release["prerelease"] or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise SystemExit("Expected a stable published release")
    assets = {x["name"]: x["browser_download_url"] for x in release["assets"]}
    name = "IndusSpine-Docker-Compose.tar.gz"
    archive = get(assets[name])[0]
    checksums = get(assets["SHA256SUMS"])[0].decode().splitlines()
    if not any(row.split() == [hashlib.sha256(archive).hexdigest(), name] for row in checksums):
        raise SystemExit("Release kit checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as kit:
        env = kit.extractfile("./.env.example").read().decode()
    pending = []
    for package, key in [("indusspine", "INDUSSPINE_RUST_IMAGE"), ("indusspine-updater", "INDUSSPINE_UPDATER_IMAGE")]:
        repo = "timminater/" + package
        match = re.search(r"^" + key + "=ghcr.io/" + repo + r"@(sha256:[0-9a-f]{64})\s*$", env, re.M)
        if not match:
            raise SystemExit("Missing release pin for " + package)
        digest = match[1]
        credentials = os.environ["GITHUB_ACTOR"] + ":" + os.environ["GH_TOKEN"]
        basic = base64.b64encode(credentials.encode()).decode()
        token = json.loads(get("https://ghcr.io/token?service=ghcr.io&scope=repository:" + repo + ":pull,push",
                               {"Authorization": "Basic " + basic})[0])["token"]
        headers = {"Accept": ACCEPT, "Authorization": "Bearer " + token}
        prefix = "https://ghcr.io/v2/" + repo + "/manifests/"
        data, meta = get(prefix + tag[1:], headers)
        if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit("Version tag differs from release kit for " + package)
        try:
            current = get(prefix + "latest", headers)[1].get("Docker-Content-Digest")
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            current = None
        print(package, tag, digest, flush=True)
        if current != digest:
            pending.append((prefix, headers, meta["Content-Type"], data, digest))
    for prefix, headers, content_type, data, digest in pending:
        request = urllib.request.Request(prefix + "latest", data, {**headers, "Content-Type": content_type}, method="PUT")
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 201:
                raise RuntimeError("Manifest promotion failed")
        if get(prefix + "latest", headers)[1].get("Docker-Content-Digest") != digest:
            raise RuntimeError("Published digest mismatch")


if __name__ == "__main__":
    main()
