"""Copy the two official Compose definitions from the catalog's latest stable kit."""
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import urllib.request

from sync_catalog import DOWNLOAD

KIT = "IndusSpine-Docker-Compose.tar.gz"
FILES = ("compose.yaml", "compose.postgres.yaml")


def sync(root):
    catalog = json.loads((root / "downloads.json").read_bytes())
    version = catalog["latest"]
    release, = (r for r in catalog["releases"] if r["version"] == version and r["channel"] == "stable")
    if release["tag"] != "v" + version or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid stable release tag")
    kit, = (item for item in release["downloads"] if re.fullmatch(
        r"(?:r-[0-9a-f]{16}-)?" + re.escape(KIT), item["asset"]))
    url = f"{DOWNLOAD}/{release['tag']}/{kit['asset']}"
    with urllib.request.urlopen(url, timeout=30) as response:
        archive = response.read()
    if hashlib.sha256(archive).hexdigest() != kit["sha256"]:
        raise ValueError("Compose kit checksum mismatch")

    contents = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for name in FILES:
            member, = (m for m in tar if m.name in (name, "./" + name))
            if not member.isfile() or not member.size:
                raise ValueError(f"Expected a non-empty regular file: {name}")
            contents[name] = tar.extractfile(member).read()
    for name, data in contents.items():
        (root / name).write_bytes(data)
        print(f"{release['tag']}  {hashlib.sha256(data).hexdigest()}  {name}")


if __name__ == "__main__":
    sync(Path.cwd())
