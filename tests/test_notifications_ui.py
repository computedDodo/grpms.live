import pytest
from flask import g

from app import create_app, db
from app.models import Notification, School, User
from config import TestingConfig


@pytest.fixture
def notification_app():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        school = School(name='Notification School', code='NOTIFY')
        db.session.add(school)
        db.session.flush()

        admin = User(
            username='schooladmin',
            role='Admin',
            school_id=school.id,
            is_active=True,
        )
        cashier = User(
            username='schoolcashier',
            role='Cashier',
            school_id=school.id,
            is_active=True,
        )
        admin.set_password('password')
        cashier.set_password('password')
        db.session.add_all([admin, cashier])
        db.session.commit()

        yield app, admin, cashier

        db.session.remove()
        db.drop_all()


def login(client, username):
    g.pop('_login_user', None)
    response = client.post('/login', data={
        'username': username,
        'password': 'password',
    })
    assert response.status_code == 302
    assert '/dashboard_router' in response.location
    return response


def test_inbox_shows_sender_identity(notification_app):
    app, admin, cashier = notification_app
    db.session.add(Notification(
        sender_id=cashier.id,
        school_id=admin.school_id,
        recipient_type='user',
        recipient_id=admin.id,
        subject='Question for the administrator',
        body='Please review this message.',
    ))
    db.session.commit()

    client = app.test_client()
    login(client, 'schooladmin')
    response = client.get('/admin/notifications')

    assert response.status_code == 200
    assert b'From: schoolcashier' in response.data
    assert b'(Cashier)' in response.data


def test_sender_sees_sent_message_and_individual_read_status(notification_app):
    app, admin, cashier = notification_app
    message = Notification(
        sender_id=admin.id,
        school_id=admin.school_id,
        recipient_type='user',
        recipient_id=cashier.id,
        subject='Schedule update',
        body='Please check the updated schedule.',
    )
    db.session.add(message)
    db.session.commit()

    admin_client = app.test_client()
    login(admin_client, 'schooladmin')
    response = admin_client.get('/admin/notifications')

    assert b'Sent Messages' in response.data
    assert b'To: schoolcashier (Cashier)' in response.data
    assert b'Unread' in response.data

    cashier_client = app.test_client()
    login(cashier_client, 'schoolcashier')
    read_response = cashier_client.post(
        f'/cashier/notifications/{message.id}/read'
    )
    assert read_response.status_code == 302

    db.session.expire_all()
    assert db.session.get(Notification, message.id).is_read
    login(admin_client, 'schooladmin')
    response = admin_client.get('/admin/notifications')
    assert b'>Read<' in response.data


def test_group_message_status_is_labeled_as_at_least_one_recipient(notification_app):
    app, admin, cashier = notification_app
    message = Notification(
        sender_id=admin.id,
        school_id=admin.school_id,
        recipient_type='role',
        recipient_role='Cashier',
        subject='Cashier team update',
        body='Please read this team update.',
    )
    db.session.add(message)
    db.session.commit()

    admin_client = app.test_client()
    login(admin_client, 'schooladmin')
    response = admin_client.get('/admin/notifications')
    assert b'Not yet read by any recipient' in response.data

    cashier_client = app.test_client()
    login(cashier_client, 'schoolcashier')
    cashier_client.post(f'/cashier/notifications/{message.id}/read')

    db.session.expire_all()
    assert db.session.get(Notification, message.id).is_read
    login(admin_client, 'schooladmin')
    response = admin_client.get('/admin/notifications')
    assert b'Read by at least one recipient' in response.data
