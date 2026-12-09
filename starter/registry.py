import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh."""
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Phát hành yêu cầu version='v1' và approve=True")

    gate_report = Path(gate_report)
    lock = Path(lock)
    workspace = lock.parent.parent
    registry_dir = workspace / "versions"

    try:
        locked = candidate_lock.verify(workspace, lock)
    except Exception as exc:
        raise ReleaseBlocked(f"Xác minh lock hoặc PREREG thất bại: {exc}") from exc

    try:
        report = read_json(gate_report)
        expected_lock_hash = file_hash(lock)
    except Exception as exc:
        raise ReleaseBlocked(f"Không đọc được biên bản gate hoặc lock: {exc}") from exc

    if (
        not isinstance(report, dict)
        or report.get("decision") != "ACCEPT"
        or report.get("exit_code") != 0
        or report.get("lock_hash") != expected_lock_hash
        or report.get("cand_hash") != locked.get("cand_hash")
        or report.get("prereg_hash") != locked.get("prereg_hash")
    ):
        raise ReleaseBlocked("Biên bản gate không đạt ACCEPT hoặc không khớp lock/PREREG")

    cand_src = candidate_lock.candidate_path(workspace, locked["candidate"])
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp) / version
        try:
            shutil.copytree(cand_src, staged)
            state_path = staged / "state.json"
            state = read_json(state_path)
            if state.get("state_schema") != 1 or state.get("trace_schema") != 1:
                raise ReleaseBlocked("Schema state không tương thích")
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(state_path, state)
            snap_hash = tree_hash(staged)
        except ReleaseBlocked:
            raise
        except Exception as exc:
            raise ReleaseBlocked(f"Không chuẩn bị được snapshot ứng viên: {exc}") from exc

        smoke_res = smoke(staged, workspace)
        if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
            raise ReleaseBlocked(f"Smoke chưa đạt 3/3: {smoke_label(smoke_res)}")

        dest = registry_dir / version
        if dest.exists():
            if not dest.is_dir() or dest.is_symlink() or tree_hash(dest) != snap_hash:
                raise ReleaseBlocked("versions/v1 đã tồn tại với nội dung khác")
        else:
            shutil.copytree(staged, dest)

        write_json(registry_dir / f"{version}.sha256.json", {"snapshot_hash": snap_hash})
        snapshot(registry_dir, version)
        atomic_text(registry_dir / "ACTIVE", f"{version}\n")

    return {
        "active": version,
        "smoke": smoke_label(smoke_res),
        "snapshot_hash": snap_hash,
    }


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục."""
    registry_dir = Path(registry_dir)
    snap_path, state = snapshot(registry_dir, to)

    smoke_res = smoke(snap_path)
    if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
        raise ReleaseBlocked(f"Smoke bản đích chưa đạt 3/3: {smoke_label(smoke_res)}")

    active_path = registry_dir / "ACTIVE"
    current = active_path.read_text(encoding="utf-8").strip() if active_path.is_file() else ""
    if current != to:
        atomic_text(active_path, f"{to}\n")

    return {
        "active": to,
        "smoke": smoke_label(smoke_res),
        "state_restored": True,
        "state_sha256": file_hash(snap_path / "state.json"),
        "memory_sha256": state["memory_sha256"],
    }