"""验证公开下载的边界和一致性。测试不连接网络，不需要前端构建目录。"""

import base64
import hashlib
import io
import json
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest

from scripts import pages_release as release


@pytest.fixture
def site(tmp_path, monkeypatch):
    demo = tmp_path / "demo"
    demo.mkdir()
    monkeypatch.setattr(release, "DEMO", demo)
    messages = {
        "blind.json": {
            "lineage": {"freeze": "a" * 40, "seal": "b" * 40},
            "records_sha256": "a" * 64,
        },
        "blind-calls.json": {"test": True},
    }
    for name, body in messages.items():
        (demo / name).write_text(json.dumps(body), encoding="utf8")
    real_verify = release.verify
    # 这里以两段小记录替代完整的 15 份演示数据。HTML 和 ZIP 仍经完整校验流程。
    monkeypatch.setattr(release, "verify", lambda folder: real_verify(folder, demo))
    root = tmp_path / "dist"
    for directory in ("demo", "assets", "standalone"):
        (root / directory).mkdir(parents=True)
    for n in messages:
        (root / "demo" / n).write_bytes((demo / n).read_bytes())
    (root / "index.html").write_text('<div id="root"></div>', encoding="utf8")
    for asset in ("demo.js", "demo.css", "demo.woff2"):
        (root / "assets" / asset).write_bytes(b"file")
    script = "/* offline */"
    code = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; img-src data:; "
        f"font-src data:; style-src 'unsafe-inline'; script-src 'sha256-{code}'"
    )
    license_text = (release.ROOT / "LICENSE").read_text(encoding="utf8")
    tags = {"demo-" + n: v for n, v in messages.items()}
    tags["licenses"] = {"project": license_text, "dependencies": "test"}
    html = f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
    for name, value in tags.items():
        html += f'<script type="application/json" id="{name}">{json.dumps(value)}</script>'
    html += f'<script type="module">{script}</script>'
    zip_payload = io.BytesIO()
    with ZipFile(zip_payload, "w", compression=ZIP_DEFLATED) as output:
        output.writestr(release.BASENAME + ".html", html)
    files = root / "standalone" / release.BASENAME
    files.with_suffix(".html").write_bytes(html.encode())
    files.with_suffix(".zip").write_bytes(zip_payload.getvalue())
    commit = "f" * 40
    descriptor = release.inventory(root, commit)
    (root / release.RECEIPT).write_text(json.dumps(descriptor), encoding="utf8")
    return root, commit


def test_pages_picks_up_stale_builds_and_rejects_mixed_versions(site):
    root, commit = site
    release.check_site(root, commit)
    with pytest.raises(ValueError, match="不匹配"):
        release.check_site(root, "e" * 40)
    (root / "assets/demo.js").write_bytes(b"different")
    with pytest.raises(ValueError, match="不匹配"):
        release.check_site(root, commit)
    (root / "demo/blind-calls.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="数据与仓库不一致"):
        release.inventory(root, commit)


def test_only_verified_static_files_are_read(site):
    root, commit = site
    requested = []

    def fetch(request):
        assert request.method == "GET"
        assert request.url.params["revision"] in {commit, "d" * 40}
        path = str(request.url).split("?")[0].removeprefix(release.PUBLIC)
        requested.append(path)
        return httpx.Response(200, content=(root / path).read_bytes())

    with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
        release.online(client, commit)
        assert sorted(requested) == sorted(
            p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
        )
        requested.clear()
        with pytest.raises(ValueError, match="提交"):
            release.online(client, "d" * 40)
        assert requested == [release.RECEIPT]


@pytest.mark.parametrize(
    "path", [".env", "assets/../secret.js", "https://example.org/x.js", "assets/x.js?x"]
)
def test_public_receipt_cannot_select_other_paths(site, path):
    root, commit = site
    info = release.inventory(root, commit)
    info["files"][path] = {}
    with pytest.raises(ValueError, match="路径"):
        release.check_paths(set(info["files"]))
