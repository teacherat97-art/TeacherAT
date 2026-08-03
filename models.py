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

    parent_name = db.Column(db.String(120), nullable=False)
    parent_phone = db.Column(db.String(30), nullable=False)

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


# ============================================================
# Educational content tree
#
# Important:
# To keep your existing SQLite database safe before launch,
# we do NOT add a new required column to ContentGrade.
# The educational stage is represented safely by grade_id prefixes:
#
# primary_1 ... primary_5
# middle_1 ... middle_4
# bem
# secondary_1 ... secondary_3
# bac
#
# This allows:
# الابتدائي، المتوسط، شهادة التعليم المتوسط، الثانوي، شهادة البكالوريا
# without breaking your existing database.
# ============================================================

class ContentGrade(db.Model):
    __tablename__ = "content_grade"

    id = db.Column(db.Integer, primary_key=True)

    # Examples:
    # primary_1, primary_2, primary_3, primary_4, primary_5
    # middle_1, middle_2, middle_3, middle_4
    # bem
    # secondary_1, secondary_2, secondary_3
    # bac
    grade_id = db.Column(db.String(50), unique=True, nullable=False)

    name_ar = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    subjects = db.relationship(
        "ContentSubject",
        back_populates="grade",
        cascade="all, delete-orphan"
    )


class ContentSubject(db.Model):
    __tablename__ = "content_subject"

    id = db.Column(db.Integer, primary_key=True)

    grade_id = db.Column(
        db.Integer,
        db.ForeignKey("content_grade.id"),
        nullable=False
    )

    # Examples: arabic / math / english / french / physics / history_geography
    subject_id = db.Column(db.String(80), nullable=False)

    name_ar = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    grade = db.relationship(
        "ContentGrade",
        back_populates="subjects"
    )

    terms = db.relationship(
        "ContentTerm",
        back_populates="subject",
        cascade="all, delete-orphan"
    )


class ContentTerm(db.Model):
    __tablename__ = "content_term"

    id = db.Column(db.Integer, primary_key=True)

    subject_id = db.Column(
        db.Integer,
        db.ForeignKey("content_subject.id"),
        nullable=False
    )

    # term1 / term2 / term3
    term_id = db.Column(db.String(50), nullable=False)

    name_ar = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(120), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    subject = db.relationship(
        "ContentSubject",
        back_populates="terms"
    )

    units = db.relationship(
        "ContentUnit",
        back_populates="term",
        cascade="all, delete-orphan"
    )


class ContentUnit(db.Model):
    __tablename__ = "content_unit"

    id = db.Column(db.Integer, primary_key=True)

    term_id = db.Column(
        db.Integer,
        db.ForeignKey("content_term.id"),
        nullable=False
    )

    unit_order = db.Column(db.Integer, default=1)

    title_ar = db.Column(db.String(200), nullable=False)
    title_en = db.Column(db.String(200), nullable=True)
    description_ar = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    term = db.relationship(
        "ContentTerm",
        back_populates="units"
    )

    lessons = db.relationship(
        "ContentLesson",
        back_populates="unit",
        cascade="all, delete-orphan"
    )


class ContentLesson(db.Model):
    __tablename__ = "content_lesson"

    id = db.Column(db.Integer, primary_key=True)

    unit_id = db.Column(
        db.Integer,
        db.ForeignKey("content_unit.id"),
        nullable=False
    )

    teacher_id = db.Column(
        db.Integer,
        db.ForeignKey("teacher_profile.id"),
        nullable=True
    )

    lesson_order = db.Column(db.Integer, default=1)

    title_ar = db.Column(db.String(200), nullable=False)
    title_en = db.Column(db.String(200), nullable=True)

    short_description = db.Column(db.Text, nullable=True)
    lesson_text = db.Column(db.Text, nullable=True)

    # free / premium
    access_type = db.Column(db.String(20), default="premium", nullable=False)

    # draft / published
    publish_status = db.Column(db.String(20), default="published", nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    unit = db.relationship(
        "ContentUnit",
        back_populates="lessons"
    )

    teacher = db.relationship(
        "TeacherProfile",
        backref="content_lessons"
    )

    files = db.relationship(
        "LessonFile",
        back_populates="lesson",
        cascade="all, delete-orphan"
    )

    def is_free(self):
        return self.access_type == "free"


class LessonFile(db.Model):
    __tablename__ = "lesson_file"

    id = db.Column(db.Integer, primary_key=True)

    lesson_id = db.Column(
        db.Integer,
        db.ForeignKey("content_lesson.id"),
        nullable=False
    )

    # video / pdf / image / audio
    file_type = db.Column(db.String(30), nullable=False)

    title = db.Column(db.String(200), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)

    # free / premium
    access_type = db.Column(db.String(20), default="premium", nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    lesson = db.relationship(
        "ContentLesson",
        back_populates="files"
    )


# ============================================================
# Content deletion requests
# ============================================================

class ContentDeletionRequest(db.Model):
    __tablename__ = "content_deletion_request"

    id = db.Column(db.Integer, primary_key=True)

    requester_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    lesson_id = db.Column(
        db.Integer,
        db.ForeignKey("content_lesson.id"),
        nullable=True
    )

    reason = db.Column(db.Text, nullable=True)

    # pending / approved / rejected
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
