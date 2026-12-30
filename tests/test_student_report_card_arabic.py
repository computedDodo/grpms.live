from pathlib import Path
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader, select_autoescape
import pytest


TEMPLATE_DIR = Path(__file__).resolve().parents[1] / 'app' / 'templates'


@pytest.fixture
def render_report_card():
    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(('html', 'xml')),
    )
    template = environment.get_template('student/result.html')
    environment.globals['url_for'] = lambda endpoint, **values: f'/{endpoint}'

    def render(show_arabic, arabic_names):
        subjects = [] if not arabic_names else [
            SimpleNamespace(subject_name='Mathematics', arabic_name=arabic_names[0]),
            SimpleNamespace(subject_name='Science', arabic_name=arabic_names[1]),
        ]
        scores = [
            SimpleNamespace(
                subject=subject,
                ca_1=8,
                ca_2=9,
                assign_1=10,
                assign_2=9,
                exam=55,
                total_score=91,
                grade='A',
                remark='Excellent',
            )
            for subject in subjects
        ]
        return template.render(
            student=SimpleNamespace(
                first_name='Demo',
                last_name='Student',
                admission_number='DEMO001',
                student_class=None,
            ),
            school=SimpleNamespace(
                name='Demo School',
                motto='',
                logo_path=None,
                stamp_path=None,
                signature_path=None,
                principal_name='Principal',
                show_arabic_column=show_arabic,
            ),
            scores=scores,
            term=SimpleNamespace(term_name='First Term'),
            session_obj=SimpleNamespace(session_name='2026/2027'),
            total_marks=182,
            total_subjects=len(scores),
            average=91,
            class_size=20,
        )

    return render


def test_arabic_column_is_rendered_at_rightmost_position(render_report_card):
    html = render_report_card(True, ['الرياضيات', 'العلوم'])

    assert 'المادة' in html
    assert 'dir="rtl"' in html

    # Arabic header must come after the Remark header.
    assert html.index('Remark') < html.index('المادة')

    # Each Arabic name must follow its corresponding English subject
    # and remark, with both Arabic names at the end of their rows.
    first_arabic = html.index('الرياضيات')
    second_english = html.index('Science')
    second_remark = html.index('Excellent', first_arabic)

    assert html.index('Mathematics') < first_arabic
    assert html.index('Excellent') < first_arabic
    assert second_english < second_remark < html.index('العلوم')


def test_arabic_column_is_hidden_when_school_setting_is_disabled(render_report_card):
    html = render_report_card(False, ['الرياضيات', 'العلوم'])

    assert 'المادة' not in html
    assert 'الرياضيات' not in html
    assert 'Mathematics' in html
    assert 'colspan="9"' in render_report_card(False, [])


def test_missing_arabic_name_renders_empty_cell_without_breaking_row(render_report_card):
    html = render_report_card(True, [None, 'العلوم'])

    assert 'المادة' in html
    assert 'Mathematics' in html
    assert 'Science' in html
    assert 'العلوم' in html
    assert 'colspan="10"' in render_report_card(True, [])
    assert '<td class="arabic-subj" dir="rtl"></td>' in html
