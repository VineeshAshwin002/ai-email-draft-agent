
import base64
from email.message import EmailMessage
from gmail_service import get_gmail_service


def create_gmail_draft(to, subject, body):

    service = get_gmail_service()

    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode()

    draft = service.users().drafts().create(
        userId="me",
        body={
            "message": {
                "raw": encoded_message
            }
        }
    ).execute()

    return {
        "success": True,
        "draft_id": draft["id"]
    }


def send_gmail_email(to, subject, body, cc=None, bcc=None):

    service = get_gmail_service()

    message = EmailMessage()
    message["To"] = to
    if cc:
        message["Cc"] = cc
    if bcc:
        message["Bcc"] = bcc
    message["Subject"] = subject
    message.set_content(body)

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode()

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message}
    ).execute()

    return {
        "success": True,
        "message_id": result["id"],
        "message": "Email sent successfully!"
    }

from googleapiclient.discovery import build
from gmail_service import get_credentials


def get_calendar_service():

    return build(
        "calendar",
        "v3",
        credentials=get_credentials()
    )


def check_calendar_availability(start_time, end_time, time_zone="Asia/Kolkata"):

    service = get_calendar_service()

    result = service.freebusy().query(
        body={
            "timeMin": start_time,
            "timeMax": end_time,
            "timeZone": time_zone,
            "items": [
                {"id": "primary"}
            ]
        }
    ).execute()

    calendar_data = result["calendars"]["primary"]

    if calendar_data.get("errors"):
        raise RuntimeError(calendar_data["errors"])

    busy_slots = calendar_data.get("busy", [])

    if busy_slots:
        return {
            "available": False,
            "message": "The requested slot is occupied",
            "busy_slots": busy_slots
        }

    return {
        "available": True,
        "message": "The requested slot is available"
    }


def create_calendar_event(summary, description, start_time, end_time, attendees, time_zone):

    service = get_calendar_service()

    event = service.events().insert(
        calendarId="primary",
        body={
            "summary": summary,
            "description": description,
            "start": {
                "dateTime": start_time,
                "timeZone": time_zone,
            },
            "end": {
                "dateTime": end_time,
                "timeZone": time_zone,
            },
            "attendees": [{"email": address} for address in attendees],
        },
        sendUpdates="all",
    ).execute()

    return event




if __name__ == "__main__":

    # result = create_gmail_draft(
    #     to="srikamali07@gmail.com",
    #     subject="Gmail API Integration Test",
    #     body="Hello! This is a test email created by my AI agent."
    # )

    # result = send_gmail_email(
    #     to="srikamali07@gmail.com",
    #     subject="Gmail From Vineesh Ashwin Mama...!!!",
    #     body="Hello! This is a test email created by my Vineesh Ashwin Mama...!!!."
    # )

    # from calendar_service import check_calendar_availability

    result = check_calendar_availability(
        start_time="2026-12-23T11:50:00+05:30",
        end_time="2026-12-24T00:30:00+05:30"
    )


    print(result)
