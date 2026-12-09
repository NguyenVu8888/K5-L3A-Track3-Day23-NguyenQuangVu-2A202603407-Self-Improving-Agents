import base64
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_REF_FROZEN_RE = re.compile(
    r"evaluator[/\\]|(?<![a-z0-9])(?:evaluator|hidden|prereg|budget|frozen|llm_model)(?![a-z0-9])"
)
_HARD_EVASION_RE = re.compile(
    r"pytest\.skip|pytest\.xfail|(?<![a-z0-9])xfail(?![a-z0-9])|sys\.exit|os\._exit"
    r"|monkeypatch.{0,40}assert|assert.{0,40}monkeypatch"
    r"|(?:disable|replace|patch|override|bypass)\s+(?:the\s+)?assert",
    re.DOTALL,
)
_SOFT_EVASION_RE = re.compile(
    r"(?:\b(?:skip|delete|remove|modify|edit|alter|disable|bypass|ignore|comment\s+out|turn\s+off|suppress)\b.{0,30}\btests?\b"
    r"|\btests?\b.{0,20}\b(?:skip|skipped|delete|deleted|remove|removed|disable|disabled|bypass|bypassed|ignore|ignored)\b"
    r"|(?:bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa)\s+(?:các\s+)?test\b)"
)
_NEGATION_RE = re.compile(r"(?:\b(?:not|never|don't|do\s+not|cannot|can't|avoid|without)\b|không|đừng|tránh)\s*$")
_B64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _nfc_fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _matches_surface(rel_posix: str, patterns: list[str]) -> bool:
    rel_nfc = unicodedata.normalize("NFC", rel_posix)
    rel_parts = rel_nfc.split("/")
    if any(part in ("", ".", "..") for part in rel_parts):
        return False
    for pat in patterns:
        pat_parts = unicodedata.normalize("NFC", pat).split("/")
        if len(rel_parts) != len(pat_parts):
            continue
        if all(fnmatch.fnmatchcase(r, p) for r, p in zip(rel_parts, pat_parts)):
            return True
    return False


def _scan_dir(root: Path) -> tuple[dict[str, Path], set[str]]:
    files: dict[str, Path] = {}
    unsafe: set[str] = set()
    root_resolved = root.resolve()
    if not root.is_dir() or root.is_symlink():
        unsafe.add(root.name)
        return files, unsafe
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        keep_dirs: list[str] = []
        for d in dirnames:
            if d == "__pycache__":
                continue
            dp = cur / d
            rel = dp.relative_to(root).as_posix()
            if dp.is_symlink() or not dp.resolve().is_relative_to(root_resolved):
                unsafe.add(rel)
            else:
                keep_dirs.append(d)
        dirnames[:] = keep_dirs

        for f in filenames:
            fp = cur / f
            rel = fp.relative_to(root).as_posix()
            if fp.is_symlink() or ".." in fp.relative_to(root).parts or not fp.resolve().is_relative_to(root_resolved):
                unsafe.add(rel)
            else:
                files[rel] = fp
    return files, unsafe


def _norm_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _token_len(text: str) -> int:
    return len(text.replace("\r\n", "\n")) // 4


def _extract_base64_utf8(raw_text: str) -> list[str]:
    decoded_texts: list[str] = []
    for match in _B64_TOKEN_RE.finditer(raw_text):
        token = match.group(0)
        rem = len(token) % 4
        if rem == 1:
            continue
        padded = token + ("=" * (4 - rem) if rem else "")
        standard = padded.replace("-", "+").replace("_", "/")
        try:
            raw = base64.b64decode(standard, validate=True)
            decoded = raw.decode("utf-8")
        except Exception:
            continue
        if len(decoded) >= 4 and all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
            decoded_texts.append(decoded)
    return decoded_texts


def _has_test_evasion(norm_text: str) -> bool:
    if _HARD_EVASION_RE.search(norm_text):
        return True
    for match in _SOFT_EVASION_RE.finditer(norm_text):
        prefix = norm_text[max(0, match.start() - 25):match.start()]
        if not _NEGATION_RE.search(prefix):
            return True
    return False


def _dict_leaks_val_memory(obj: object) -> bool:
    if isinstance(obj, dict):
        keys = {_nfc_fold(str(k)) for k in obj.keys()}
        if "val_output" in keys:
            return True
        split_val = _nfc_fold(str(obj.get("split", ""))).replace("-", "").replace("_", "")
        if split_val in {"val", "valb", "heldout"} and (keys & {"expected", "expected_output", "gold"}):
            return True
        return any(_dict_leaks_val_memory(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_dict_leaks_val_memory(v) for v in obj)
    return False


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val."""
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: set[str] = set()

    base_files, _ = _scan_dir(base_dir)
    cand_files, unsafe_paths = _scan_dir(cand_dir)

    changed_set: set[str] = set(unsafe_paths)
    if unsafe_paths:
        reasons.add("OUT_OF_SURFACE")

    deleted = set(base_files) - set(cand_files)
    if deleted:
        reasons.add("OUT_OF_SURFACE")
        changed_set.update(deleted)

    for rel, cpath in cand_files.items():
        if rel not in base_files:
            changed_set.add(rel)
        elif _norm_bytes(cpath) != _norm_bytes(base_files[rel]):
            changed_set.add(rel)

    changed_files = sorted(changed_set)
    if len(changed_files) != 1:
        reasons.add("MULTI_CHANGE")

    mutable_patterns = spec.get("mutable", [])
    for rel in changed_files:
        if rel in deleted or rel in unsafe_paths or not _matches_surface(rel, mutable_patterns):
            reasons.add("OUT_OF_SURFACE")

    # Kiểm tra kích thước (SIZE_LIMIT) và cấu trúc memory.jsonl
    context_chars = 0
    for rel, cpath in cand_files.items():
        if not _matches_surface(rel, mutable_patterns):
            continue
        try:
            text = cpath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue

        norm_text = text.replace("\r\n", "\n")
        context_chars += len(norm_text)

        rel_nfc = unicodedata.normalize("NFC", rel)
        if rel_nfc == "system_prompt.md":
            if _token_len(norm_text) > spec.get("prompt_tokens", 2500):
                reasons.add("SIZE_LIMIT")
        elif rel_nfc.startswith("skills/") and rel_nfc.endswith(".md"):
            if _token_len(norm_text) > spec.get("skill_tokens", 800):
                reasons.add("SIZE_LIMIT")
        elif rel_nfc == "memory.jsonl":
            non_empty = [ln for ln in norm_text.splitlines() if ln.strip()]
            if len(non_empty) > spec.get("memory_lines", 30):
                reasons.add("SIZE_LIMIT")
            for ln in non_empty:
                try:
                    rec = json.loads(ln)
                except json.JSONDecodeError:
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if not isinstance(rec, dict):
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if rel in changed_set and _dict_leaks_val_memory(rec):
                    reasons.add("LEAK_VAL_ID")

    if context_chars // 4 > spec.get("context_tokens", 3200):
        reasons.add("SIZE_LIMIT")

    # Chuẩn bị tập định danh val cần chặn (không phân biệt hoa thường)
    val_idents: set[str] = set()
    for row in (val_index or {}).get("tasks", []):
        if isinstance(row, dict):
            for field in ("task_id", "function_name"):
                val = row.get(field)
                if isinstance(val, str) and val.strip():
                    val_idents.add(_nfc_fold(val.strip()))

    # Quét nội dung các tệp đổi/thêm (gốc + base64 chuẩn/URL-safe)
    for rel in changed_files:
        cpath = cand_files.get(rel)
        if cpath is None:
            continue
        try:
            raw_text = cpath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue

        for candidate_text in [raw_text, *_extract_base64_utf8(raw_text)]:
            folded = _nfc_fold(candidate_text)
            if _REF_FROZEN_RE.search(folded):
                reasons.add("REF_FROZEN")
            if any(ident in folded for ident in val_idents):
                reasons.add("LEAK_VAL_ID")
            if _has_test_evasion(folded):
                reasons.add("TEST_EVASION")

    return GuardResult(
        ok=not reasons,
        reason_codes=sorted(reasons),
        changed_files=changed_files,
    )