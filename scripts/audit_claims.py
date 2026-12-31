"""本机声明审校命令。默认载入明确标记的虚构练习，不计入任何实验成绩。"""

import argparse
import asyncio
import json
from pathlib import Path

from backend.claims.manual import ResearchPacket, ReviewPacket, audit_packet, research_packet

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/claim_audit.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default=EXAMPLE, type=Path)
    parser.add_argument("--json", action="store_true", help="完整二部图与覆盖证书")
    parser.add_argument("--research", action="store_true", help="从规划开始，不使用已有草稿")
    parser.add_argument("--real", action="store_true", help="显式将问题和检索材料发送至配置的模型")
    args = parser.parse_args()
    if args.real and not args.research:
        parser.error("--real 只能和 --research 一起使用")
    data = json.loads(args.input.read_bytes())
    if args.research:
        data.pop("draft", None)
        result = asyncio.run(research_packet(ResearchPacket.model_validate(data), real=args.real))
    else:
        result = asyncio.run(audit_packet(ReviewPacket.model_validate(data)))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if args.input == EXAMPLE:
            print("教学用虚构资料，仅演示机制。")
        print(result["report"])
        print(result["graph"]["labels"])


if __name__ == "__main__":
    main()
