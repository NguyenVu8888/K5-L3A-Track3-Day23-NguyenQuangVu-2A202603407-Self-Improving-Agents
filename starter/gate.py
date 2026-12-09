import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ."""
    if not isinstance(base, list) or not isinstance(cand, list) or not isinstance(lock, dict):
        raise EvidenceError("Đầu vào bằng chứng hoặc khóa không hợp lệ")

    tasks = lock.get("tasks")
    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Khóa thiếu danh sách tasks")

    for req_key in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"):
        if not isinstance(lock.get(req_key), str) or not lock[req_key]:
            raise EvidenceError(f"Khóa thiếu trường {req_key}")

    expected_ids = set(tasks.keys())
    branch_maps: dict[str, dict[str, dict]] = {}
    run_conditions: set[tuple] = set()

    for label, rows, expected_config in (
        ("v0", base, lock["base_hash"]),
        ("v1", cand, lock["cand_hash"]),
    ):
        by_id: dict[str, dict] = {}
        for row in rows:
            try:
                TraceRow.from_dict(row)
            except Exception as exc:
                raise EvidenceError(f"Dòng trace {label} sai schema: {exc}") from exc

            if row["split"] != "val":
                raise EvidenceError(f"Nhánh {label} chứa split không phải val: {row['split']}")
            if row["version"] != label:
                raise EvidenceError(f"Sai version ở nhánh {label}: {row['version']}")
            if row["config_hash"] != expected_config:
                raise EvidenceError(f"config_hash nhánh {label} không khớp lock")
            if row["evaluator_hash"] != lock["evaluator_hash"]:
                raise EvidenceError(f"evaluator_hash nhánh {label} không khớp lock")
            if row["budget_hash"] != lock["budget_hash"]:
                raise EvidenceError(f"budget_hash nhánh {label} không khớp lock")
            if row["lock_hash"] != lock["lock_hash"]:
                raise EvidenceError(f"lock_hash nhánh {label} không khớp lock")

            tid = row["task_id"]
            if tid in by_id:
                raise EvidenceError(f"Trùng task_id trong nhánh {label}: {tid}")
            if tid not in tasks:
                raise EvidenceError(f"task_id ngoài tập đã khóa ở nhánh {label}: {tid}")

            meta = tasks[tid]
            if (
                row["task_hash"] != meta["sha256"]
                or row["family"] != meta["family"]
                or row["protected"] is not meta["protected"]
            ):
                raise EvidenceError(f"Metadata tác vụ không khớp lock: {tid}")

            call_ids = row["usage"]["call_ids"]
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")

            run_conditions.add((row["mode"], row["model"], row["seed"], row["run_id"]))
            by_id[tid] = row

        if set(by_id.keys()) != expected_ids:
            raise EvidenceError(f"Tập task_id nhánh {label} thiếu hoặc không khớp lock")
        branch_maps[label] = by_id

    if len(run_conditions) != 1:
        raise EvidenceError("Hai nhánh không cùng điều kiện đo (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        v0_expected = 2 * i if i % 2 == 0 else 2 * i + 1
        v1_expected = 2 * i + 1 if i % 2 == 0 else 2 * i
        if (
            branch_maps["v0"][tid]["pair_order"] != v0_expected
            or branch_maps["v1"][tid]["pair_order"] != v1_expected
        ):
            raise EvidenceError(f"Thứ tự ghép cặp pair_order không hợp lệ tại {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp."""
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}

    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_map.keys()):
        b_row = base_map[tid]
        c_row = cand_map[tid]
        p0 = bool(b_row["passed"])
        p1 = bool(c_row["passed"])
        is_prot = tid in protected

        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({
                "task_id": tid,
                "family": b_row["family"],
                "direction": "b",
                "protected": is_prot,
            })
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({
                "task_id": tid,
                "family": b_row["family"],
                "direction": "c",
                "protected": is_prot,
            })
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía."""
    if (
        isinstance(b, bool)
        or isinstance(c, bool)
        or not isinstance(b, int)
        or not isinstance(c, int)
        or b < 0
        or c < 0
    ):
        raise ValueError("b và c phải là số nguyên không âm")

    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(m, i) for i in range(k + 1))
    return min(1.0, 2.0 * tail / (2 ** m))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do."""
    reasons: list[str] = []

    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Mức tăng ròng b - c = {net_gain} nhỏ hơn ngưỡng min_net_gain = {prereg['min_net_gain']}")

    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng max_broken = {prereg['max_broken']}")

    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Số bài protected bị hỏng c_protected = {stats['c_protected']} "
            f"vượt ngưỡng max_protected_broken = {prereg['max_protected_broken']}"
        )

    if stats["critical"] > prereg["max_critical"]:
        reasons.append(
            f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt ngưỡng max_critical = {prereg['max_critical']}"
        )

    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng "
            f"max_token_increase_pct = {prereg['max_token_increase_pct']}%"
        )

    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p = {stats['p_value']:.4f} vượt mức ý nghĩa alpha = {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []