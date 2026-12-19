-- ============================================================================
-- TeacherAT — مسار التسجيل (سنوات دراسية / الإنجليزية بالمستويات) + جدول التوقيت
-- Target engine : PostgreSQL (Supabase / Vercel Postgres)
-- Safety        : idempotent, additive only. No table or column is dropped and
--                 no existing appointment is modified.
-- Note          : the Flask app already applies this shape at startup through
--                 app.ensure_enrollment_schedule_schema() and
--                 app.seed_default_schedule_slots(), so running this file is
--                 optional. Use it when you provision the database by hand or
--                 when you prefer an explicit, reviewable migration step.
-- Run           : psql "$DATABASE_URL" -f migrations/2026_12_19_enrollment_tracks_and_schedule.sql
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) Enrollment track columns on student_profile
--    school_year stays nullable: the English-levels track has no school year.
-- ---------------------------------------------------------------------------
alter table if exists student_profile
    add column if not exists enrollment_track varchar(30) not null default 'school_year';
alter table if exists student_profile add column if not exists school_year varchar(50);
alter table if exists student_profile add column if not exists english_level varchar(2);

-- Backfill legacy accounts created before the track column existed.
update student_profile
   set school_year = grade
 where enrollment_track = 'school_year'
   and school_year is null;

create index if not exists ix_student_profile_school_year
    on student_profile (school_year);

-- ---------------------------------------------------------------------------
-- 2) Weekly schedule slots (14 group + 15 individual lessons)
-- ---------------------------------------------------------------------------
create table if not exists schedule_slot (
    id            serial primary key,
    slot_key      varchar(80)  not null unique,
    day_of_week   integer      not null,
    start_time    varchar(5)   not null,
    lesson_type   varchar(20)  not null,
    school_year   varchar(50),
    student_names varchar(300),
    notes         text,
    is_active     boolean      not null default true,
    created_at    timestamp    not null default (now() at time zone 'utc'),
    constraint ck_schedule_slot_day check (day_of_week between 0 and 6),
    constraint ck_schedule_slot_type check (lesson_type in ('group', 'individual')),
    constraint ck_schedule_slot_audience check (
        (lesson_type = 'group'      and school_year is not null and student_names is null) or
        (lesson_type = 'individual' and school_year is null     and student_names is not null)
    )
);

create index if not exists ix_schedule_slot_day_of_week   on schedule_slot (day_of_week);
create index if not exists ix_schedule_slot_lesson_type   on schedule_slot (lesson_type);
create index if not exists ix_schedule_slot_school_year   on schedule_slot (school_year);
create index if not exists ix_schedule_slot_is_active     on schedule_slot (is_active);

-- ---------------------------------------------------------------------------
-- 2b) Explicit binding of an individual lesson to a student record
--     Null keeps the legacy name-based resolution working.
-- ---------------------------------------------------------------------------
alter table if exists schedule_slot add column if not exists student_profile_id integer;

create index if not exists ix_schedule_slot_student_profile_id
    on schedule_slot (student_profile_id);

do $$
begin
    if not exists (
        select 1
          from pg_constraint
         where conname = 'fk_schedule_slot_student_profile'
           and conrelid = 'schedule_slot'::regclass
    ) then
        alter table schedule_slot
            add constraint fk_schedule_slot_student_profile
            foreign key (student_profile_id)
            references student_profile (id)
            on delete set null;
    end if;
end $$;

-- day_of_week: 0 = السبت, 1 = الأحد, 2 = الاثنين, 3 = الثلاثاء,
--              4 = الأربعاء, 5 = الخميس, 6 = الجمعة
insert into schedule_slot (slot_key, day_of_week, start_time, lesson_type, school_year, student_names)
values
    -- الدروس الجماعية (السنوات الدراسية)
    ('group-sat-0900-2ms', 0, '09:00', 'group', '2MS', null),
    ('group-sat-1400-5ap', 0, '14:00', 'group', '5AP', null),
    ('group-sat-1800-1ms', 0, '18:00', 'group', '1MS', null),
    ('group-mon-1800-3ap', 2, '18:00', 'group', '3AP', null),
    ('group-tue-1400-4ap', 3, '14:00', 'group', '4AP', null),
    ('group-tue-1500-4ms', 3, '15:00', 'group', '4MS', null),
    ('group-tue-1600-3ms', 3, '16:00', 'group', '3MS', null),
    ('group-tue-1700-5ap', 3, '17:00', 'group', '5AP', null),
    ('group-wed-1700-1ms', 4, '17:00', 'group', '1MS', null),
    ('group-wed-1800-3ap', 4, '18:00', 'group', '3AP', null),
    ('group-thu-1700-4ap', 5, '17:00', 'group', '4AP', null),
    ('group-thu-1800-4ms', 5, '18:00', 'group', '4MS', null),
    ('group-fri-1000-2ms', 6, '10:00', 'group', '2MS', null),
    ('group-fri-1700-3ms', 6, '17:00', 'group', '3MS', null),
    -- الدروس الفردية
    ('individual-sat-1000', 0, '10:00', 'individual', null, 'زكريا'),
    ('individual-sat-1100', 0, '11:00', 'individual', null, 'مريم، معاذ، يسرى'),
    ('individual-sat-1700', 0, '17:00', 'individual', null, 'فدوى'),
    ('individual-sat-1900', 0, '19:00', 'individual', null, 'هبة، ماريا'),
    ('individual-sun-1700', 1, '17:00', 'individual', null, 'زاهر'),
    ('individual-sun-1800', 1, '18:00', 'individual', null, 'آدم، أنس'),
    ('individual-sun-1900', 1, '19:00', 'individual', null, 'حمزة'),
    ('individual-mon-1700', 2, '17:00', 'individual', null, 'فدوى'),
    ('individual-mon-1900', 2, '19:00', 'individual', null, 'يحيى'),
    ('individual-tue-1800', 3, '18:00', 'individual', null, 'زكريا'),
    ('individual-wed-1900', 4, '19:00', 'individual', null, 'يحيى'),
    ('individual-thu-1900', 5, '19:00', 'individual', null, 'هبة، ماريا'),
    ('individual-fri-1400', 6, '14:00', 'individual', null, 'آدم، أنس'),
    ('individual-fri-1800', 6, '18:00', 'individual', null, 'زاهر'),
    ('individual-fri-1900', 6, '19:00', 'individual', null, 'حمزة')
on conflict (slot_key) do nothing;

-- ---------------------------------------------------------------------------
-- 3) Clear the editorial notes written by earlier seed runs
--    Only those exact strings are cleared; administrator notes are preserved.
-- ---------------------------------------------------------------------------
update schedule_slot
   set notes = null
 where notes in (
    'نُقل إلى هذا الموعد من الأحد 18:00 حسب الجدول النهائي.',
    'نُقل إلى هذا الموعد من الأحد 17:00 حسب الجدول النهائي.',
    'نُقل إلى هذا الموعد من الجمعة 18:00 حسب التصحيح النهائي.',
    'موعد مؤكد دون تغيير.'
 );

commit;

-- ============================================================================
-- 4) Row Level Security — حالة المشروع الحالية
-- ----------------------------------------------------------------------------
-- التطبيق يتصل بقاعدة البيانات من الخادم (Flask + SQLAlchemy) عبر
-- DATABASE_URL بمستخدم واحد، والتحقق من الصلاحيات يتم في app.py:
--   * التلميذ: schedule_slots_for_student() تُرجع حصص مستواه أو حصصه الفردية فقط.
--   * الأستاذ/المدير: can_manage_schedules() ثم /admin/schedules.
-- لذلك لا تُستخدم سياسات RLS في هذه البنية، وتفعيلها دون ضبط اتصال Supabase
-- بـ JWT لكل مستخدم قد يمنع القراءة أو يفتحها للجميع.
--
-- إن انتقلت لاحقاً إلى استدعاء Supabase من المتصفح بمفتاح anon + JWT، فعّل
-- السياسات التالية بعد إضافة عمود user_id إلى student_profile:
--
--   alter table student_profile enable row level security;
--   alter table schedule_slot   enable row level security;
--
--   create policy schedule_read_authenticated on schedule_slot
--       for select to authenticated using (is_active);
--   create policy schedule_write_staff on schedule_slot
--       for all to authenticated
--       using (exists (select 1 from app_user u
--                       where u.id = auth.uid() and u.role in ('admin', 'teacher')))
--       with check (exists (select 1 from app_user u
--                            where u.id = auth.uid() and u.role in ('admin', 'teacher')));
--
-- ربط الحصص الفردية بالتلميذ يتم عبر schedule_slot.student_profile_id
-- (القسم 2b). التطبيق يعبّئه تلقائياً عندما يكون الاسم غير ملتبس، ويمكن
-- للمدير تثبيته أو تغييره يدوياً من /admin/schedules. عند تفعيل RLS لاحقاً
-- استخدم هذا العمود في سياسة القراءة بدل مطابقة student_names.
-- ============================================================================
