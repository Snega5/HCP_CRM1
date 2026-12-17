from datetime import datetime

from app.database import get_db
from app.main import app
from app.services import mail


def test_appointment_email(client, auth, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "now_ist", lambda: datetime(2030, 1, 1))
    monkeypatch.setattr(mail, "send_notice", lambda n: sent.append((n.kind, n.recipient)))
    email = "test@example.com"
    data = dict(full_name="Test", appointment_date="2030-01-04", reminder_email=email)
    response = client.post("/api/patients", headers=auth, json=data)
    assert response.status_code == 201
    path = "/api/patients/" + str(response.json()["id"])

    def run(day, hour=9):
        for db in app.dependency_overrides[get_db]():
            result = mail.process_one(db, datetime(2030, 1, day, hour))
        return result

    assert run(1)
    assert not run(1)
    assert client.put(path, headers=auth, json={"appointment_date": "2030-01-05"}).is_success
    assert run(2)
    assert not run(3)
    assert not run(4, 8)
    assert run(4)
    assert not run(4)
    assert sent == [("Confirmation", email), ("Confirmation", email), ("Reminder", email)]
    assert client.put(path, headers=auth, json={"appointment_date": "2030-01-07"}).is_success
    assert client.put(path, headers=auth, json={"appointment_date": None}).json()["reminder_email"] is None
    assert not run(5)
