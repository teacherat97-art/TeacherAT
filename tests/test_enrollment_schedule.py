import re
import unittest
import uuid

import app as teacherat
from flask import g
from models import db, ScheduleSlot, StudentProfile, User
from sqlalchemy import create_engine, text


class EnrollmentScheduleTests(unittest.TestCase):
    def setUp(self):
        self.app_context = teacherat.app.app_context()
        self.app_context.push()
        db.create_all()
        self.client = teacherat.app.test_client()
        self.created_emails = []
        self.created_slot_keys = []
        # Tests run against the development database, so start from a clean
        # binding state and restore whatever was linked before.
        self.saved_slot_links = [
            (slot.id, slot.student_profile_id) for slot in ScheduleSlot.query.all()
        ]
        ScheduleSlot.query.update(
            {ScheduleSlot.student_profile_id: None}, synchronize_session=False
        )
        db.session.commit()
        self.reset_registration_throttle()

    @staticmethod
    def reset_registration_throttle():
        """Clear the shared IP throttle so each test starts as a fresh visitor.

        The registration counter is persisted in the database (5 attempts per
        30 minutes per address), so a suite that registers several learners in a
        row would otherwise hit the limit.
        """
        try:
            db.session.execute(
                text("DELETE FROM teacherat_rate_limit WHERE identity LIKE 'register_student:%'")
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

    def tearDown(self):
        for email in self.created_emails:
            user = User.query.filter_by(email=email).first()
            if user:
                db.session.delete(user)
        if self.created_slot_keys:
            ScheduleSlot.query.filter(
                ScheduleSlot.slot_key.in_(self.created_slot_keys)
            ).delete(synchronize_session=False)
        db.session.commit()
        for slot_id, student_profile_id in self.saved_slot_links:
            slot = db.session.get(ScheduleSlot, slot_id)
            if slot is not None:
                slot.student_profile_id = student_profile_id
        db.session.commit()
        db.session.remove()
        self.app_context.pop()

    def create_student(self, full_name, track, grade, school_year=None, english_level=None):
        email = f"schedule-{uuid.uuid4().hex}@example.test"
        user = User(role="student", email=email, password_hash="test")
        student = StudentProfile(
            user=user,
            full_name=full_name,
            grade=grade,
            enrollment_track=track,
            school_year=school_year,
            english_level=english_level,
            parent_name="Test Parent",
            parent_phone="",
        )
        db.session.add(user)
        db.session.commit()
        self.created_emails.append(email)
        return user, student

    @staticmethod
    def csrf_token(response):
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            response.get_data(as_text=True),
        )
        if not match:
            raise AssertionError("Registration form did not render a CSRF token")
        return match.group(1)

    @staticmethod
    def authenticate(client, user):
        # setUp keeps one app context alive for the whole test, so Flask-Login's
        # cached user on ``g`` would otherwise leak from one test client to the
        # next one and render the wrong student's dashboard.
        g.pop("_login_user", None)
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True

    def test_schedule_seed_and_audience_filtering(self):
        # Assert the seeded timetable itself instead of the table's total row
        # count, so appointments added by an administrator are not a failure.
        seed_rows = teacherat.default_schedule_rows()
        active_keys = {
            slot.slot_key
            for slot in ScheduleSlot.query.filter_by(is_active=True).all()
        }
        self.assertEqual(len(seed_rows), 29)
        self.assertTrue(
            {row["slot_key"] for row in seed_rows} <= active_keys,
            "every seeded appointment must stay stored and active",
        )

        _school_user, school_student = self.create_student(
            "طالب السنة", "school_year", "2MS", school_year="2MS"
        )
        school_slots = teacherat.schedule_slots_for_student(school_student)
        self.assertEqual(
            {(slot.start_time, slot.school_year) for slot in school_slots},
            {("09:00", "2MS"), ("10:00", "2MS")},
        )
        self.assertTrue(all(slot.lesson_type == "group" for slot in school_slots))

        _english_user, english_student = self.create_student(
            "زكريا", "english_levels", "english_foundation_a0", english_level="A0"
        )
        individual_slots = teacherat.schedule_slots_for_student(english_student)
        self.assertEqual(
            {(slot.day_of_week, slot.start_time) for slot in individual_slots},
            {(0, "10:00"), (3, "18:00")},
        )
        self.assertTrue(all(slot.lesson_type == "individual" for slot in individual_slots))

        _no_year_user, no_year_student = self.create_student(
            "زكريا", "school_year", "A0", school_year=None
        )
        no_year_slots = teacherat.schedule_slots_for_student(no_year_student)
        self.assertEqual(
            {(slot.day_of_week, slot.start_time) for slot in no_year_slots},
            {(0, "10:00"), (3, "18:00")},
        )

    def test_schema_upgrade_preserves_and_backfills_existing_profiles(self):
        engine = create_engine("sqlite:///:memory:")
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE student_profile (id INTEGER PRIMARY KEY, grade VARCHAR(50) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO student_profile (id, grade) VALUES (1, 'middle_2')"
            )

        teacherat.ensure_enrollment_schedule_schema(engine)
        with engine.connect() as connection:
            row = connection.exec_driver_sql(
                "SELECT enrollment_track, school_year, english_level FROM student_profile WHERE id = 1"
            ).one()
        self.assertEqual(tuple(row), ("school_year", "middle_2", None))
        engine.dispose()

    def test_english_registration_saves_no_school_year(self):
        page = self.client.get("/register/student")
        response = self.client.post(
            "/register/student",
            data={
                "csrf_token": self.csrf_token(page),
                "full_name": "متعلم الإنجليزية",
                "enrollment_track": "english_levels",
                "english_level": "B1",
                "parent_name": "ولي الأمر",
                "email": f"english-{uuid.uuid4().hex}@example.test",
                "parent_phone": "",
                "password": "valid-password-123",
            },
        )
        self.assertEqual(response.status_code, 302)

        student = StudentProfile.query.filter_by(full_name="متعلم الإنجليزية").one()
        self.created_emails.append(student.user.email)
        self.assertEqual(student.enrollment_track, "english_levels")
        self.assertEqual(student.english_level, "B1")
        self.assertIsNone(student.school_year)
        self.assertEqual(student.grade, "english_foundation_b1")
        subscription = self.client.get("/student/tool-subscription")
        self.assertEqual(subscription.status_code, 302)
        self.assertIn("/english-foundation/curriculum", subscription.headers["Location"])

    def test_student_cannot_manage_schedule(self):
        user, _student = self.create_student(
            "طالب", "school_year", "3AP", school_year="3AP"
        )
        self.authenticate(self.client, user)
        response = self.client.get("/admin/schedules")
        self.assertEqual(response.status_code, 403)

    def test_dashboard_and_interactive_board_render_personalized_schedule(self):
        school_user, _school_student = self.create_student(
            "طالب السنة", "school_year", "2MS", school_year="2MS"
        )
        school_client = teacherat.app.test_client()
        self.authenticate(school_client, school_user)
        dashboard = school_client.get("/student/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        dashboard_html = dashboard.get_data(as_text=True)
        self.assertIn("09:00", dashboard_html)
        self.assertIn("10:00", dashboard_html)
        self.assertNotIn("زكريا", dashboard_html)
        board = school_client.get("/interactive-board")
        self.assertEqual(board.status_code, 200)
        self.assertIn("09:00", board.get_data(as_text=True))

        english_user, _english_student = self.create_student(
            "زكريا", "english_levels", "english_foundation_a0", english_level="A0"
        )
        english_client = teacherat.app.test_client()
        self.authenticate(english_client, english_user)
        english_dashboard = english_client.get("/student/dashboard")
        self.assertEqual(english_dashboard.status_code, 200)
        english_html = english_dashboard.get_data(as_text=True)
        self.assertIn("10:00", english_html)
        self.assertIn("18:00", english_html)
        self.assertNotIn("مريم، معاذ، يسرى", english_html)

    def test_teacher_or_admin_can_render_and_add_a_schedule_slot(self):
        email = f"schedule-admin-{uuid.uuid4().hex}@example.test"
        admin = User(role="admin", email=email, password_hash="test")
        db.session.add(admin)
        db.session.commit()
        self.created_emails.append(email)
        self.authenticate(self.client, admin)

        page = self.client.get("/admin/schedules")
        self.assertEqual(page.status_code, 200)
        response = self.client.post(
            "/admin/schedules",
            data={
                "csrf_token": self.csrf_token(page),
                "action": "create",
                "day_of_week": "0",
                "start_time": "09:30",
                "lesson_type": "group",
                "school_year": "3AP",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        slot = ScheduleSlot.query.filter_by(
            day_of_week=0, start_time="09:30", school_year="3AP"
        ).one()
        self.created_slot_keys.append(slot.slot_key)

    def register_student(self, full_name, track="english_levels", grade=None, english_level="B1"):
        page = self.client.get("/register/student")
        payload = {
            "csrf_token": self.csrf_token(page),
            "full_name": full_name,
            "enrollment_track": track,
            "english_level": english_level or "",
            "parent_name": "ولي الأمر",
            "email": f"reg-{uuid.uuid4().hex}@example.test",
            "parent_phone": "",
            "password": "valid-password-123",
        }
        if grade:
            payload["grade"] = grade
        response = self.client.post("/register/student", data=payload)
        self.assertEqual(response.status_code, 302)
        user = User.query.filter_by(email=payload["email"]).one()
        self.created_emails.append(payload["email"])
        return user, user.student_profile

    def test_registration_links_individual_slot_immediately(self):
        slot = ScheduleSlot(
            slot_key=f"test-instant-{uuid.uuid4().hex}",
            day_of_week=1,
            start_time="21:15",
            lesson_type="individual",
            student_names="أمينة الربط الفوري",
        )
        db.session.add(slot)
        db.session.commit()
        self.created_slot_keys.append(slot.slot_key)

        _user, student = self.register_student("أمينة الربط الفوري", english_level="B1")

        db.session.refresh(slot)
        self.assertEqual(slot.student_profile_id, student.id)
        self.assertIn(
            slot.slot_key,
            [item.slot_key for item in teacherat.schedule_slots_for_student(student)],
        )
        dashboard = self.client.get("/student/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("21:15", dashboard.get_data(as_text=True))

    def test_registration_does_not_steal_an_ambiguous_slot(self):
        slot = ScheduleSlot(
            slot_key=f"test-ambiguous-{uuid.uuid4().hex}",
            day_of_week=2,
            start_time="21:40",
            lesson_type="individual",
            student_names="هدى الربط المشترك",
        )
        db.session.add(slot)
        db.session.commit()
        self.created_slot_keys.append(slot.slot_key)

        self.create_student(
            "هدى الربط المشترك", "english_levels", "english_foundation_a2", english_level="A2"
        )
        self.register_student("هدى الربط المشترك", english_level="B1")

        db.session.refresh(slot)
        self.assertIsNone(slot.student_profile_id)

    def test_school_year_registration_ignores_individual_slots(self):
        slot = ScheduleSlot(
            slot_key=f"test-group-track-{uuid.uuid4().hex}",
            day_of_week=3,
            start_time="21:50",
            lesson_type="individual",
            student_names="سميرة المسار الدراسي",
        )
        db.session.add(slot)
        db.session.commit()
        self.created_slot_keys.append(slot.slot_key)

        self.register_student(
            "سميرة المسار الدراسي", track="school_year", grade="middle_3", english_level=None
        )

        db.session.refresh(slot)
        self.assertIsNone(slot.student_profile_id)

    def test_explicit_student_link_overrides_name_matching(self):
        _owner_user, owner = self.create_student(
            "زكريا", "english_levels", "english_foundation_a0", english_level="A0"
        )
        _namesake_user, namesake = self.create_student(
            "زكريا", "school_year", "3AP", school_year=None
        )

        slot = ScheduleSlot.query.filter_by(slot_key="individual-sat-1000").one()
        slot.student_profile_id = owner.id
        db.session.commit()

        owner_keys = {
            item.slot_key for item in teacherat.schedule_slots_for_student(owner)
        }
        namesake_keys = {
            item.slot_key for item in teacherat.schedule_slots_for_student(namesake)
        }
        self.assertIn(slot.slot_key, owner_keys)
        self.assertNotIn(slot.slot_key, namesake_keys)

        # The link survives a re-render of the dashboard for the owner only.
        self.authenticate(self.client, owner.user)
        dashboard = self.client.get("/student/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("10:00", dashboard.get_data(as_text=True))

    def create_admin_client(self):
        email = f"suggest-admin-{uuid.uuid4().hex}@example.test"
        admin = User(role="admin", email=email, password_hash="test")
        db.session.add(admin)
        db.session.commit()
        self.created_emails.append(email)
        self.authenticate(self.client, admin)
        return admin

    def test_admin_users_page_suggests_and_applies_a_schedule_link(self):
        _student_user, student = self.create_student(
            "نجاة الربط المقترح", "english_levels", "english_foundation_a2", english_level="A2"
        )
        slot = ScheduleSlot(
            slot_key=f"test-suggest-{uuid.uuid4().hex}",
            day_of_week=4,
            start_time="22:10",
            lesson_type="individual",
            student_names="نجاة الربط المقترح",
        )
        db.session.add(slot)
        db.session.commit()
        self.created_slot_keys.append(slot.slot_key)

        self.create_admin_client()
        page = self.client.get("/admin/users")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("اربط هذه الحصة بهذا التلميذ", html)
        self.assertIn(f"/admin/users/{student.user_id}/link-schedule/{slot.id}", html)

        response = self.client.post(
            f"/admin/users/{student.user_id}/link-schedule/{slot.id}",
            data={"csrf_token": self.csrf_token(page)},
        )
        self.assertEqual(response.status_code, 302)
        db.session.refresh(slot)
        self.assertEqual(slot.student_profile_id, student.id)

    def test_schedule_link_rejects_a_non_matching_student(self):
        _student_user, student = self.create_student(
            "تلميذ بلا تطابق", "english_levels", "english_foundation_a1", english_level="A1"
        )
        slot = ScheduleSlot(
            slot_key=f"test-nomatch-{uuid.uuid4().hex}",
            day_of_week=5,
            start_time="22:20",
            lesson_type="individual",
            student_names="اسم مختلف تماماً",
        )
        db.session.add(slot)
        db.session.commit()
        self.created_slot_keys.append(slot.slot_key)

        self.create_admin_client()
        page = self.client.get("/admin/users")
        response = self.client.post(
            f"/admin/users/{student.user_id}/link-schedule/{slot.id}",
            data={"csrf_token": self.csrf_token(page)},
        )
        self.assertEqual(response.status_code, 400)
        db.session.refresh(slot)
        self.assertIsNone(slot.student_profile_id)

    def test_school_year_students_are_excluded_from_link_suggestions(self):
        _group_user, group_student = self.create_student(
            "سمير المسار", "school_year", "middle_4", school_year="middle_4"
        )
        _english_user, english_student = self.create_student(
            "سمير المسار", "english_levels", "english_foundation_a1", english_level="A1"
        )
        self.assertFalse(teacherat.student_uses_individual_schedule(group_student))
        self.assertTrue(teacherat.student_uses_individual_schedule(english_student))

    def test_admin_can_bind_an_individual_slot_to_a_student(self):
        _student_user, student = self.create_student(
            "تلميذ الربط", "english_levels", "english_foundation_b1", english_level="B1"
        )
        email = f"schedule-bind-{uuid.uuid4().hex}@example.test"
        admin = User(role="admin", email=email, password_hash="test")
        db.session.add(admin)
        db.session.commit()
        self.created_emails.append(email)
        self.authenticate(self.client, admin)

        page = self.client.get("/admin/schedules")
        self.assertEqual(page.status_code, 200)
        response = self.client.post(
            "/admin/schedules",
            data={
                "csrf_token": self.csrf_token(page),
                "action": "create",
                "day_of_week": "1",
                "start_time": "20:30",
                "lesson_type": "individual",
                "student_profile_id": str(student.id),
                "student_names": "",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)

        slot = ScheduleSlot.query.filter_by(day_of_week=1, start_time="20:30").one()
        self.created_slot_keys.append(slot.slot_key)
        self.assertEqual(slot.student_profile_id, student.id)
        self.assertEqual(slot.student_names, "تلميذ الربط")


if __name__ == "__main__":
    unittest.main()
