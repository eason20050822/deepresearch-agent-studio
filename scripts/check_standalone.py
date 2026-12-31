"""用独立的 ZIP 和 HTML 读取器验收双击包。也可传入从 Pages 下载的文件夹。"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "frontend/public/demo"
BASENAME = "DeepResearch-Studio"


class Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.policy = ""
        self.key = ""
        self.payload: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        options = dict(attrs)
        if tag == "meta" and options.get("http-equiv") == "Content-Security-Policy":
            if self.policy:
                raise ValueError("重复的 CSP")
            self.policy = options.get("content", "")
        if tag != "script":
            return
        if "src" in options:
            raise ValueError("禁止外置脚本")
        if options.get("type") == "module":
            self.key = "app"
        elif options.get("type") == "application/json":
            self.key = options.get("id", "")
        else:
            raise ValueError("非预期脚本")
        if not self.key or self.key in self.payload:
            raise ValueError("重复或未命名的数据块")
        self.payload[self.key] = ""

    def handle_data(self, data):
        if self.key:
            self.payload[self.key] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.key = ""


def inspect_zip(content: bytes, bundled: bytes) -> None:
    with ZipFile(BytesIO(bundled)) as archive:
        if archive.namelist() != [f"{BASENAME}.html"]:
            raise ValueError("压缩包应仅含根目录下的单个 HTML")
        entry = archive.infolist()[0]
        if entry.compress_type != ZIP_DEFLATED or entry.file_size != len(content):
            raise ValueError("压缩格式或解压后大小不匹配")
        if archive.read(entry) != content:
            raise ValueError("ZIP 中的文件与验收过的 HTML 不一致")


def verify(folder: Path, demo: Path = DEMO) -> str:
    content = (folder / f"{BASENAME}.html").read_bytes()
    bundled = (folder / f"{BASENAME}.zip").read_bytes()
    inspect_zip(content, bundled)
    reader = Reader()
    reader.feed(content.decode("utf-8"))
    reader.close()
    blocks = reader.payload
    module = blocks.pop("app").replace("\r\n", "\n").encode()
    signature = base64.b64encode(hashlib.sha256(module).digest()).decode()
    if reader.policy != (
        "default-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; "
        f"font-src data:; style-src 'unsafe-inline'; script-src 'sha256-{signature}'"
    ):
        raise ValueError("内联程序与 CSP 指纹不一致")
    notices = json.loads(blocks.pop("licenses"))
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    if notices["project"].replace("\r\n", "\n") != license_text or not notices["dependencies"]:
        raise ValueError("开源声明不完整")
    expected = {f"demo-{file.name}": file for file in demo.glob("*.json")}
    if (
        set(expected) != blocks.keys()
        or not {"demo-blind.json", "demo-blind-calls.json"} <= blocks.keys()
    ):
        raise ValueError("演示清单与静态目录不匹配")
    for key, path in expected.items():
        if json.loads(blocks[key]) != json.loads(path.read_bytes()):
            raise ValueError(f"内嵌数据与来源不一致 {path.name}")
    return (
        f"{len(blocks)} JSON · single HTML {len(content)} B · ZIP {len(bundled)} B\n"
        f"HTML SHA256 {hashlib.sha256(content).hexdigest()}\n"
        f"ZIP  SHA256 {hashlib.sha256(bundled).hexdigest()}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT / "standalone")
    print(verify(parser.parse_args().folder))
