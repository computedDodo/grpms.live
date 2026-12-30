from datetime import datetime
import secrets
from flask import request, jsonify, current_app
from werkzeug.exceptions import HTTPException
from markupsafe import escape
from app import db


def error_response(error):
    status = error.code if isinstance(error, HTTPException) else 500
    ref = secrets.token_hex(5).upper()
    when = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    endpoint = request.endpoint or 'portal'
    if status >= 500:
        try:
            db.session.rollback()
        except Exception:
            current_app.logger.error('Incident %s rollback failed', ref)
        current_app.logger.error(
            'Incident %s %s %s %s',
            ref,
            endpoint,
            request.method,
            type(error).__name__,
            exc_info=False,
        )
    message = {
        400: 'Check the submitted details and refresh the page.',
        403: 'Your account does not have access to this action.',
        404: 'This page or record could not be found.',
        409: 'The record changed. Refresh before trying again.',
        413: 'This upload or form is too large.',
    }.get(status, 'The portal could not complete this request.')
    if status in (400, 409) and request.blueprint == 'profiles' and error.description:
        message = error.description
    if request.method == 'POST' and status >= 500:
        message += ' Check the record before submitting again.'
    detail = f'HTTP {status} · {endpoint} · {when} · Reference {ref}'
    if request.accept_mimetypes.best == 'application/json' or request.path.startswith('/api/'):
        return jsonify(message=message, detail=detail), status
    # No template context or user queries here: the database itself may be unavailable.
    return (
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>GRPMS · Request interrupted</title>
    <body style="font:17px/1.6 system-ui;background:#f4f7fc;color:#142849">
    <main style="max-width:32rem;margin:10vh auto;padding:1.6rem;background:white;border-radius:18px;border-top:5px solid #be3939;overflow-wrap:anywhere">
    <b>GRPMS</b><h1>Request interrupted</h1><p>{escape(message)}</p>
    <p>{escape(detail)}</p><p>Include this reference when contacting support.</p>
    <a href="/">Return to portal</a></main></body></html>""",
        status,
    )
