from datetime import datetime
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


# ============================================================
# Users
# ============================================================

class User(UserMixin, db.Model):
    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)

    # student / teacher / admin
    role = db.Column(db.String(20), nullable=False)

    email = db.Column(db.String(120), unique=True, nullable=True)
    phone = db.Column(db.String(30), unique=True, nullable=True)

    password_hash = db.Column(db.String(255), nullable=False)

    is_active_account = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student_profile = db.relationship(
        "StudentProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    teacher_profile = db.relationship(
        "TeacherProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self):
        # Flask-Login uses this property during login. Keep it tied to the
        # administrator-controlled account status instead of UserMixin's
        # unconditional default.
        return bool(self.is_active_account)

    def is_student(self):
        return self.role == "student"

    def is_teacher(self):
        return self.role == "teacher"

    def is_admin(self):
        return self.role == "admin"


class StudentProfile(db.Model):
    __tablename__ = "student_profile"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    full_name = db.Column(db.String(120), nullable=False)

    # Example: primary_1 / primary_2 / middle_1 / secondary_3 / bem / bac
    grade = db.Column(db.String(50), nullable=False)
    enrollment_track = db.Column(
        db.String(30),
        default="school_year",
        server_default=db.text("'school_year'"),
        nullable=False,
    )
    school_year = db.Column(db.String(50), nullable=True, index=True)
    english_level = db.Column(db.String(2), nullable=True)
    # Secondary stream id (nullable for primary/middle).
    stream_id = db.Column(db.String(100), nullable=True)

    parent_name = db.Column(db.String(120), nullable=False)
    parent_phone = db.Column(db.String(30), nullable=False)

    # Legacy general status kept only for backward compatibility.
    # Paid access is governed by SubscriptionRequest records per teacher.
    # free / active / expired
    subscription_status = db.Column(
        db.String(20),
        default="free",
        nullable=False
    )

    subscription_expiry = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship(
        "User",
        back_populates="student_profile"
    )

    def has_active_subscription(self):
        return self.subscription_status == "active"


class TeacherProfile(db.Model):
    __tablename__ = "teacher_profile"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False)

    birth_date = db.Column(db.Date, nullable=True)
    bio = db.Column(db.Text, nullable=True)

    # primary / middle / secondary / bem / bac
    teaching_stage = db.Column(db.String(50), nullable=True)

    # Comma-separated subject ids: english,math,arabic...
    teaching_subjects = db.Column(db.Text, nullable=True)

    # Comma-separated grade ids: primary_3,middle_1,secondary_3_experimental_science...
    teaching_grades = db.Column(db.Text, nullable=True)

    # Free text: English teacher, Mathematics, Experimental Sciences...
    specialization = db.Column(db.String(150), nullable=True)

    cv_pdf_path = db.Column(db.String(255), nullable=True)

    # Google Calendar / Meet OAuth. The refresh token is encrypted by the app
    # before it is stored in the database.
    google_refresh_token = db.Column(db.Text, nullable=True)
    google_connected_at = db.Column(db.DateTime, nullable=True)

    # pending / active / rejected
    approval_status = db.Column(
        db.String(20),
        default="pending",
        nullable=False
    )

    is_approved = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship(
        "User",
        back_populates="teacher_profile"
    )

    def is_pending(self):
        return self.approval_status == "pending"

    def is_active_teacher(self):
        return self.approval_status == "active" and self.is_approved is True

    def is_rejected(self):
        return self.approval_status == "rejected"


# ============================================================
# Courses and live meetings
# ============================================================

class Course(db.Model):
    __tablename__ = "course"

    id = db.Column(db.Integer, primary_key=True)

    teacher_id = db.Column(
        db.Integer,
        db.ForeignKey("teacher_profile.id"),
        nullable=False
    )

    title = db.Column(db.String(150), nullable=False)

    # Example: primary_3 / middle_4 / secondary_1 / bem / bac
    grade = db.Column(db.String(50), nullable=False)

    # english / math / arabic / ...
    subject = db.Column(db.String(60), nullable=False)

    # free / paid
    access_type = db.Column(
        db.String(20),
        default="paid",
        nullable=False
    )

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    teacher = db.relationship(
        "TeacherProfile",
        back_populates="courses"
    )

    enrollments = db.relationship(
        "Enrollment",
        back_populates="course",
        cascade="all, delete-orphan"
    )

    zoom_meetings = db.relationship(
        "ZoomMeeting",
        back_populates="course",
        cascade="all, delete-orphan"
    )


class Enrollment(db.Model):
    __tablename__ = "enrollment"

    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profile.id"),
        nullable=False
    )

    course_id = db.Column(
        db.Integer,
        db.ForeignKey("course.id"),
        nullable=False
    )

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship(
        "StudentProfile",
        back_populates="enrollments"
    )

    course = db.relationship(
        "Course",
        back_populates="enrollments"
    )


StudentProfile.enrollments = db.relationship(
    "Enrollment",
    back_populates="student",
    cascade="all, delete-orphan"
)


TeacherProfile.courses = db.relationship(
    "Course",
    back_populates="teacher",
    cascade="all, delete-orphan"
)


class ZoomMeeting(db.Model):
    __tablename__ = "zoom_meeting"

    id = db.Column(db.Integer, primary_key=True)

    course_id = db.Column(
        db.Integer,
        db.ForeignKey("course.id"),
        nullable=False
    )

    teacher_id = db.Column(
        db.Integer,
        db.ForeignKey("teacher_profile.id"),
        nullable=False
    )

    topic = db.Column(db.String(150), nullable=False)

    # Stored as string for the first version.
    # Later it can be converted to DateTime after adding migration support.
    start_time = db.Column(db.String(80), nullable=False)

    zoom_join_url = db.Column(db.String(500), nullable=True)
    zoom_start_url = db.Column(db.String(1000), nullable=True)
    zoom_meeting_id = db.Column(db.String(100), nullable=True)

    # Provider-neutral additions. Existing Zoom rows remain valid.
    provider = db.Column(db.String(30), default="zoom", nullable=False)
    google_event_id = db.Column(db.String(255), nullable=True)

    # active / ended. Historical rows stay stored, but only active meetings are shown to students.
    status = db.Column(db.String(20), default="active", nullable=False, index=True)
    ended_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    course = db.relationship(
        "Course",
        back_populates="zoom_meetings"
    )

    teacher = db.relationship(
        "TeacherProfile",
        back_populates="zoom_meetings"
    )


TeacherProfile.zoom_meetings = db.relationship(
    "ZoomMeeting",
    back_populates="teacher",
    cascade="all, delete-orphan"
)




# ============================================================
# Subscription requests
# ============================================================

class SubscriptionRequest(db.Model):
    __tablename__ = "subscription_request"

    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("student_profile.id"),
        nullable=False
    )

    teacher_id = db.Column(
        db.Integer,
        db.ForeignKey("teacher_profile.id"),
        nullable=False
    )

    course_id = db.Column(
        db.Integer,
        db.ForeignKey("course.id"),
        nullable=True
    )

    # content / live
    subscription_type = db.Column(db.String(30), nullable=False)

    # pending / active / rejected / expired
    status = db.Column(db.String(30), default="pending", nullable=False)

    # Prices are stored in Algerian dinars.
    price_dzd = db.Column(db.Integer, nullable=False)

    payment_note = db.Column(db.Text, nullable=True)

    payment_proof_path = db.Column(db.String(500), nullable=True)
    payment_proof_original_name = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(db.String(50), default="rip", nullable=False)
    payment_reference = db.Column(db.String(120), nullable=True)

    starts_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)

    admin_note = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship(
        "StudentProfile",
        backref="subscription_requests"
    )

    teacher = db.relationship(
        "TeacherProfile",
        backref="subscription_requests"
    )

    course = db.relationship(
        "Course",
        backref="subscription_requests"
    )

    def is_active(self):
        return self.status == "active"


class EducationalAccessRequest(db.Model):
    """Grade-scoped TeacherAT Tools + Games entitlement request.

    Kept separate from legacy teacher-content/live subscriptions so ownership
    of teacher lessons is never conflated with platform educational access.
    """
    __tablename__ = "educational_access_request"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    grade_id = db.Column(db.String(50), nullable=False, index=True)
    status = db.Column(db.String(30), default="pending", nullable=False, index=True)
    price_dzd = db.Column(db.Integer, default=1000, nullable=False)
    payment_note = db.Column(db.Text, nullable=True)
    payment_proof_path = db.Column(db.String(500), nullable=True)
    payment_proof_original_name = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(db.String(50), default="rip", nullable=False)
    payment_reference = db.Column(db.String(120), nullable=True)
    starts_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    admin_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", backref="educational_access_requests")

    __table_args__ = (
        db.Index("ix_edu_access_user_grade_status", "user_id", "grade_id", "status"),
    )

    def is_active(self):
        return self.status == "active"


class PeakRaceActivationCode(db.Model):
    __tablename__ = "peak_race_activation_code"

    id = db.Column(db.Integer, primary_key=True)
    code_digest = db.Column(db.String(64), nullable=False, unique=True, index=True)
    grade_id = db.Column(db.String(50), nullable=False, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    redeemed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    access_request_id = db.Column(
        db.Integer,
        db.ForeignKey("educational_access_request.id"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    redeemed_at = db.Column(db.DateTime, nullable=True)

    access_request = db.relationship("EducationalAccessRequest")

    @property
    def is_redeemed(self):
        return self.redeemed_at is not None




# ============================================================
# Interactive board
# ============================================================

class BoardItem(db.Model):
    __tablename__ = "board_item"

    id = db.Column(db.Integer, primary_key=True)
    # announcement / teacher_note / schedule / highlight / challenge
    item_type = db.Column(db.String(40), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    body = db.Column(db.Text, nullable=True)
    # null = visible to everyone, otherwise canonical grade id (3AP, 1MS...)
    grade_id = db.Column(db.String(50), nullable=True, index=True)
    link_url = db.Column(db.String(500), nullable=True)
    author_name = db.Column(db.String(160), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class ScheduleSlot(db.Model):
    __tablename__ = "schedule_slot"
    __table_args__ = (
        db.CheckConstraint("day_of_week >= 0 AND day_of_week <= 6", name="ck_schedule_slot_day"),
        db.CheckConstraint("lesson_type IN ('group', 'individual')", name="ck_schedule_slot_type"),
        db.CheckConstraint(
            "(lesson_type = 'group' AND school_year IS NOT NULL AND student_names IS NULL) OR "
            "(lesson_type = 'individual' AND school_year IS NULL AND student_names IS NOT NULL)",
            name="ck_schedule_slot_audience",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    slot_key = db.Column(db.String(80), unique=True, nullable=False)
    day_of_week = db.Column(db.Integer, nullable=False, index=True)
    start_time = db.Column(db.String(5), nullable=False)
    lesson_type = db.Column(db.String(20), nullable=False, index=True)
    school_year = db.Column(db.String(50), nullable=True, index=True)
    student_names = db.Column(db.String(300), nullable=True)
    # Explicit binding for individual lessons. Null for group lessons and for
    # legacy rows that are still resolved by name matching.
    student_profile_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "student_profile.id",
            ondelete="SET NULL",
            name="fk_schedule_slot_student_profile",
        ),
        nullable=True,
        index=True,
    )
    notes = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    student = db.relationship(
        "StudentProfile",
        foreign_keys=[student_profile_id],
        backref="schedule_slots",
    )


# ============================================================
# Educational content tree (TeacherAT v2)
# المرحلة -> السنة -> الشعبة (اختيارية) -> الفصل -> المادة -> الوحدة -> الدرس
# ============================================================

class ContentGrade(db.Model):
    __tablename__ = "content_grade"

    id = db.Column(db.Integer, primary_key=True)
    grade_id = db.Column(db.String(50), unique=True, nullable=False)
    name_ar = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)
    stage_key = db.Column(db.String(30), nullable=True, index=True)  # primary / middle / secondary / foundation
    grade_order = db.Column(db.Integer, default=1, nullable=False)
    bem_preparation = db.Column(db.Boolean, default=False, nullable=False)
    bac_preparation = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    streams = db.relationship("ContentStream", back_populates="grade", cascade="all, delete-orphan", order_by="ContentStream.stream_order")
    terms = db.relationship("ContentTerm", back_populates="grade", cascade="all, delete-orphan", foreign_keys="ContentTerm.grade_id", order_by="ContentTerm.term_order")


class ContentStream(db.Model):
    __tablename__ = "content_stream"
    __table_args__ = (db.UniqueConstraint("grade_id", "stream_id", name="uq_content_stream_grade_stream"),)

    id = db.Column(db.Integer, primary_key=True)
    grade_id = db.Column(db.Integer, db.ForeignKey("content_grade.id"), nullable=False, index=True)
    stream_id = db.Column(db.String(100), nullable=False)
    name_ar = db.Column(db.String(180), nullable=False)
    name_en = db.Column(db.String(180), nullable=True)
    stream_order = db.Column(db.Integer, default=1, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    grade = db.relationship("ContentGrade", back_populates="streams")
    terms = db.relationship("ContentTerm", back_populates="stream", cascade="all, delete-orphan", foreign_keys="ContentTerm.stream_id", order_by="ContentTerm.term_order")


class ContentTerm(db.Model):
    __tablename__ = "content_term"
    __table_args__ = (
        db.CheckConstraint("(grade_id IS NOT NULL) <> (stream_id IS NOT NULL)", name="ck_content_term_one_parent"),
        db.UniqueConstraint("grade_id", "term_id", name="uq_content_term_grade_term"),
        db.UniqueConstraint("stream_id", "term_id", name="uq_content_term_stream_term"),
    )

    id = db.Column(db.Integer, primary_key=True)
    grade_id = db.Column(db.Integer, db.ForeignKey("content_grade.id"), nullable=True, index=True)
    stream_id = db.Column(db.Integer, db.ForeignKey("content_stream.id"), nullable=True, index=True)
    term_id = db.Column(db.String(50), nullable=False)
    name_ar = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)
    term_order = db.Column(db.Integer, default=1, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    grade = db.relationship("ContentGrade", back_populates="terms", foreign_keys=[grade_id])
    stream = db.relationship("ContentStream", back_populates="terms", foreign_keys=[stream_id])
    subjects = db.relationship("ContentSubject", back_populates="term", cascade="all, delete-orphan", order_by="ContentSubject.subject_order")

    @property
    def grade_obj(self):
        return self.grade or (self.stream.grade if self.stream else None)

    @property
    def context_name_ar(self):
        return self.stream.name_ar if self.stream else (self.grade.name_ar if self.grade else "")


class ContentSubject(db.Model):
    __tablename__ = "content_subject"
    __table_args__ = (db.UniqueConstraint("term_id", "subject_id", name="uq_content_subject_term_subject"),)

    id = db.Column(db.Integer, primary_key=True)
    term_id = db.Column(db.Integer, db.ForeignKey("content_term.id"), nullable=False, index=True)
    subject_id = db.Column(db.String(100), nullable=False)
    name_ar = db.Column(db.String(160), nullable=False)
    name_en = db.Column(db.String(160), nullable=True)
    subject_order = db.Column(db.Integer, default=1, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    term = db.relationship("ContentTerm", back_populates="subjects")
    units = db.relationship("ContentUnit", back_populates="subject", cascade="all, delete-orphan", order_by="ContentUnit.unit_order")

    @property
    def grade(self):
        return self.term.grade_obj if self.term else None


class ContentUnit(db.Model):
    __tablename__ = "content_unit"

    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey("content_subject.id"), nullable=False, index=True)
    unit_order = db.Column(db.Integer, default=1, nullable=False)
    title_ar = db.Column(db.String(200), nullable=False)
    title_en = db.Column(db.String(200), nullable=True)
    description_ar = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    subject = db.relationship("ContentSubject", back_populates="units")
    lessons = db.relationship("ContentLesson", back_populates="unit", cascade="all, delete-orphan", order_by="ContentLesson.lesson_order")

    @property
    def term(self):
        return self.subject.term if self.subject else None


class ContentLesson(db.Model):
    __tablename__ = "content_lesson"

    id = db.Column(db.Integer, primary_key=True)
    unit_id = db.Column(db.Integer, db.ForeignKey("content_unit.id"), nullable=False, index=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher_profile.id"), nullable=True)
    lesson_order = db.Column(db.Integer, default=1, nullable=False)
    title_ar = db.Column(db.String(200), nullable=False)
    title_en = db.Column(db.String(200), nullable=True)
    short_description = db.Column(db.Text, nullable=True)
    lesson_text = db.Column(db.Text, nullable=True)
    access_type = db.Column(db.String(20), default="premium", nullable=False)
    publish_status = db.Column(db.String(20), default="published", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    unit = db.relationship("ContentUnit", back_populates="lessons")
    teacher = db.relationship("TeacherProfile", backref="content_lessons")
    files = db.relationship("LessonFile", back_populates="lesson", cascade="all, delete-orphan")

    def is_free(self):
        return self.access_type == "free"


class LessonFile(db.Model):
    __tablename__ = "lesson_file"

    id = db.Column(db.Integer, primary_key=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey("content_lesson.id"), nullable=False, index=True)
    file_type = db.Column(db.String(30), nullable=False)  # video / pdf / image / audio
    title = db.Column(db.String(200), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    access_type = db.Column(db.String(20), default="premium", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    lesson = db.relationship("ContentLesson", back_populates="files")


# ============================================================
# Content deletion requests
# ============================================================

class ContentDeletionRequest(db.Model):
    __tablename__ = "content_deletion_request"

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey("content_lesson.id"), nullable=True)
    reason = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default="pending", nullable=False)
    admin_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    requester = db.relationship("User", backref="content_deletion_requests")
    lesson = db.relationship("ContentLesson", backref="deletion_requests")


# ============================================================
# Password reset requests (manual identity verification workflow)
# ============================================================

class PasswordResetRequest(db.Model):
    __tablename__ = "password_reset_request"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    identifier = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(20), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    resolved_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref="password_reset_requests")

# ============================================================
# Access offers and preserved lesson entitlements
# ============================================================

class AccessRule(db.Model):
    __tablename__ = "access_rule"
    id = db.Column(db.Integer, primary_key=True)
    resource_type = db.Column(db.String(30), nullable=False, index=True)  # game / tool
    resource_key = db.Column(db.String(120), nullable=False, index=True)  # english:3AP / 3AP
    grade_id = db.Column(db.String(50), nullable=True, index=True)
    access_mode = db.Column(db.String(30), default="subscription", nullable=False)  # subscription / free
    starts_at = db.Column(db.DateTime, nullable=True)
    ends_at = db.Column(db.DateTime, nullable=True)
    guest_plays = db.Column(db.Integer, default=0, nullable=False)
    student_plays = db.Column(db.Integer, default=0, nullable=False)
    session_minutes = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("resource_type", "resource_key", name="uq_access_rule_resource"),
    )


class AccessUsage(db.Model):
    __tablename__ = "access_usage"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    resource_type = db.Column(db.String(30), nullable=False, index=True)
    resource_key = db.Column(db.String(120), nullable=False, index=True)
    play_count = db.Column(db.Integer, default=0, nullable=False)
    first_used_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_used_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("user_id", "resource_type", "resource_key", name="uq_access_usage_user_resource"),
    )


class PreservedLessonEntitlement(db.Model):
    __tablename__ = "preserved_lesson_entitlement"
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student_profile.id"), nullable=False, index=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey("content_lesson.id"), nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("student_id", "lesson_id", name="uq_preserved_entitlement_student_lesson"),
    )
