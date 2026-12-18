"""Offline validation of TeacherAT routes, Jinja templates, and download data."""
import os, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import g, render_template
from markupsafe import escape

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite://")

from app import (
    ADMIN_EMAIL_INTERNAL,
    FOUNDATION_COURSE_ACCESS_ID,
    LESSON_CONTENT_GRADES,
    TEACHER_AT_RELEASES,
    app,
    issue_peak_race_activation_code,
    normalize_student_grade,
    find_lesson_content_for_imported_lesson,
    find_imported_lesson_location,
    load_imported_curriculum,
    load_lesson_content,
    load_lesson_content_index,
    lesson_content_matches_imported_index,
    redeem_peak_race_activation_code,
)
from models import db, EducationalAccessRequest, PeakRaceActivationCode, StudentProfile, User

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
    with app.test_request_context("/content/foundation"):
        foundation_page = render_template(
            "foundation/index.html",
            levels=[],
            is_admin=False,
        )
    if "url_for" in foundation_page or "120 درسًا" not in foundation_page or "1000 دج" not in foundation_page:
        errors.append("Foundation page does not link to the priced 120-lesson curriculum")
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

# 4) Peak Race subscription-code and route checks
with app.app_context():
    admin = User(role="admin", email=ADMIN_EMAIL_INTERNAL)
    admin.set_password("temporary-test-password")
    student = User(role="student", email="peak-race-student@example.test")
    student.set_password("temporary-test-password")
    student.student_profile = StudentProfile(
        full_name="Peak Race Test Student",
        grade="1AM",
        parent_name="Test Parent",
        parent_phone="0000000000",
    )
    db.session.add_all([admin, student])
    db.session.commit()

    if normalize_student_grade("1AM") != "1MS" or normalize_student_grade("4AM") != "4MS":
        errors.append("AM grade aliases do not map to the existing MS grade IDs")

    code_record, raw_code = issue_peak_race_activation_code("1AM", admin.id)
    redeemed_access, redemption_error = redeem_peak_race_activation_code(
        student,
        "1MS",
        raw_code,
    )
    if not redeemed_access or redemption_error:
        errors.append("Valid Peak Race activation code was not accepted")
    else:
        if redeemed_access.price_dzd != 1000 or redeemed_access.payment_method != "activation_code":
            errors.append("Peak Race activation did not record its subscription terms")
        if (redeemed_access.expires_at - redeemed_access.starts_at).days != 31:
            errors.append("Peak Race activation did not grant 31 days")
    if code_record.code_digest == raw_code:
        errors.append("Peak Race activation code was stored in plaintext")
    if not code_record.is_redeemed:
        errors.append("Peak Race activation code redemption was not recorded")
    reused_access, _ = redeem_peak_race_activation_code(student, "1MS", raw_code)
    if reused_access:
        errors.append("A redeemed Peak Race activation code was accepted twice")

    wrong_grade_record, wrong_grade_code = issue_peak_race_activation_code("3AP", admin.id)
    wrong_grade_access, _ = redeem_peak_race_activation_code(
        student,
        "1MS",
        wrong_grade_code,
    )
    if wrong_grade_access or wrong_grade_record.is_redeemed:
        errors.append("Peak Race code could be redeemed for the wrong grade")

    unauthenticated_client = app.test_client()
    locked_response = unauthenticated_client.get("/games/peak-race/3AP/")
    if locked_response.status_code != 403:
        errors.append(
            f"Peak Race game route returned {locked_response.status_code} for an unauthenticated visitor"
        )
    if unauthenticated_client.get("/static/games/peak_race/index.html").status_code != 404:
        errors.append("Peak Race game assets are directly available under static")
    if unauthenticated_client.get("/games").status_code != 200:
        errors.append("Games page failed to render with the Peak Race card")

    foundation_admin_client = app.test_client()
    with foundation_admin_client.session_transaction() as browser_session:
        browser_session["_user_id"] = str(admin.id)
        browser_session["_fresh"] = True
    g.__dict__.pop("_login_user", None)
    admin_curriculum_response = foundation_admin_client.get("/english-foundation/curriculum")
    if admin_curriculum_response.status_code != 200:
        errors.append("Admin should access the English foundation curriculum without a subscription")
    else:
        admin_curriculum_body = admin_curriculum_response.get_data(as_text=True)
        if (
            admin_curriculum_response.headers.get("Cache-Control") != "private, no-store"
            or "text/html" not in admin_curriculum_response.headers.get("Content-Type", "")
        ):
            errors.append("Admin curriculum response is not a private HTML document")
        if "A0 - C2" not in admin_curriculum_body or "120 درساً" not in admin_curriculum_body:
            errors.append("Admin curriculum route did not serve the supplied 120-lesson HTML")
    admin_curriculum_response.close()

    g.__dict__.pop("_login_user", None)
    auth_client = app.test_client()
    with auth_client.session_transaction() as browser_session:
        browser_session["_user_id"] = str(admin.id)
        browser_session["_fresh"] = True
    admin_codes_response = auth_client.get("/admin/peak-race-codes")
    if admin_codes_response.status_code != 200:
        errors.append("Primary admin cannot open the Peak Race code manager")
    with auth_client.session_transaction() as browser_session:
        csrf = browser_session.get("_teacherat_csrf", "")
    issued_response = auth_client.post(
        "/admin/peak-race-codes",
        data={"csrf_token": csrf, "grade_id": "3AP"},
        follow_redirects=True,
    )
    if issued_response.status_code != 200 or "انسخ الرمز الآن" not in issued_response.get_data(as_text=True):
        errors.append("Primary admin could not issue a Peak Race activation code")

    _, route_activation_code = issue_peak_race_activation_code("1AM", admin.id)
    student_client = app.test_client()
    with student_client.session_transaction() as browser_session:
        browser_session["_user_id"] = str(student.id)
        browser_session["_fresh"] = True
    g.__dict__.pop("_login_user", None)
    locked_curriculum_response = student_client.get("/english-foundation/curriculum")
    if locked_curriculum_response.status_code != 403:
        errors.append("Unsubscribed student accessed the English foundation curriculum")
    elif f"/educational-access/{FOUNDATION_COURSE_ACCESS_ID}" not in locked_curriculum_response.get_data(as_text=True):
        errors.append("Foundation curriculum lock does not link to its subscription checkout")
    payment_form_response = student_client.get(
        f"/educational-access/{FOUNDATION_COURSE_ACCESS_ID}"
    )
    payment_form_body = payment_form_response.get_data(as_text=True)
    if payment_form_response.status_code != 200 or "1000" not in payment_form_body or "31 يومًا" not in payment_form_body:
        errors.append("Foundation course subscription checkout does not show 1000 DZD for 31 days")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    foundation_access = EducationalAccessRequest(
        user_id=student.id,
        grade_id=FOUNDATION_COURSE_ACCESS_ID,
        status="active",
        price_dzd=1000,
        starts_at=now,
        expires_at=now + timedelta(days=31),
    )
    db.session.add(foundation_access)
    db.session.commit()
    paid_curriculum_response = student_client.get("/english-foundation/curriculum")
    if paid_curriculum_response.status_code != 200:
        errors.append("Student with active foundation-course subscription could not access the curriculum")
    paid_curriculum_response.close()
    foundation_access.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    db.session.commit()
    expired_curriculum_response = student_client.get("/english-foundation/curriculum")
    if expired_curriculum_response.status_code != 403:
        errors.append("Expired foundation-course subscription still grants access")

    activation_form = student_client.get("/games/peak-race/activate")
    if activation_form.status_code != 200:
        errors.append("Student could not open the Peak Race activation form")
    with student_client.session_transaction() as browser_session:
        csrf = browser_session.get("_teacherat_csrf", "")
    activation_response = student_client.post(
        "/games/peak-race/activate",
        data={"csrf_token": csrf, "code": route_activation_code},
    )
    if activation_response.status_code != 200 or "تم التفعيل" not in activation_response.get_data(as_text=True):
        errors.append("Student could not activate a valid Peak Race code through the site")
    player_response = student_client.get("/games/peak-race/1MS/")
    if player_response.status_code != 503:
        errors.append(
            f"Activated Peak Race route returned {player_response.status_code}; expected missing-web-build 503"
        )

if errors:
    print("FAILURES:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("ALL TEACHERAT CHECKS PASSED")
