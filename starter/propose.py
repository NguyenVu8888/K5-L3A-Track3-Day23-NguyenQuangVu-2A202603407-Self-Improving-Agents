import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata.
from harness.contracts import atomic_text
from harness.proposals import Proposal, parse_proposal, write_candidate_record

_EVENT_SUMMARY_KEYS = ("suite", "passed", "attempt", "failed_tags")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content."""
    if isinstance(max_cards, bool) or not isinstance(max_cards, int) or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm lỗi từ tập dev")
        for item in cluster.get("evidence") or []:
            if isinstance(item, dict) and item.get("split") not in (None, "dev"):
                raise ValueError("Evidence phải thuộc tập dev")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        events_summary: list[dict] = []
        for item in cluster.get("evidence") or []:
            ev = item.get("event", {}) if isinstance(item, dict) else {}
            if isinstance(ev, dict):
                events_summary.append({k: ev[k] for k in _EVENT_SUMMARY_KEYS if k in ev})
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids") or []),
            "events": events_summary,
        })

    cfg_root = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = cfg_root / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = cfg_root / "skills"
    if skills_dir.is_dir():
        for skill_file in sorted(skills_dir.glob("*.md")):
            if skill_file.is_file():
                config[f"skills/{skill_file.name}"] = skill_file.read_text(encoding="utf-8")
    memory_path = cfg_root / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": (
                "You are a reflection proposer. Inspect the dev failure cards and current v0 config, "
                "then return exactly one JSON object matching the Proposal schema with a single targeted change."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False, sort_keys=True),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir."""
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)

    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")
    if not isinstance(proposal.content, str) or not proposal.content.strip():
        raise ValueError("Nội dung đề xuất không được rỗng")

    kind = proposal.change_type
    target = proposal.target_file

    if kind == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        before = (base_dir / target).read_text(encoding="utf-8")
        after = proposal.content
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi rỗng")
    elif kind == "add_skill":
        if not re.fullmatch(r"skills/[\w-]+\.md", target):
            raise ValueError("Đường dẫn skill không hợp lệ")
        if (base_dir / target).exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        before = ""
        after = proposal.content
    elif kind == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ được ghi vào memory.jsonl")
        lines = [ln.strip() for ln in proposal.content.strip().splitlines() if ln.strip()]
        if not (1 <= len(lines) <= 5):
            raise ValueError("add_memory cần từ 1 đến 5 dòng JSON object")
        for ln in lines:
            if not isinstance(json.loads(ln), dict):
                raise ValueError("Mỗi dòng memory phải là JSON object")
        mem_path = base_dir / target
        before = mem_path.read_text(encoding="utf-8") if mem_path.is_file() else ""
        prefix = before if (not before or before.endswith("\n")) else (before + "\n")
        after = prefix + "\n".join(lines) + "\n"
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi rỗng")
    else:
        raise ValueError(f"change_type không hợp lệ: {kind}")

    shutil.copytree(base_dir, out_dir)
    atomic_text(out_dir / target, after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir