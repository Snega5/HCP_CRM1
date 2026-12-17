import logging
import smtplib
import ssl
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from email.message import EmailMessage
from threading import Event, Thread

from fastapi import HTTPException

from app.config import settings
from app.database import SessionLocal
from app.models.patient import AppointmentNotice

log = logging.getLogger("uvicorn.error")


def now_ist():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)


def configured():
    return bool(settings.SMTP_HOST and settings.SMTP_FROM and
                bool(settings.SMTP_USER) == bool(settings.SMTP_PASSWORD))


def configure_notice(patient, recipient):
    day = patient.appointment_date
    if not recipient or not day:
        patient.notice = None
        return
    notice = patient.notice
    if notice and notice.appointment == day and notice.recipient == recipient:
        return
    if not configured():
        raise HTTPException(422, "Configure SMTP or turn off appointment emails to save.")
    now = now_ist()
    if day < now.date():
        raise HTTPException(422, "Choose today or a future date for appointment emails.")
    if not notice:
        patient.notice = notice = AppointmentNotice()
    notice.recipient = recipient
    notice.appointment = day
    notice.kind = "Confirmation"
    notice.next_send = now


def send_notice(notice):
    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = notice.recipient
    message["Subject"] = f"Appointment {notice.kind.lower()}"
    message.set_content(f"Your appointment date is {notice.appointment:%d %B %Y}. "
                        "Please contact the clinic for details or changes.")
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(message)


def process_one(db, now):
    notice = (db.query(AppointmentNotice)
              .filter(AppointmentNotice.next_send <= now)
              .order_by(AppointmentNotice.next_send)
              .with_for_update(skip_locked=True).first())
    if not notice:
        return False
    reminder = datetime.combine(notice.appointment - timedelta(days=1), time(9))
    expired = (notice.appointment < now.date() or
               (notice.kind == "Reminder" and notice.appointment == now.date()))
    notice.next_send = None
    if not expired:
        try:
            send_notice(notice)
        except (OSError, ValueError):
            log.warning("Appointment mail failed. Retrying in five minutes.")
            notice.next_send = now + timedelta(minutes=5)
        else:
            if notice.kind == "Confirmation" and reminder > now:
                notice.kind = "Reminder"
                notice.next_send = reminder
    db.commit()
    return True


def poll(stop):
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                if process_one(db, now_ist()):
                    continue
        except Exception:
            log.error("Appointment mail queue unavailable. Retrying in 30 seconds.")
        stop.wait(30)


@contextmanager
def mail_worker():
    if not configured():
        yield
        return
    stop = Event()
    worker = Thread(target=poll, args=(stop,), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=15)
