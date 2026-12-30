"""Read-only reports. The classifier never receives records or query access."""

from collections import Counter, defaultdict
import json
import os
import re
from urllib.request import Request, urlopen
from sqlalchemy.orm import joinedload
from app.models import (
    Class,
    Student,
    Subject,
    SubjectAllocation,
    Teacher,
    User,
    Score,
    SectionMarkScheme,
)

REPORTS = {
    'assessment_summary': 'Score entry',
    'assessment_staff_list': 'Staff progress',
    'vacancy_list': 'Vacancies',
    'teacher_workload': 'Teacher workload',
}
STATUSES = (
    'Completed',
    'Partially completed',
    'Not started',
    'No expected students',
    'Unverified legacy data',
    'Vacant',
    'Section review',
)


def classify(question, choice):
    if choice not in REPORTS:
        raise ValueError('Select a listed report.')
    if not question:
        return choice, 'menu'
    if len(question) > 300:
        raise ValueError('Keep your question under 300 characters.')
    words = re.findall('[a-z]+', question.lower())
    # Only reporting vocabulary leaves the server. Never send the raw question.
    vocabulary = set(
        (
            'assessment scores score assignments assigned subjects classes class '
            'teacher teachers staff completed completion started partially outstanding '
            'summary list how many status progress unassigned vacant vacancies vacancy '
            'no without allocated workload allocation allocations entry each incomplete '
            'missing not done finished who has submitted'
        ).split()
    )
    tokens = [w for w in words if w in vocabulary]
    if not tokens:
        raise ValueError('Choose a report or try a suggested question.')
    endpoint = os.getenv('GRPMS_AI_ENDPOINT', '')
    key, model = os.getenv('GRPMS_AI_KEY'), os.getenv('GRPMS_AI_MODEL')
    source = 'local'
    if endpoint.startswith('https://') and model and key:
        payload = dict(
            model=model,
            messages=[
                dict(
                    role='system', content='Return exactly one report ID from ' + ', '.join(REPORTS)
                ),
                dict(role='user', content=' '.join(tokens)),
            ],
        )
        try:
            req = Request(
                endpoint,
                json.dumps(payload).encode(),
                {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key},
            )
            with urlopen(req, timeout=5) as result:
                intent = json.loads(result.read(16384))['choices'][0]['message']['content'].strip()
            if intent in REPORTS:
                return intent, 'api'
        except (OSError, ValueError, AttributeError, KeyError, IndexError, TypeError):
            pass
        source = 'fallback'
    if set(tokens) & {'vacant', 'vacancy', 'vacancies', 'unassigned', 'without', 'no', 'missing'}:
        return 'vacancy_list', source
    if 'workload' in tokens or 'assigned' in tokens:
        return 'teacher_workload', source
    if set(tokens) & {'teachers', 'teacher', 'staff', 'each', 'who'}:
        return 'assessment_staff_list', source
    return 'assessment_summary', source


def options(sid):
    teachers = (
        Teacher.query.join(User)
        .filter(
            Teacher.school_id == sid,
            User.school_id == sid,
            Teacher.is_active.is_(True),
            User.is_active.is_(True),
            User.role.in_(['Teacher', 'FormMaster']),
        )
        .order_by(Teacher.full_name)
    )
    return {
        'teacher': {t.id: t.full_name for t in teachers},
        'class': {
            c.id: c.class_name
            for c in Class.query.filter_by(school_id=sid).order_by(Class.class_name)
        },
        'subject': {
            s.id: s.subject_name
            for s in Subject.query.filter_by(school_id=sid).order_by(Subject.subject_name)
        },
    }


def progress(cohort, marks, allocation, scheme):
    if not cohort:
        return 'No expected students', 0
    enabled = sum(1 << i for i in range(5) if not scheme or getattr(scheme, f'comp{i+1}_max') > 0)
    verified = legacy = started = 0
    for student_id in cohort:
        score = marks.get((student_id, allocation.subject_id))
        if not score:
            continue
        evidence = score.entry_status
        if not evidence:
            legacy += 1
        elif (
            evidence.allocation_id == allocation.id and evidence.teacher_id == allocation.teacher_id
        ):
            started += 1
            if (
                enabled
                and (evidence.component_mask | (evidence.absence_mask or 0)) & enabled == enabled
                and not (scheme and scheme.comp6_max)
            ):
                verified += 1
    if legacy:
        return 'Unverified legacy data', verified
    if verified == len(cohort):
        return 'Completed', verified
    return ('Partially completed' if started else 'Not started'), verified


def report(sid, session, term, choices, filters, intent):
    if session.school_id != sid or term.session_id != session.id:
        raise ValueError('Check your academic calendar.')
    classes = {c.id: c for c in Class.query.filter_by(school_id=sid)}
    subjects = {s.id: s for s in Subject.query.filter_by(school_id=sid)}
    pairs = {
        (a.class_id, a.subject_id): a
        for a in SubjectAllocation.query.filter(
            SubjectAllocation.class_id.in_(classes.keys()),
            SubjectAllocation.subject_id.in_(subjects.keys()),
        )
    }
    rows = []
    if intent == 'vacancy_list':
        for c in classes.values():
            for s in subjects.values():
                if (c.id, s.id) in pairs:
                    continue
                if s.section in ('All Sections', c.section):
                    status = 'Vacant'
                elif c.section == 'Secondary' and s.section in (
                    'Junior Secondary',
                    'Senior Secondary',
                ):
                    status = 'Section review'
                else:
                    continue
                rows.append(dict(teacher=None, subject=s.id, **{'class': c.id}, status=status))
    else:
        cohorts = defaultdict(list)
        for student_id, class_id in Student.query.with_entities(
            Student.id, Student.current_class_id
        ).filter_by(school_id=sid, is_active=True):
            cohorts[class_id].append(student_id)
        marks = {
            (s.student_id, s.subject_id): s
            for s in Score.query.options(joinedload(Score.entry_status))
            .join(Student)
            .filter(
                Student.school_id == sid,
                Student.is_active.is_(True),
                Score.subject_id.in_(subjects.keys()),
                Score.session_id == session.id,
                Score.term_id == term.id,
            )
        }
        schemes = {m.section: m for m in SectionMarkScheme.query.filter_by(school_id=sid)}
        for (cid, sub), a in pairs.items():
            cohort = cohorts[cid]
            status, count = progress(cohort, marks, a, schemes.get(classes[cid].section))
            rows.append(
                dict(
                    teacher=a.teacher_id if a.teacher_id in choices['teacher'] else None,
                    subject=sub,
                    **{'class': cid},
                    status=status,
                    count=count,
                    expected=len(cohort),
                )
            )
    rows = [r for r in rows if all(r[k] == v for k, v in filters.items())]
    totals = Counter(r['status'] for r in rows)
    staff = []
    if intent in ('assessment_staff_list', 'teacher_workload'):
        for tid, name in choices['teacher'].items():
            assigned = [r for r in rows if r['teacher'] == tid]
            if not assigned and filters and filters != {'teacher': tid}:
                continue
            staff.append(
                dict(
                    name=name,
                    id=tid,
                    subjects=len({r['subject'] for r in assigned}),
                    classes=len({r['class'] for r in assigned}),
                    count=len(assigned),
                    counts=Counter(r['status'] for r in assigned),
                )
            )
    return rows, totals, staff
