import re
from io import BytesIO
import pytest
from openpyxl import load_workbook
from sqlalchemy.exc import SQLAlchemyError
from app import db
from app.models import School, User, Teacher, Class, Student, Score, ProfileRequest
from app.utils.export import generate_school_export
from test_v2 import site, client

PROFILE = '/staff/student/0/profile'
QUEUE = '/admin/system-notifications'


def token(c):
    with c.session_transaction() as sess:
        return sess['portal_token']


def master(site):
    with site.app_context():
        db.session.get(User, 2).role = 'FormMaster'
        db.session.get(Class, 0).form_master_id = 0
        db.session.commit()
    return client(site, 2)


def correction(c):
    html = c.get(PROFILE).text
    version = re.search(r'name="version" value="([^"]+)"', html)[1]
    return dict(
        token=token(c),
        version=version,
        first_name='Amina',
        last_name='One',
        guardian_name='Guardian',
        guardian_phone='08000000001',
        field_name='Town',
        field_value='Lafia',
    )


@pytest.mark.parametrize('action', ['approve', 'reject'])
def test_decision(site, action):
    c = master(site)
    data = correction(c)
    assert c.post(PROFILE, data=data).is_json
    assert c.post(PROFILE, data=data).status_code == 409
    with site.app_context():
        assert Student.query.one().first_name == '=TEST'
        item = ProfileRequest.query.one().id
    admin = client(site, 1)
    assert '1 pending' in admin.get('/admin/dashboard').text
    assert 'System notifications' in admin.get('/admin/notifications').text
    html = admin.get(QUEUE).text
    for label in ['Sani', 'Amina', '=TEST', 'Guardian', 'Town', 'Lafia']:
        assert label in html
    url = f'{QUEUE}/{item}'
    assert admin.post(url, data={'action': action}).status_code == 400
    decision = dict(token=token(admin), action=action)
    assert admin.post(url, data=decision).status_code == 302
    assert admin.post(url, data=decision).status_code == 409
    with site.app_context():
        student = Student.query.one()
        assert ProfileRequest.query.one().reviewer_id == 1
        if action == 'approve':
            assert student.first_name == 'Amina' and student.guardian_phone == '08000000001'
            assert student.profile_fields == {'Town': 'Lafia'}
        else:
            assert student.first_name == '=TEST' and student.guardian_name is None


def test_stale(site):
    c = master(site)
    c.post(PROFILE, data=correction(c))
    admin = client(site, 5)
    data = correction(admin)
    data['first_name'] = 'Updated'
    assert admin.post(PROFILE, data=data).json['updated']
    assert (
        admin.post(QUEUE + '/1', data=dict(token=token(admin), action='approve')).status_code == 409
    )
    with site.app_context():
        assert Student.query.one().first_name == 'Updated'


def test_isolation(site):
    for uid in (2, 4):
        c = client(site, uid)
        assert 'Read only' in c.get(PROFILE).text
        assert c.get(QUEUE).status_code in (302, 403)
        assert c.post(PROFILE, data={}).status_code == 400
    assert client(site, 3).get(PROFILE).status_code in (302, 403)
    c = master(site)
    data = correction(c)
    with site.app_context():
        db.session.get(Class, 0).form_master_id = None
        db.session.get(User, 1).school_id = 2
        db.session.commit()
    assert c.post(PROFILE, data=data).status_code == 403
    assert client(site, 1).get(PROFILE).status_code == 404


def test_access(site):
    p = client(site, 6)
    staff = client(site, 1)
    with site.app_context():
        db.session.get(User, 1).set_password('password')
        db.session.commit()
    assert staff.get('/admin/dashboard').status_code == 200
    assert 'Suspend' in p.get('/platform/dashboard').text
    url = '/platform/schools/0/toggle-active'
    assert p.post(url, data={'action': 'archive'}).status_code == 400
    for action, state in [
        ('suspend', 'Suspended'),
        ('archive', 'Archived'),
        ('restore', 'Suspended'),
        ('reactivate', 'Active'),
    ]:
        assert p.post(url, data=dict(token=token(p), action=action)).status_code == 302
        with site.app_context():
            assert db.session.get(School, 0).access_state == state
            assert Student.query.count() == 1
        if action == 'suspend':
            assert staff.get('/admin/dashboard').location.endswith('/login')
        if action == 'archive':
            assert 'Alpha' in p.get('/platform/dashboard?view=archive').text
            assert 'Alpha' not in p.get('/platform/dashboard').text
        login = site.test_client().post('/login', data=dict(username='Admin', password='password'))
        assert login.location.endswith('/login') == (state != 'Active')


def test_absence(site):
    c = client(site, 2)
    url = '/teacher/scores/0'
    assert 'Submit Scores' in c.get(url).text
    c.post(url, data=dict(ca1_0='0', ca2_0='7', ass1_0='8', ass2_0='9', abs_exam_0='1'))
    with site.app_context():
        s = Score.query.one()
        assert s.component(0) == 0 and s.component(4) == 'ABS' and s.total_score == 24
        assert s.entry_status.component_mask == 15 and not s.wholly_absent
        values = list(load_workbook(generate_school_export(0)[0])['Scores'].values)[-1]
        assert 'ABS' in values and 24 in values
    assert b'1 of 1 matching' in client(site, 1).get('/admin/academic-assistant').data
    c.post(url, data={'abs_' + k + '_0': '1' for k in ('ca1', 'ca2', 'ass1', 'ass2', 'exam')})
    with site.app_context():
        assert Score.query.one().wholly_absent
        assert Score.query.one().total_score == 0
    c.post(url, data=dict(abs_exam_0='1', exam_0='42'))
    with site.app_context():
        assert Score.query.one().wholly_absent
    c.post(url, data=dict(exam_0='0'))
    with site.app_context():
        assert Score.query.one().absence_mask == 0


def test_failure(site, monkeypatch):
    def fail():
        raise SQLAlchemyError('PRIVATE DATABASE INFORMATION')

    monkeypatch.setattr(db.session, 'commit', fail)
    c = client(site, 2)
    for accept in ['text/html', 'application/json']:
        r = c.post('/teacher/scores/0', data=dict(exam_0=10), headers={'Accept': accept})
        assert r.status_code == 500 and 'Reference' in r.text
        assert 'PRIVATE DATABASE' not in r.text
    with site.app_context():
        assert not Score.query.count()


def test_export_tab(site):
    c = client(site, 5)
    assert 'Export School Data' not in c.get('/superadmin/dashboard').text
    assert 'Export School Data' in c.get('/superadmin/exports').text
    assert 'GRPMS 2.0' not in c.get('/admin/academic-assistant').text
    assert client(site, 2).get('/superadmin/exports').status_code in (302, 403)


def test_legacy_zero_remains_unclassified(site):
    with site.app_context():
        db.session.add(
            Score(student_id=0, subject_id=0, term_id=0, session_id=0, exam=0, total_score=0)
        )
        db.session.commit()
    client(site, 2).post('/teacher/scores/0', data={'abs_exam_0': '1'})
    with site.app_context():
        score = Score.query.one()
        assert score.entry_status is None and score.component(4) == 0 and not score.wholly_absent


def test_no_leak_on_read_error(site, monkeypatch):
    from sqlalchemy import event

    def fail(*args):
        raise SQLAlchemyError('PRIVATE DATABASE INFORMATION')

    with site.app_context():
        engine = db.engine
        event.listen(engine, 'before_cursor_execute', fail)
    try:
        r = client(site, 1).get('/admin/dashboard')
        assert r.status_code == 500 and 'Reference' in r.text and 'PRIVATE DATABASE' not in r.text
    finally:
        event.remove(engine, 'before_cursor_execute', fail)


def test_disable_assignment_before_review(site):
    c = master(site)
    assert c.post(PROFILE, data=correction(c)).status_code == 200
    with site.app_context():
        db.session.get(Class, 0).form_master_id = None
        db.session.commit()
    a = client(site, 1)
    a.get(QUEUE)
    assert a.post(QUEUE + '/1', data=dict(token=token(a), action='approve')).status_code == 409
    with site.app_context():
        assert Student.query.one().first_name == '=TEST'


def test_profile_server_validation(site):
    c = master(site)
    data = correction(c)
    assert c.post(PROFILE, data=dict(data, guardian_phone='bad')).status_code == 400
    assert c.post(PROFILE, data=dict(data, field_name='Guardian phone')).status_code == 400
    with site.app_context():
        assert ProfileRequest.query.count() == 0


def test_absent_report_and_school_boundary(site):
    from app.models import CouponActivation, Term, AcademicSession
    from flask import render_template

    c = client(site, 2)
    c.post(
        '/teacher/scores/0',
        data={'abs_' + k + '_0': '1' for k in ('ca1', 'ca2', 'ass1', 'ass2', 'exam')},
    )
    with site.test_request_context('/'):
        html = render_template(
            'student/result.html',
            student=Student.query.one(),
            school=db.session.get(School, 0),
            scores=Score.query.all(),
            term=db.session.get(Term, 0),
            session_obj=AcademicSession.query.one(),
            total_marks=0,
            average=0,
            total_subjects=1,
            class_size=1,
        )
        assert html.count('ABS') >= 7 and 'Absent' in html
    f = master(site)
    f.post(PROFILE, data=correction(f))
    with site.app_context():
        db.session.get(User, 1).school_id = 2
        db.session.commit()
    a = client(site, 1)
    assert 'Amina' not in a.get(QUEUE).text
    with a.session_transaction() as sess:
        sess['portal_token'] = 'test'
    assert a.post(QUEUE + '/1', data=dict(token='test', action='approve')).status_code == 404
