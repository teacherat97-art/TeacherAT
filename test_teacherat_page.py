"""Offline validation of TeacherAT routes, Jinja templates, and download data."""
import os, re, sys

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite://")

from app import app, TEACHER_AT_RELEASES

EXPECTED_SIZES = {
    "TeacherAT_Primary_Teacher_Setup_v1.0.exe": "2.41 MB",
    "TeacherAT_Middle_Teacher_Setup_v1.0.exe": "2.46 MB",
    "TeacherAT_Student_3AP_Setup_v1.0.exe": "2.37 MB",
    "TeacherAT_Student_4AP_Setup_v1.0.exe": "2.38 MB",
    "TeacherAT_Student_5AP_Setup_v1.0.exe": "2.38 MB",
    "TeacherAT_Student_1AM_Setup_v1.0.exe": "2.37 MB",
    "TeacherAT_Student_2AM_Setup_v1.0.exe": "2.38 MB",
    "TeacherAT_Student_3AM_Setup_v1.0.exe": "2.38 MB",
    "TeacherAT_Student_4AM_Setup_v1.0.exe": "2.39 MB",
}

EXPECTED = {
    "primary_teacher": ("TeacherAT_Primary_Teacher_Setup_v1.0.exe", ("3AP", "4AP", "5AP")),
    "middle_teacher": ("TeacherAT_Middle_Teacher_Setup_v1.0.exe", ("1AM", "2AM", "3AM", "4AM")),
    "student_3ap": ("TeacherAT_Student_3AP_Setup_v1.0.exe", ("3AP",)),
    "student_4ap": ("TeacherAT_Student_4AP_Setup_v1.0.exe", ("4AP",)),
    "student_5ap": ("TeacherAT_Student_5AP_Setup_v1.0.exe", ("5AP",)),
    "student_1am": ("TeacherAT_Student_1AM_Setup_v1.0.exe", ("1AM",)),
    "student_2am": ("TeacherAT_Student_2AM_Setup_v1.0.exe", ("2AM",)),
    "student_3am": ("TeacherAT_Student_3AM_Setup_v1.0.exe", ("3AM",)),
    "student_4am": ("TeacherAT_Student_4AM_Setup_v1.0.exe", ("4AM",)),
}

errors = []

# 1) Release catalogue validation
assert len(TEACHER_AT_RELEASES) == 9, f"expected 9 releases, got {len(TEACHER_AT_RELEASES)}"
for release in TEACHER_AT_RELEASES:
    key = release["key"]
    if key not in EXPECTED:
        errors.append(f"unexpected key {key}")
        continue
    expected_filename, expected_grades = EXPECTED[key]
    if release["filename"] != expected_filename:
        errors.append(f"{key}: filename {release['filename']!r}")
    if release["download_url"] != f"https://github.com/teacherat97-art/TeacherAT/releases/download/v1.0.0/{expected_filename}":
        errors.append(f"{key}: bad url {release['download_url']}")
    if tuple(release["grade_codes"]) != expected_grades:
        errors.append(f"{key}: grades {release['grade_codes']}")
    size = release["file_size"]
    expected_size = EXPECTED_SIZES.get(release["filename"])
    if not size or size != expected_size:
        errors.append(f"{key}: file_size {size!r} != verified {expected_size!r}")
    if any(bad in size.lower() for bad in ("unknown", "n/a")):
        errors.append(f"{key}: bad file_size {size!r}")

# 2) Route + template rendering checks
client = app.test_client()
with app.app_context():
    for path in ["/TeacherAT", "/teacherat", "/", "/login", "/payment-terms"]:
        resp = client.get(path)
        if resp.status_code != 200:
            errors.append(f"GET {path} -> {resp.status_code}")
        else:
            body = resp.get_data(as_text=True)
            if "غير محدد" in body:
                errors.append(f"{path} renders unknown-size text")
    body = client.get("/TeacherAT").get_data(as_text=True)
    for fragment in [
        "كراسة الدروس", "ta-downloads", "2.37 MB", "2.41 MB", "2.46 MB", "ABDELBASSET BACHIRI",
        "00799999002263427694", "wa.me/213559462344", "data-copy-rip",
        "teacher-at-audience", "Machine ID",
    ]:
        if fragment not in body:
            errors.append(f"/TeacherAT missing fragment: {fragment}")
    # pricing
    for price in ["2,500", "4,500", "6,000", "7,000", "3,000", "5,000", "6,500", "7,500"]:
        if price not in body:
            errors.append(f"/TeacherAT missing price {price}")

body_home = client.get("/").get_data(as_text=True)
if "url_for" in body_home:
    errors.append("/ home leaked unrendered Jinja")
if body_home.count("v1.0.0") < 7:
    errors.append("/ home missing student download links")

# 3) All 9 download URLs present on the TeacherAT page
links = set(re.findall(
    r"https://github\.com/teacherat97-art/TeacherAT/releases/download/v1\.0\.0/TeacherAT_\w+_Setup_v1\.0\.exe",
    body,
))
if len(links) != 9:
    errors.append(f"/TeacherAT exposes {len(links)} unique download links, expected 9")

if errors:
    print("FAILURES:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("ALL TEACHERAT CHECKS PASSED")
