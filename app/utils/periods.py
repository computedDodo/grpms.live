"""School calendars, admission boundaries and activation order."""

import re
import click
from app import db
from app.models import AcademicSession, Term, School, Student, CouponActivation, Coupon

TERMS = ('First Term', 'Second Term', 'Third Term')


def active_period(school_id):
    sessions = AcademicSession.query.filter_by(school_id=school_id, is_active=True).all()
    terms = (
        Term.query.join(AcademicSession)
        .filter(AcademicSession.school_id == school_id, Term.is_active.is_(True))
        .all()
    )
    if len(sessions) != 1 or len(terms) != 1 or terms[0].session_id != sessions[0].id:
        raise ValueError(
            'Check the school calendar. Select one active session and a matching active term.'
        )
    return sessions[0], terms[0]


def calendar_key(term):
    match = re.fullmatch(r'(\d{4})\s*[/–-]\s*(\d{4})', term.session.session_name.strip())
    if not match or int(match[2]) != int(match[1]) + 1 or term.term_name not in TERMS:
        raise ValueError('The academic calendar requires administrator review.')
    return int(match[1]), TERMS.index(term.term_name)


def calendar(school_id):
    terms = Term.query.join(AcademicSession).filter(AcademicSession.school_id == school_id).all()
    ordered = sorted(terms, key=calendar_key)
    if len({calendar_key(t) for t in terms}) != len(terms):
        raise ValueError('Duplicate terms require administrator review.')
    return ordered


def sequence(student):
    _, current = active_period(student.school_id)
    ordered = calendar(student.school_id)
    admission = next(
        (
            t
            for t in ordered
            if t.id == student.admission_term_id and t.session_id == student.admission_session_id
        ),
        None,
    )
    if not admission or calendar_key(admission) > calendar_key(current):
        raise ValueError('Ask your administrator to verify your admission period.')
    due = ordered[ordered.index(admission) : ordered.index(current) + 1]
    done = {
        a.term_id
        for a in CouponActivation.query.join(Coupon).filter(
            CouponActivation.student_id == student.id,
            Coupon.school_id == student.school_id,
            Coupon.term_id == CouponActivation.term_id,
        )
    }
    return due, done, next((t for t in due if t.id not in done), None)


def register_commands(app):
    @app.cli.command('admission-backfill')
    @click.option('--apply', is_flag=True, help='Write missing pairs in one transaction.')
    def backfill(apply):
        click.echo('APPLY' if apply else 'PREVIEW ONLY')
        for school in School.query.order_by(School.id):
            students = Student.query.filter_by(school_id=school.id)
            missing = students.filter_by(admission_session_id=None, admission_term_id=None)
            partial = students.filter(
                Student.admission_session_id.is_(None) != Student.admission_term_id.is_(None)
            ).count()
            click.echo(
                f'{school.id} {school.name} | missing {missing.count()} | partial (skipped) {partial}'
            )
            try:
                session, term = active_period(school.id)
                calendar(school.id)
            except ValueError as error:
                click.echo(f'  SKIP {error}')
                continue
            click.echo(f'  {session.session_name} ({session.id}) / {term.term_name} ({term.id})')
            if apply:
                count = missing.update(
                    dict(admission_session_id=session.id, admission_term_id=term.id)
                )
                click.echo(f'  staged {count}')
        if apply:
            db.session.commit()
            click.echo('Committed')
