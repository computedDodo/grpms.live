from io import BytesIO
import importlib
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from openpyxl import load_workbook
from sqlalchemy import inspect
from app import create_app, db
from config import TestingConfig
from app.models import (
    School,
    User,
    Teacher,
    Student,
    AcademicSession,
    Term,
    Class,
    Subject,
    SubjectAllocation,
    Score,
    Coupon,
    CouponActivation,
    ScoreEntryStatus,
)
from app.utils.periods import sequence
from app.utils.export import generate_school_export
from app.utils.intelligence import REPORTS


@pytest.fixture
def site():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        db.session.add_all(
            [
                School(id=0, name='Alpha', code='ALP'),
                School(id=2, name='Other', code='OTH'),
                AcademicSession(id=0, school_id=0, session_name='2026/2027', is_active=True),
                Term(id=8, session_id=0, term_name='First Term'),
                Term(id=5, session_id=0, term_name='Second Term'),
                Term(id=0, session_id=0, term_name='Third Term', is_active=True),
                Class(id=0, school_id=0, class_name='Primary One', section='Primary'),
                Subject(id=0, school_id=0, subject_name='Maths', subject_code='M'),
                Subject(id=3, school_id=2, subject_name='PrivateOther', subject_code='P'),
                Teacher(id=0, school_id=0, user_id=2, full_name='Sani'),
                SubjectAllocation(id=0, teacher_id=0, subject_id=0, class_id=0),
                Student(
                    id=0,
                    school_id=0,
                    user_id=3,
                    admission_number='001',
                    first_name='=TEST',
                    last_name='One',
                    current_class_id=0,
                    admission_session_id=0,
                    admission_term_id=5,
                ),
                Coupon(id=0, school_id=0, term_id=0, code='NOW'),
                Coupon(id=1, school_id=0, term_id=5, code='OLD'),
            ]
        )
        for i, role in enumerate(
            ('Admin', 'Teacher', 'Student', 'Cashier', 'SuperAdmin', 'PlatformAdmin'), 1
        ):
            db.session.add(User(id=i, username=role, role=role, school_id=0, password_hash='x'))
        db.session.commit()
    return app


def client(app, user):
    c = app.test_client()
    with c.session_transaction() as state:
        state['_user_id'] = str(user)
        state['_fresh'] = True
    return c


def test_sequence(site):
    c = client(site, 3)
    assert b'Second Term' in c.get('/student/dashboard').data
    for tid, code in [(0, 'NOW'), (5, 'NOW'), (5, 'OLD'), (5, 'OLD'), (0, 'NOW')]:
        assert (
            c.post('/student/activate-coupon', data=dict(term_id=tid, coupon_code=code)).status_code
            == 302
        )
        with site.app_context():
            if code == 'NOW' and tid == 5:
                assert not CouponActivation.query.count()
    with site.app_context():
        assert CouponActivation.query.count() == 2
        assert sequence(Student.query.one())[2] is None


def test_backfill(site):
    with site.app_context():
        s = Student.query.one()
        s.admission_term_id = s.admission_session_id = None
        s.is_active = False
        db.session.commit()
    runner = site.test_cli_runner()
    preview = runner.invoke(args=['admission-backfill'])
    assert 'SKIP' in preview.output and 'missing 1' in preview.output
    with site.app_context():
        assert Student.query.one().admission_term_id is None
    assert 'staged 1' in runner.invoke(args=['admission-backfill', '--apply']).output
    assert 'staged 0' in runner.invoke(args=['admission-backfill', '--apply']).output


@pytest.mark.parametrize('intent', REPORTS)
def test_scope(site, intent):
    url = '/admin/academic-assistant'
    for user in (1, 5):
        c = client(site, user)
        page = c.post(url, data=dict(report=intent, subject=0))
        assert (
            page.status_code == 200
            and b'PrivateOther' not in page.data
            and b'Primary One' in page.data
        )
        assert b'valid school record' in c.post(url, data=dict(report=intent, subject=3)).data
    for user in (2, 3, 4, 6):
        assert client(site, user).get(url).status_code in (302, 403)


def test_scores(site):
    c = client(site, 2)
    url = '/teacher/scores/0'
    data = {k + '_0': '0' for k in ['ca1', 'ca2', 'ass1', 'ass2', 'exam']}
    for exam, expected in [('', 15), ('0', 31)]:
        data['exam_0'] = exam
        assert c.post(url, data=data).status_code == 302
        assert c.get(url).status_code == 200
        with site.app_context():
            assert ScoreEntryStatus.query.one().component_mask == expected
            assert Score.query.one().total_score == 0
        summary = client(site, 1).get('/admin/academic-assistant').data
        assert (b'1 of 1 matching' if exam else b'0 of 1 matching') in summary
    with site.app_context():
        assert len(load_workbook(generate_school_export(0)[0]).sheetnames) == 8


def test_roster(site):
    result = client(site, 1).get('/admin/students/active.xlsx')
    sheet = load_workbook(BytesIO(result.data)).active
    assert sheet['A2'].value == '001' and sheet['B2'].data_type == 's'
    assert client(site, 3).get('/admin/students/active.xlsx').status_code == 302


@pytest.mark.parametrize('bulk', [True, False])
def test_registration(site, bulk):
    c = client(site, 1)

    def register():
        form = (
            dict(
                action='upload_csv',
                csv_file=(
                    BytesIO(b'first_name,last_name,class\nJoe,Two,Primary One\n'),
                    'test.csv',
                ),
            )
            if bulk
            else dict(action='add_manual', first_name='Joe', last_name='Two', class_id=0)
        )
        return c.post('/admin/students', data=form)

    register()
    with site.app_context():
        new = Student.query.filter_by(first_name='Joe').one()
        assert new.admission_session_id == new.admission_term_id == 0
        Term.query.update(dict(is_active=False))
        db.session.commit()
    register()
    with site.app_context():
        assert User.query.count() == 7


def test_round_trip(site):
    migration = importlib.import_module('migrations.versions.0005_grpms_v2')
    with site.app_context(), db.engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            # Recreate the previous schema for the upgrade test.
            conn.exec_driver_sql('DROP TABLE score_entry_status')
            with migration.op.batch_alter_table("students") as batch:
                for name in ("admission_session_id", "admission_term_id"):
                    batch.drop_index("ix_students_" + name)
                    batch.drop_column(name)
            migration.upgrade()
            assert inspect(conn).has_table('score_entry_status')
            migration.downgrade()
            assert not inspect(conn).has_table('score_entry_status')
            assert conn.exec_driver_sql('SELECT admission_number FROM students').scalar() == '001'


def test_coupon_generation_zero(site):
    c = client(site, 6)
    url = '/platform/coupons/generate'
    assert c.get(url + '?school_id=0&term_id=0').status_code == 200
    for tid in [0, 5]:
        c.post(url, data=dict(school_id=0, term_id=tid, quantity=1, length=8))
        with site.app_context():
            assert Coupon.query.filter_by(school_id=0, term_id=tid).count() == 2


def test_legacy_and_disabled(site):
    from app.models import SectionMarkScheme

    with site.app_context():
        db.session.add(SectionMarkScheme(school_id=0, section='Primary', comp5_max=0))
        db.session.add(Score(student_id=0, subject_id=0, term_id=0, session_id=0))
        db.session.commit()
    c = client(site, 2)
    form = {k + '_0': '0' for k in ['ca1', 'ca2', 'ass1', 'ass2']}
    c.post('/teacher/scores/0', data=form)
    with site.app_context():
        assert ScoreEntryStatus.query.count() == 0
    assert b'Unverified legacy data</td>' in client(site, 1).get('/admin/academic-assistant').data
    c.post('/teacher/scores/0', data=dict(form, verify_0='on'))
    assert b'1 of 1 matching' in client(site, 1).get('/admin/academic-assistant').data


def test_future_and_cross_session(site):
    with site.app_context():
        db.session.add_all(
            [
                AcademicSession(id=7, school_id=0, session_name='2025/2026'),
                Term(id=99, session_id=7, term_name='Third Term'),
            ]
        )
        s = Student.query.one()
        s.admission_session_id, s.admission_term_id = 7, 99
        db.session.flush()
        assert [t.id for t in sequence(s)[0]] == [99, 8, 5, 0]
        s.admission_session_id = 0
        with pytest.raises(ValueError):
            sequence(s)


def test_rollback(site, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    c = client(site, 3)

    def fail():
        raise SQLAlchemyError('failed transaction')

    monkeypatch.setattr(db.session, 'commit', fail)
    c.post('/student/activate-coupon', data=dict(term_id=5, coupon_code='OLD'))
    with site.app_context():
        assert not Coupon.query.filter_by(code='OLD').one().is_used
        assert not CouponActivation.query.count()


def test_bulk_zero(site):
    with site.app_context():
        SubjectAllocation.query.delete()
        db.session.commit()
    client(site, 1).post(
        '/admin/allocations', data=dict(action='bulk', teacher_id=0, subject_ids=0, class_ids=0)
    )
    with site.app_context():
        assert SubjectAllocation.query.one().class_id == 0


def test_provider_fallback(monkeypatch):
    from app.utils import intelligence

    monkeypatch.setenv('GRPMS_AI_ENDPOINT', 'https://example.invalid')
    monkeypatch.setenv('GRPMS_AI_KEY', 'dummy')
    monkeypatch.setenv('GRPMS_AI_MODEL', 'test')

    def unavailable(req, timeout):
        assert b'Sani' not in req.data and b'sani' not in req.data
        raise TimeoutError

    monkeypatch.setattr(intelligence, 'urlopen', unavailable)
    assert intelligence.classify('workload for Sani', 'assessment_summary') == (
        'teacher_workload',
        'fallback',
    )


def test_multilingual_export(site):
    with site.app_context():
        db.session.get(School, 0).name = 'مدرسة النجاح'
        db.session.commit()
    for user, url in [(5, '/superadmin/export'), (6, '/platform/schools/0/export')]:
        response = client(site, user).get(url)
        assert response.status_code == 200
        response.headers['Content-Disposition'].encode('ascii')
        assert 'filename*=' in response.headers['Content-Disposition']
        assert 'Students' in load_workbook(BytesIO(response.data)).sheetnames


def test_notification_markup(site):
    from flask import render_template
    from app.models import Notification

    for user, role in [(3, 'student'), (4, 'cashier')]:
        with site.test_request_context('/'):
            from flask_login import login_user

            login_user(db.session.get(User, user))
            msg = Notification(
                id=1,
                sender=db.session.get(User, 1),
                body='Hello\n  <script>bad()</script>',
                sender_id=1,
                school_id=0,
            )
            from datetime import datetime

            msg.created_at = datetime.utcnow()
            html = render_template(role + '/notifications.html', messages=[msg], sent_messages=[])
            assert 'white-space:pre-wrap' in html and 'Hello\n  &lt;script&gt;' in html


def test_cross_school_code_and_admission(site):
    with site.app_context():
        db.session.add(Coupon(school_id=2, term_id=5, code='FOREIGN'))
        db.session.commit()
    c = client(site, 3)
    c.post('/student/activate-coupon', data=dict(term_id=5, coupon_code='FOREIGN'))
    with site.app_context():
        assert CouponActivation.query.count() == 0
        student = Student.query.one()
        student.admission_term_id = None
        db.session.commit()
    c.post('/student/activate-coupon', data=dict(term_id=5, coupon_code='OLD'))
    with site.app_context():
        assert CouponActivation.query.count() == 0


def test_vacancy_and_workload(site):
    with site.app_context():
        db.session.add(
            Subject(school_id=0, subject_name='English', section='Primary', subject_code='ENG')
        )
        db.session.add(Class(school_id=0, class_name='Empty', section='Primary'))
        db.session.flush()
        db.session.add(
            SubjectAllocation(
                teacher_id=0,
                subject_id=0,
                class_id=Class.query.filter_by(class_name='Empty').one().id,
            )
        )
        db.session.commit()
    c = client(site, 1)
    path = '/admin/academic-assistant'
    assert (
        b'2 eligible pairs'
        in c.post(path, data={'question': 'Which classes have no teacher allocated?'}).data
    )
    result = c.post(path, data={'question': 'Show workload for Sani'}).data
    assert b'Sani #0' in result and b'No expected students</td>' in result
    assert b'Not started</td>' in result
    with site.app_context():
        db.session.add(
            User(id=11, username='duplicate', role='Teacher', school_id=0, password_hash='x')
        )
        db.session.add(Teacher(user_id=11, school_id=0, full_name='Sani'))
        db.session.commit()
    assert b'Select one teacher' in c.post(path, data={'question': 'Show workload for Sani'}).data


def test_calendar_duplicate(site):
    with site.app_context():
        db.session.add(Term(session_id=0, term_name='First Term'))
        db.session.commit()
        with pytest.raises(ValueError, match='Duplicate'):
            sequence(Student.query.one())
    assert 'SKIP Duplicate' in site.test_cli_runner().invoke(args=['admission-backfill']).output


def test_release_gate(site):
    c = client(site, 3)
    c.post('/student/activate-coupon', data=dict(term_id=5, coupon_code='OLD'))
    with site.app_context():
        db.session.add(
            Score(student_id=0, subject_id=0, term_id=5, session_id=0, is_released=False)
        )
        db.session.commit()
    result = c.get('/student/result/5')
    assert result.status_code == 302 and result.location.endswith('/dashboard')
