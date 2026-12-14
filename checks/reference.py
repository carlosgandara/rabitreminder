"""Check the staged release against the reviewed comparison."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

REQUIRED = {"Registration", "Login", "Profile", "Navigation", "Database", "Deployment", "Time zone", "Import", "Report"}


def fingerprint():
    entries = subprocess.check_output(["git", "ls-files", "--stage", "-z"]).split(b"\0")
    return hashlib.sha256(b"\0".join(e for e in entries if e.split(b"\t")[-1] not in (b"REFERENCE-COMPARISON.md", b"INDEPENDENT-REVIEW.md"))).hexdigest()


def validate(review, tree, profile):
    errors = []
    if not re.search(r"Reference revision `RabbitDot@[0-9a-f]{40}`", review):
        errors.append("Missing RabbitDot reference revision")
    if tree is not None and f"Reviewed tree `{tree}`" not in review:
        errors.append("Review missing or stale for this release tree")
    seen = set()
    for line in review.splitlines():
        if not line.startswith("|") or line.startswith(("| Feature |", "| ---")):
            continue
        fields = [field.strip() for field in line.strip("|").split("|")]
        if len(fields) != 7 or any(x.lower() in {"", "-", "todo", "tbd", "pending"} for x in fields):
            errors.append("Incomplete comparison row")
            continue
        name, source, reused, difference, decision, evidence, test = fields
        if name in seen:
            errors.append(f"Duplicate row for {name}")
        seen.add(name)
        if decision not in {"requested", "approved", "unchanged"}:
            errors.append(f"{name} has an unresolved difference")
        if decision == "unchanged" and difference != "none":
            errors.append(f"{name} declares a difference without approval")
        if decision in {"requested", "approved"} and (
                not evidence.startswith("User ") or not set(difference.split(", ")) <=
                {"reminders", "brand", "isolation"}):
            errors.append(f"{name} needs user authorization evidence")
        if not Path(reused).is_file() or not Path(test).is_file() or not test.startswith(("tests/", ".github/workflows/")):
            errors.append(f"{name} needs implementation and test files")
    for name in sorted(REQUIRED - seen):
        errors.append(f"Missing comparison for {name}")
    if re.search(r"""name\s*=\s*["']zone["']|Use device zone""", profile, re.I):
        errors.append("Manual profile time zone is absent from RabbitDot")
    return errors


def review_errors(record, candidate, comparison):
    required = ["Reviewer: independent_review", "Decision: pass", "Source: " + candidate,
                "Comparison: " + comparison, "Open blockers: none"]
    return [f"Missing or stale review field {line.split(':')[0]}"
            for line in required if line not in record.splitlines()]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def source_checks():
    from shared import shared_sources
    baseline = json.loads(Path("checks/baseline.json").read_text())
    errors = []
    for name, text in shared_sources(Path("."), False).items():
        if digest(text) != baseline["shared"].get(name):
            errors.append(f"RabbitDot shared implementation changed in {name}")
    for name, expected in baseline["protected"].items():
        if digest(Path(name).read_text(encoding="utf8")) != expected:
            errors.append(f"Unreviewed implementation change in {name}")
    return errors


if __name__ == "__main__":
    tree = None if sys.argv[1:] == ["--development"] else fingerprint()
    if sys.argv[1:] == ["--fingerprint"]:
        print(tree)
        sys.exit(0)
    for name in ("APPROVED-DIFFERENCES.md", "ERROR-SOLUTIONS.md", "docs/error-solutions.md", "REFERENCE-COMPARISON.md"):
        if not Path(name).is_file() or not Path(name).read_text(encoding="utf8").strip():
            sys.exit(f"Missing release evidence in {name}")
    errors = validate(Path("REFERENCE-COMPARISON.md").read_text(encoding="utf8"), tree,
                      Path("templates/profile.html").read_text(encoding="utf8"))
    errors.extend(source_checks())
    comparison = digest(Path("REFERENCE-COMPARISON.md").read_text(encoding="utf8"))
    review = Path("INDEPENDENT-REVIEW.md")
    if tree is not None:
        errors.extend(review_errors(review.read_text(encoding="utf8") if review.exists() else "", tree, comparison))
    print("Source:", tree)
    print("Comparison:", comparison)
    for error in errors:
        print(error)
    sys.exit(int(bool(errors)))
