"""给 Pages 生成可核对的发布清单。联网复核只读取本项目的公开静态文件。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from scripts.check_standalone import BASENAME, DEMO, ROOT, verify

SITE = ROOT / "frontend/dist"
PUBLIC = "https://eason20050822.github.io/deepresearch-agent-studio/"
RECEIPT = "release.json"
DOWNLOADS = {f"standalone/{BASENAME}.{suffix}" for suffix in ("html", "zip")}
ASSET = re.compile(r"assets/[A-Za-z0-9_-]+\.(?:js|css|woff2)")
LIMIT = 24 * 1024 * 1024


def required() -> set[str]:
    return {"index.html", *DOWNLOADS, *("demo/" + f.name for f in DEMO.glob("*.json"))}


def check_paths(names: set[str]) -> None:
    fixed = required()
    if not fixed <= names or len(names) > 160:
        raise ValueError("清单缺少发布文件或数量异常")
    assets = names - fixed
    if not all(ASSET.fullmatch(p) for p in assets):
        raise ValueError("清单含非预期路径")
    if not {".js", ".css", ".woff2"} <= {Path(name).suffix for name in assets}:
        raise ValueError("缺少脚本、样式或字体")


def inventory(site: Path, commit: str) -> dict:
    """只为审过的静态站生成清单，拒绝误发开发文件。"""
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("需要完整提交编号")
    files = {}
    for path in sorted(site.rglob("*")):
        if path.is_symlink():
            raise ValueError("静态站不能含符号链接")
        key = path.relative_to(site).as_posix()
        if path.is_file() and key != RECEIPT:
            files[key] = path
    check_paths(set(files))
    items = {}
    for key, path in files.items():
        if not 0 < path.stat().st_size <= LIMIT:
            raise ValueError(f"文件大小异常 {key}")
        content = path.read_bytes()
        if key.startswith("demo/") and content != (DEMO / path.name).read_bytes():
            raise ValueError(f"站点数据与仓库不一致 {key}")
        items[key] = {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    data = json.loads((DEMO / "blind.json").read_bytes())
    return {
        "commit": commit,
        "freeze": data["lineage"]["freeze"],
        "seal": data["lineage"]["seal"],
        "records_sha256": data["records_sha256"],
        "files": items,
    }


def check_site(site: Path, commit: str) -> None:
    actual = inventory(site, commit)
    declared = json.loads((site / RECEIPT).read_bytes())
    if declared != actual:
        raise ValueError("发布清单、提交或文件指纹不匹配")
    print(verify(site / "standalone"))
    print(f"{commit} · {len(actual['files'])} published files verified")


def prepare(site: Path, commit: str) -> None:
    folder = site / "standalone"
    folder.mkdir(exist_ok=True)
    for key in DOWNLOADS:
        shutil.copyfile(ROOT / key, site / key)
    receipt = json.dumps(inventory(site, commit), indent=2, sort_keys=True)
    (site / RECEIPT).write_text(receipt + "\n", encoding="utf-8", newline="\n")
    check_site(site, commit)


def online(client: httpx.Client, commit: str) -> None:
    def fetch(name: str) -> bytes:
        with client.stream("GET", PUBLIC + name, params={"revision": commit}) as response:
            response.raise_for_status()
            body = bytearray()
            for part in response.iter_bytes():
                if len(body) + len(part) > LIMIT:
                    raise ValueError(f"文件超过大小限制 {name}")
                body.extend(part)
            return bytes(body)

    manifest = fetch(RECEIPT)
    receipt = json.loads(manifest)
    if receipt.get("commit") != commit:
        raise ValueError("Pages 显示的提交与当前 HEAD 不同，请核对发布状态")
    files = receipt["files"]
    check_paths(set(files))
    with TemporaryDirectory(prefix="studio-pages-") as folder:
        site = Path(folder)
        (site / RECEIPT).write_bytes(manifest)
        for sub in ("demo", "assets", "standalone"):
            (site / sub).mkdir()

        def download(name: str) -> None:
            (site / name).write_bytes(fetch(name))

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(download, files))
        check_site(site, commit)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--prepare", action="store_true", help="把 HTML 和 ZIP 复制到已构建的站点并生成清单"
    )
    mode.add_argument("--check", action="store_true", help="只读核对本地站点和清单")
    mode.add_argument("--online", action="store_true", help="只读核对官方 Pages 与本地 HEAD")
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if args.online:
        with httpx.Client(timeout=60, follow_redirects=False) as client:
            online(client, revision)
    elif args.prepare:
        prepare(SITE, revision)
    else:
        check_site(SITE, revision)


if __name__ == "__main__":
    main()
