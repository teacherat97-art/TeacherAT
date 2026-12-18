"""Offline validation of TeacherAT routes, Jinja templates, and download data."""
import os, re, sys
from pathlib import Path
from flask import render_template
from markupsafe import escape

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite://")

from app import (
    LESSON_CONTENT_GRADES,
    TEACHER_AT_RELEASES,
    app,
    find_lesson_content_for_imported_lesson,
    find_imported_lesson_location,
    load_imported_curriculum,
    load_lesson_content,
    load_lesson_content_index,
    lesson_content_matches_imported_index,
)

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
    for path in ["/TeacherAT", "/teacherat", "/", "/login", "/payment-terms", "/lesson-content"]:
        resp = client.get(path)
        if resp.status_code != 200:
            errors.append(f"GET {path} -> {resp.status_code}")
        else:
            body = resp.get_data(as_text=True)
            if "غير محدد" in body:
                errors.append(f"{path} renders unknown-size text")
    curriculum_response = client.get("/english-foundation/curriculum", follow_redirects=False)
    if (
        curriculum_response.status_code != 302
        or "/login" not in curriculum_response.headers.get("Location", "")
    ):
        errors.append("English foundation curriculum should require login")
    public_curriculum_response = client.get("/static/english_foundation/teacherat_a0_c2.html")
    if public_curriculum_response.status_code != 404:
        errors.append("English foundation curriculum is still publicly served from static")
    curriculum_view = app.view_functions.get("english_foundation_curriculum")
    if not curriculum_view or not hasattr(curriculum_view, "__wrapped__"):
        errors.append("English foundation curriculum route is missing its login guard")
    else:
        with app.test_request_context("/english-foundation/curriculum"):
            curriculum_file_response = curriculum_view.__wrapped__()
            if curriculum_file_response.status_code != 200:
                errors.append("English foundation curriculum file did not serve successfully")
            if curriculum_file_response.headers.get("Cache-Control") != "private, no-store":
                errors.append("English foundation curriculum response is cacheable")
            curriculum_file_response.close()
    with app.test_request_context("/content/foundation"):
        foundation_page = render_template(
            "foundation/index.html",
            levels=[],
            is_admin=False,
        )
    if "url_for" in foundation_page or "120 درسًا" not in foundation_page:
        errors.append("Foundation page does not link to the 120-lesson curriculum")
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

    base_template = (Path(app.root_path) / "templates" / "base.html").read_text(encoding="utf-8")
    registered_endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}
    for endpoint in re.findall(r"url_for\(['\"]([^'\"]+)", base_template):
        if endpoint not in registered_endpoints:
            errors.append(f"base.html references missing endpoint: {endpoint}")

    for grade_id in sorted(LESSON_CONTENT_GRADES):
        index = load_lesson_content_index(grade_id) or {}
        curriculum = load_imported_curriculum(grade_id)
        if not index or not curriculum:
            errors.append(f"{grade_id}: lesson index or imported curriculum is missing")
            continue
        for lesson in curriculum["lessons"]:
            lesson_id = str(lesson.get("lesson_id") or "")
            location = find_imported_lesson_location(grade_id, lesson_id)
            if not location:
                errors.append(f"{grade_id}/{lesson_id}: imported lesson is not linked in index")
                continue
            term, unit, indexed_lesson = location
            payload = load_lesson_content(grade_id, lesson_id)
            if payload:
                payload_curriculum = payload.get("curriculum") or {}
                payload_term = payload_curriculum.get("term") or {}
                payload_unit = payload_curriculum.get("sequence_or_unit") or {}
                if (
                    str(payload_term.get("id")) != str(term.get("term_id"))
                    or str(payload_unit.get("id")) != str(unit.get("unit_id"))
                    or not lesson_content_matches_imported_index(payload, indexed_lesson)
                ):
                    payload = None
            if not payload:
                payload = find_lesson_content_for_imported_lesson(
                    grade_id, term, unit, indexed_lesson
                )
            if payload:
                if not lesson_content_matches_imported_index(payload, indexed_lesson):
                    errors.append(f"{grade_id}/{lesson_id}: rich lesson title does not match index")
            else:
                with app.test_request_context(
                    f"/lesson-content/{grade_id}/{term['term_id']}/{unit['unit_id']}/{lesson_id}"
                ):
                    rendered = render_template(
                        "lesson_content_imported.html",
                        lesson_data=lesson,
                        grade_id=grade_id,
                    )
                title = lesson.get("title_ar") or lesson.get("title_en")
                if not title or str(escape(title)) not in rendered:
                    errors.append(f"{grade_id}/{lesson_id}: imported fallback lesson did not render")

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
