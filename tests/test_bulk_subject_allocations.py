import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import create_app, db
from app.models import (
    School,
    User,
    Teacher,
    Class,
    Subject,
    SubjectAllocation,
)
from config import TestingConfig


@pytest.fixture
def allocation_app():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        school = School(name='Alpha School', code='ALPHA')
        other_school = School(name='Beta School', code='BETA')
        db.session.add_all([school, other_school])
        db.session.flush()

        admin = User(username='admin', role='Admin', school_id=school.id, is_active=True)
        admin.set_password('password')
        unauthorized = User(username='cashier', role='Cashier', school_id=school.id, is_active=True)
        unauthorized.set_password('password')
        teacher_user = User(username='teacher', role='Teacher', school_id=school.id, is_active=True)
        teacher_user.set_password('password')
        other_teacher_user = User(username='teacher2', role='Teacher', school_id=other_school.id, is_active=True)
        other_teacher_user.set_password('password')
        db.session.add_all([admin, unauthorized, teacher_user, other_teacher_user])
        db.session.flush()

        teacher = Teacher(
            user_id=teacher_user.id,
            school_id=school.id,
            full_name='Mr Musa',
            title='Mr',
            is_active=True,
        )
        other_teacher = Teacher(
            user_id=other_teacher_user.id,
            school_id=other_school.id,
            full_name='Ms Beta',
            title='Ms',
            is_active=True,
        )
        db.session.add_all([teacher, other_teacher])
        db.session.flush()

        subjects = [
            Subject(school_id=school.id, subject_name='Mathematics', subject_code='MTH'),
            Subject(school_id=school.id, subject_name='Basic Science', subject_code='SCI'),
        ]
        other_subject = Subject(school_id=other_school.id, subject_name='Foreign Subject', subject_code='FOR')
        classes = [
            Class(school_id=school.id, class_name='JSS 1A'),
            Class(school_id=school.id, class_name='JSS 1B'),
        ]
        other_class = Class(school_id=other_school.id, class_name='JSS 9A')
        db.session.add_all(subjects + [other_subject] + classes + [other_class])
        db.session.commit()

        yield app, {
            'school': school,
            'other_school': other_school,
            'admin': admin,
            'unauthorized': unauthorized,
            'teacher': teacher,
            'other_teacher': other_teacher,
            'subjects': subjects,
            'other_subject': other_subject,
            'classes': classes,
            'other_class': other_class,
        }

        db.session.remove()
        db.drop_all()


def login(client, username):
    return client.post('/login', data={
        'username': username,
        'password': 'password',
    })


def post_bulk(client, teacher_id, subject_ids, class_ids):
    data = {
        'action': 'bulk',
        'teacher_id': str(teacher_id),
        'subject_ids': [str(subject_id) for subject_id in subject_ids],
        'class_ids': [str(class_id) for class_id in class_ids],
    }
    return client.post('/admin/allocations', data=data)


def test_authorized_admin_creates_all_subject_class_combinations(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    assert login(client, 'admin').status_code == 302

    response = post_bulk(
        client,
        data['teacher'].id,
        [subject.id for subject in data['subjects']],
        [cls.id for cls in data['classes']],
    )

    assert response.status_code == 302
    assert SubjectAllocation.query.count() == 4
    assert {
        (allocation.subject_id, allocation.class_id)
        for allocation in SubjectAllocation.query.all()
    } == {
        (subject.id, cls.id)
        for subject in data['subjects']
        for cls in data['classes']
    }


@pytest.mark.parametrize(
    ('subject_ids', 'class_ids', 'missing'),
    [
        ([], [1], 'at least one subject'),
        ([1], [], 'at least one class'),
        ([999], [1], 'invalid'),
    ],
)
def test_bulk_rejects_empty_or_invalid_selections(allocation_app, subject_ids, class_ids, missing):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    response = post_bulk(client, data['teacher'].id, subject_ids, class_ids)

    assert response.status_code == 302
    assert SubjectAllocation.query.count() == 0


def test_missing_teacher_is_rejected(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    response = client.post('/admin/allocations', data={
        'action': 'bulk',
        'subject_ids': [str(data['subjects'][0].id)],
        'class_ids': [str(data['classes'][0].id)],
    })

    assert response.status_code == 302
    assert SubjectAllocation.query.count() == 0


def test_cross_school_teacher_subject_and_class_are_rejected(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    post_bulk(
        client,
        data['other_teacher'].id,
        [data['subjects'][0].id],
        [data['classes'][0].id],
    )
    post_bulk(
        client,
        data['teacher'].id,
        [data['other_subject'].id],
        [data['classes'][0].id],
    )
    post_bulk(
        client,
        data['teacher'].id,
        [data['subjects'][0].id],
        [data['other_class'].id],
    )

    assert SubjectAllocation.query.count() == 0


def test_unauthorized_user_cannot_view_or_submit_bulk(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'cashier')

    assert client.get('/admin/allocations').status_code == 302
    assert post_bulk(
        client,
        data['teacher'].id,
        [data['subjects'][0].id],
        [data['classes'][0].id],
    ).status_code == 302
    assert SubjectAllocation.query.count() == 0


def test_existing_allocations_are_skipped_and_resubmission_has_no_duplicates(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    db.session.add(SubjectAllocation(
        teacher_id=data['teacher'].id,
        subject_id=data['subjects'][0].id,
        class_id=data['classes'][0].id,
    ))
    db.session.commit()

    subject_ids = [subject.id for subject in data['subjects']]
    class_ids = [cls.id for cls in data['classes']]
    post_bulk(client, data['teacher'].id, subject_ids, class_ids)
    post_bulk(client, data['teacher'].id, subject_ids, class_ids)

    assert SubjectAllocation.query.count() == 4


def test_commit_failure_rolls_back_bulk_batch(allocation_app, monkeypatch):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    def fail_commit():
        raise SQLAlchemyError('simulated commit failure')

    monkeypatch.setattr(db.session, 'commit', fail_commit)

    post_bulk(
        client,
        data['teacher'].id,
        [subject.id for subject in data['subjects']],
        [cls.id for cls in data['classes']],
    )

    assert SubjectAllocation.query.count() == 0
    assert db.session.is_active


def test_concurrent_conflict_does_not_duplicate_and_session_remains_usable(
    allocation_app,
    monkeypatch,
):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    original_commit = db.session.commit
    first_commit = True

    def conflict_commit():
        nonlocal first_commit
        if first_commit:
            first_commit = False
            db.session.rollback()
            db.session.add(SubjectAllocation(
                teacher_id=data['other_teacher'].id,
                subject_id=data['subjects'][0].id,
                class_id=data['classes'][0].id,
            ))
            original_commit()
            raise IntegrityError('simulated uniqueness race', None, Exception())
        return original_commit()

    monkeypatch.setattr(db.session, 'commit', conflict_commit)

    post_bulk(
        client,
        data['teacher'].id,
        [subject.id for subject in data['subjects']],
        [data['classes'][0].id],
    )

    assert SubjectAllocation.query.count() == 2
    assert SubjectAllocation.query.filter_by(
        subject_id=data['subjects'][0].id,
        class_id=data['classes'][0].id,
    ).count() == 1
    assert SubjectAllocation.query.filter_by(
        subject_id=data['subjects'][1].id,
        class_id=data['classes'][0].id,
    ).count() == 1
    assert db.session.is_active


def test_existing_single_and_batch_class_workflows_still_work(allocation_app):
    app, data = allocation_app
    client = app.test_client()
    login(client, 'admin')

    single_response = client.post('/admin/allocations', data={
        'action': 'single',
        'teacher_id': str(data['teacher'].id),
        'subject_id': str(data['subjects'][0].id),
        'class_id': str(data['classes'][0].id),
    })
    assert single_response.status_code == 302
    assert SubjectAllocation.query.count() == 1

    batch_response = client.post('/admin/allocations', data={
        'action': 'batch',
        'teacher_id': str(data['teacher'].id),
        'subject_id': str(data['subjects'][1].id),
        'level_keyword': 'JSS 1',
    })
    assert batch_response.status_code == 302
    assert SubjectAllocation.query.count() == 3


def test_uniqueness_constraint_still_rejects_duplicate_pair(allocation_app):
    app, data = allocation_app
    db.session.add_all([
        SubjectAllocation(
            teacher_id=data['teacher'].id,
            subject_id=data['subjects'][0].id,
            class_id=data['classes'][0].id,
        ),
        SubjectAllocation(
            teacher_id=data['other_teacher'].id,
            subject_id=data['subjects'][0].id,
            class_id=data['classes'][0].id,
        ),
    ])
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
