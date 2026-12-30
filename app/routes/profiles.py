"""School access, staff profile corrections and administrative review."""

from datetime import datetime
import re
import secrets
from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
    jsonify,
)
from flask_login import current_user, login_required, logout_user
from itsdangerous import URLSafeSerializer
from flask import current_app
from app import db
from app.models import Class, Teacher, Student, ProfileRequest, SubjectAllocation, School
from app.utils.decorators import admin_required, school_staff_required

bp = Blueprint('profiles', __name__)
LABELS = {
    'first_name': 'First name',
    'last_name': 'Last name',
    'guardian_name': 'Guardian name',
    'guardian_phone': 'Guardian phone',
}
ADMINS = ('Admin', 'SuperAdmin')


def token():
    return session.setdefault('portal_token', secrets.token_urlsafe(32))


def check_token():
    key = session.get('portal_token')
    if not key or not secrets.compare_digest(request.form.get('token', '').encode(), key.encode()):
        abort(400, 'Refresh this page before submitting again.')


def school_guard():
    if request.endpoint == 'static' or not current_user.is_authenticated:
        return
    if current_user.is_platform_admin:
        # Archived schools cannot be edited via bookmarked management links.
        if request.blueprint == 'platform' and request.endpoint != 'platform.toggle_school_active':
            school_id = (request.view_args or {}).get('school_id')
            if school_id is None:
                school_id = request.values.get('school_id', type=int)
            if (
                school_id is not None
                and School.query.filter_by(id=school_id)
                .filter(School.archived_at.is_not(None))
                .first()
            ):
                abort(403)
        return
    if not current_user.school or current_user.school.access_state != 'Active':
        logout_user()
        session.pop('portal_token', None)
        flash('School access is paused. Contact your school administrator.', 'warning')
        return redirect(url_for('auth.login'))


def snapshot(student):
    return {
        **{k: getattr(student, k) or '' for k in LABELS},
        'profile_fields': student.profile_fields or {},
    }


def signature(student):
    return (
        URLSafeSerializer(current_app.secret_key, salt='student-profile')
        .make_signer()
        .get_signature(
            current_app.json.dumps(
                [student.id, student.school_id, student.current_class_id, snapshot(student)],
                sort_keys=True,
            ).encode()
        )
        .decode()
    )


def apply_changes(student, values):
    for key in (*LABELS, 'profile_fields'):
        setattr(student, key, values[key])


def manages(user, student):
    if user.role != 'FormMaster' or not user.is_active or user.school_id != student.school_id:
        return False
    teacher = Teacher.query.filter_by(
        user_id=user.id, school_id=student.school_id, is_active=True
    ).first()
    return bool(
        teacher
        and Class.query.filter_by(
            id=student.current_class_id, school_id=student.school_id, form_master_id=teacher.id
        ).first()
    )


def read_form():
    data = {k: request.form.get(k, '').strip() for k in LABELS}
    for k, limit in zip(LABELS, (64, 64, 120, 32)):
        if len(data[k]) > limit or (k in ('first_name', 'last_name') and not data[k]):
            abort(400, f'Check {LABELS[k].lower()} (maximum {limit} characters).')
    phone = data['guardian_phone']
    if phone and (
        not re.fullmatch(r'\+?[0-9() .-]+', phone) or not 7 <= sum(c.isdigit() for c in phone) <= 15
    ):
        abort(400, 'Enter a guardian phone number with 7 to 15 digits.')
    extra = {}
    keys = request.form.getlist('field_name')
    values = request.form.getlist('field_value')
    if len(keys) != len(values) or len(keys) > 12:
        abort(400, 'Use up to 12 additional fields.')
    seen = {v.casefold() for v in LABELS.values()}
    for key, value in zip(keys, values):
        key, value = key.strip(), value.strip()
        if not key and not value:
            continue
        if not key or not value or key.casefold() in seen or len(key) > 48 or len(value) > 160:
            abort(400, 'Each additional field needs a unique label and a value.')
        seen.add(key.casefold())
        extra[key] = value
    return dict(data, profile_fields=extra)


@bp.route('/staff/student/<int:student_id>/profile', methods=['GET', 'POST'])
@login_required
@school_staff_required
def profile(student_id):
    sid = current_user.school_id
    query = Student.query.filter_by(id=student_id, school_id=sid)
    if request.method == 'POST':
        check_token()
        query = query.with_for_update()
    student = query.first_or_404()
    admin = current_user.role in ADMINS
    master = manages(current_user, student)
    if not admin and not master and current_user.role != 'Cashier':
        teacher = Teacher.query.filter_by(
            user_id=current_user.id, school_id=sid, is_active=True
        ).first()
        if (
            not teacher
            or not Class.query.filter_by(id=student.current_class_id, school_id=sid).first()
            or not SubjectAllocation.query.filter_by(
                teacher_id=teacher.id, class_id=student.current_class_id
            ).first()
        ):
            abort(403)
    editable = student.is_active and (admin or master)
    before = snapshot(student)
    if request.method == 'GET':
        return render_template(
            'shared/profile.html',
            student=student,
            values=before,
            labels=LABELS,
            editable=editable,
            admin=admin,
            version=signature(student),
        )
    if not editable:
        abort(403)
    if request.form.get('version') != signature(student):
        abort(409, 'This profile changed. Reopen it and review the latest details.')
    data = read_form()
    if data == before:
        abort(400, 'No profile details have changed.')
    pending = ProfileRequest.query.filter_by(school_id=sid, student_id=student.id, state='Pending')
    if admin:
        apply_changes(student, data)
        message = 'Student profile updated.'
    else:
        if pending.with_for_update().first():
            abort(409, 'A correction for this student is already awaiting review.')
        db.session.add(
            ProfileRequest(
                school_id=sid,
                student_id=student.id,
                requester_id=current_user.id,
                before=before,
                proposed=data,
            )
        )
        message = (
            'Request sent to the school admin. The student record is unchanged pending approval.'
        )
    db.session.commit()
    return jsonify(message=message, updated=admin)


def pending_count():
    if current_user.is_authenticated and current_user.role in ADMINS:
        return ProfileRequest.query.filter_by(
            school_id=current_user.school_id, state='Pending'
        ).count()
    return 0


@bp.get('/admin/system-notifications')
@login_required
@admin_required
def queue():
    items = (
        ProfileRequest.query.filter_by(school_id=current_user.school_id)
        .order_by((ProfileRequest.state == 'Pending').desc(), ProfileRequest.id.desc())
        .all()
    )
    return render_template('admin/profile_queue.html', items=items, labels=LABELS)


@bp.post('/admin/system-notifications/<int:item_id>')
@login_required
@admin_required
def decide(item_id):
    check_token()
    sid = current_user.school_id
    item = (
        ProfileRequest.query.filter_by(id=item_id, school_id=sid).with_for_update().first_or_404()
    )
    action = request.form.get('action')
    if action not in ('approve', 'reject'):
        abort(400)
    if item.state != 'Pending':
        abort(409, 'This request has already been reviewed.')
    if item.requester_id == current_user.id:
        abort(403)
    student = (
        Student.query.filter_by(id=item.student_id, school_id=sid).with_for_update().first_or_404()
    )
    if action == 'approve':
        if (
            not student.is_active
            or snapshot(student) != item.before
            or not manages(item.requester, student)
        ):
            abort(
                409,
                'The record or assignment has changed. Reject the outdated request and ask for a new one.',
            )
        apply_changes(student, item.proposed)
    item.state = 'Approved' if action == 'approve' else 'Rejected'
    item.reviewer_id = current_user.id
    item.reviewed_at = datetime.utcnow()
    db.session.commit()
    flash('Profile request ' + item.state.lower() + '.', 'success')
    return redirect(url_for('profiles.queue'))
