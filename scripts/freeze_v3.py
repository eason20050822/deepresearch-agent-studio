"""预注册清单。打标前封存输入代码，开测时检查 Git 顺序与所有文件指纹。"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from backend.eval.v3.data import DATA, ROOT, TAG

MANIFEST = ROOT / "backend/eval/v3_freeze.json"
INPUTS = ("corpus.json", "questions.json", "gold.json", "sources.json")


def checksum(raw: bytes) -> str:
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def protected() -> list[str]:
    # 前端、静态导出、文档渲染器不参与推理或判分，不能影响协议。
    files = {
        "requirements.txt",
        "requirements-dev.txt",
        "docs/V3_PROTOCOL.md",
        "examples/claim_audit.json",
        "scripts/audit_claims.py",
        "backend/main.py",
        "backend/service.py",
        "backend/examples.py",
        "scripts/run_blind_v3.py",
        "scripts/gpu_lock.py",
        "scripts/freeze_v3.py",
        "scripts/local_llama.py",
        "scripts/__init__.py",
        "backend/__init__.py",
        "backend/models.py",
        "backend/privacy.py",
        "backend/eval/__init__.py",
        "backend/eval/metrics.py",
        "backend/eval/real_protocol.py",
        "backend/eval/real_eval.py",
        "backend/eval/hop.py",
        "backend/eval/run_benchmark.py",
        "backend/eval/run_hop_ablation.py",
        "backend/eval/strategies.py",
        "backend/eval/diagnostics.py",
        "backend/eval/dataset.json",
        "backend/eval/hop_challenge.json",
        "backend/eval/hop_corpus.json",
    }
    for domain in ("claims", "core", "llm", "observability", "rag", "storage", "tools", "eval/v3"):
        files.update(
            p.relative_to(ROOT).as_posix() for p in (ROOT / "backend" / domain).rglob("*.py")
        )
    files.update(p.relative_to(ROOT).as_posix() for p in (ROOT / "backend/data").glob("*.json"))
    files.update(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("test_v3_*.py"))
    return sorted(files)


def manifest() -> dict:
    return {
        "tag": TAG,
        "algorithm": "SHA-256, LF",
        "files": {p: checksum((ROOT / p).read_bytes()) for p in protected()},
    }


def verify_code() -> str:
    raw = MANIFEST.read_bytes()
    frozen = json.loads(raw)
    actual = manifest()
    if actual != frozen:
        changed = [
            name
            for name in set(actual["files"]) | set(frozen["files"])
            if actual["files"].get(name) != frozen["files"].get(name)
        ]
        raise ValueError(f"冻结协议不一致，禁止推理或冒用本次归档 {sorted(changed)}")
    return checksum(raw)


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def input_hashes() -> dict:
    return {p: checksum((DATA / p).read_bytes()) for p in INPUTS}


def lineage() -> dict:
    """强制正式数据晚于冻结标签，且工作文件与两次提交完全一致。"""
    sha = verify_code()
    frozen = _git("rev-parse", "--verify", f"refs/tags/{TAG}^{{commit}}").decode().strip()
    if _git("ls-tree", "-r", "--name-only", frozen, "--", _rel(DATA)):
        raise ValueError("标签中不能出现任何正式盲测数据")
    if sha != checksum(_git("show", f"{frozen}:{_rel(MANIFEST)}")):
        raise ValueError("本地清单不匹配冻结标签")
    paths = [_rel(DATA / p) for p in INPUTS]
    sealed = _git("log", "-1", "--format=%H", "--", *paths).decode().strip()
    if not sealed or frozen == sealed:
        raise ValueError("题集尚未单独提交")
    _git("merge-base", "--is-ancestor", frozen, sealed)
    _git("merge-base", "--is-ancestor", sealed, "HEAD")
    _git("diff", "--exit-code", "--quiet", frozen, "--", *protected())
    checks = input_hashes()
    for name, file in zip(INPUTS, paths, strict=True):
        if checksum(_git("show", f"{sealed}:{file}")) != checks[name]:
            raise ValueError(f"{file} 与提交不一致")
    return {"tag": TAG, "freeze": frozen, "seal": sealed, "manifest": sha, "inputs": checks}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--seal-code", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--check-history", action="store_true")
    args = parser.parse_args()
    if args.seal_code:
        if DATA.exists() or _git("tag", "--list", TAG):
            raise ValueError("已有题集或冻结标签，不能事后改写清单")
        result = manifest()
        with MANIFEST.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    if args.check_history:
        print(json.dumps(lineage(), indent=2))
    print(f"Verified {len(protected())} protected files · {verify_code()}")


if __name__ == "__main__":
    main()
