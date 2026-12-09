import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError.
    """
    rows: list[dict] = []
    text = Path(path).read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("Mỗi dòng trace phải là một JSON object")
        if obj.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split='dev', nhận được: {obj.get('split')!r}")
        rows.append(obj)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    grouped: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Mỗi dòng trace phải là dict")
        if row.get("split") != "dev":
            raise SplitError(f"Chỉ chấp nhận split='dev', nhận được: {row.get('split')!r}")
        if row.get("passed", False):
            continue

        family = row.get("family")
        if not isinstance(family, str) or not family:
            continue

        events = [
            ev for ev in (row.get("events") or [])
            if isinstance(ev, dict) and ev.get("type") == "test_result"
        ]
        failed_tags = row.get("failed_tags") or []
        if failed_tags:
            tag = failed_tags[0]
        else:
            tag = next(
                (ev["failed_tags"][0] for ev in events if not ev.get("passed", True) and ev.get("failed_tags")),
                None,
            )
        if not tag:
            continue

        key = f"{family}:{tag}"
        bucket = grouped.setdefault(key, {
            "task_ids": set(),
            "failing_evidence": [],
            "other_evidence": [],
            "seen": set(),
        })
        task_id = row["task_id"]
        bucket["task_ids"].add(task_id)

        for ev in events:
            item = {"task_id": task_id, "split": "dev", "event": ev}
            sig = json.dumps(item, ensure_ascii=False, sort_keys=True)
            if sig in bucket["seen"]:
                continue
            bucket["seen"].add(sig)
            if not ev.get("passed", True):
                bucket["failing_evidence"].append(item)
            else:
                bucket["other_evidence"].append(item)

    clusters: list[Cluster] = []
    for key, bucket in grouped.items():
        task_ids = sorted(bucket["task_ids"])
        if len(task_ids) < min_size:
            continue
        evidence = list(bucket["failing_evidence"])
        if len(evidence) < 2:
            evidence.extend(bucket["other_evidence"])
        if len(evidence) < 2:
            continue
        evidence.sort(key=lambda x: (x["task_id"], str(x["event"].get("suite", "")), int(x["event"].get("attempt", 0))))
        clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence, hypothesis="", split="dev"))

    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters