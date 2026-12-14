from langgraph.graph import START , END , StateGraph , add_messages
from typing_extensions import TypedDict , Annotated , List
from langchain_openai import ChatOpenAI
from langchain_core.tools import InjectedToolCallId, tool
from dotenv import load_dotenv
import os
from langchain_core.messages import HumanMessage , SystemMessage , ToolMessage , BaseMessage
from langgraph.prebuilt import InjectedState, ToolNode , tools_condition
from langgraph.types import Command
from gmail_tools import (
    create_calendar_event,
    create_gmail_draft as create_gmail_draft_message,
    send_gmail_email,
    check_calendar_availability,
)
from datetime import datetime, timedelta
from email.utils import parseaddr
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator


class NoAvailableMeetingSlotError(RuntimeError):
    pass


_input_handler: ContextVar[Callable[..., str] | None] = ContextVar(
    "graph_input_handler", default=None
)
_output_handler: ContextVar[Callable[[str], None] | None] = ContextVar(
    "graph_output_handler", default=None
)


@contextmanager
def chat_io(
    input_handler: Callable[..., str],
    output_handler: Callable[[str], None],
) -> Iterator[None]:
    input_token = _input_handler.set(input_handler)
    output_token = _output_handler.set(output_handler)
    try:
        yield
    finally:
        _input_handler.reset(input_token)
        _output_handler.reset(output_token)


def _prompt_user(
    prompt: str,
    *,
    input_type: str = "text",
    options: list[str] | None = None,
    details: dict[str, str | None] | None = None,
) -> str:
    handler = _input_handler.get()
    if handler:
        if input_type == "text" and options is None and details is None:
            return handler(prompt)
        return handler(
            prompt,
            input_type=input_type,
            options=options,
            details=details,
        )
    if prompt:
        print(prompt)
    return input()


def _notify_user(message: str) -> None:
    handler = _output_handler.get()
    if handler:
        handler(message)
    else:
        print(message)



load_dotenv()


ai_model = os.getenv("AZURE_OPENAI_DEPLOYMENT" , "")
api_key = os.getenv("AZURE_OPENAI_API_KEY" , "")
api_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT" , "")


class AgentState(TypedDict):
    messages : Annotated[ List[ BaseMessage ] , add_messages ]
    user_request : str | None
    email_draft : str | None
    meeting_result : dict[str, str] | None


def call_llm():
    try:

        return ChatOpenAI(

            model=ai_model,
            api_key=api_key ,
            base_url=api_endpoint,
            temperature=0.7

        )


    except Exception as e:
        print(" Error ",e)


def get_confirmation( state : AgentState ) -> str:

    try:
            meeting_result = state.get("meeting_result")
            if meeting_result:
                if meeting_result["status"] == "needs_info":
                    _notify_user(meeting_result["message"])
                    return "email_agent"
                _notify_user(meeting_result["message"])
                return "end"

            last_message = state["messages"][-1] if state["messages"] else None
            if isinstance(last_message, ToolMessage) and last_message.status == "error":
                _notify_user(f"Tool execution failed: {last_message.content}")
                return "end"
            
        # while True:

        #     print( " Do you want to edit the email draft ?  [ YES OR NO ] " )

        #     user_confirmation = input()

        #     if user_confirmation.lower() not in [ 'yes' , 'no' ]:

        #         print( " Select the input correctly  [ YES OR NO ] "  )

        #         continues

            user_confirmation = get_next_action(" Do you want to edit the email ? [ YES OR NO ]  ")

            if user_confirmation.lower() in [ 'yes' ]:
                return "email_agent"


            save_email = get_next_action(" Do you want to save the email ? [ YES OR NO ]  ")

            if save_email.lower() in ['yes']:
                return "save_file"

            send_email = get_next_action(" Do you want to send the email ? [ YES OR NO ]  ")

            if send_email.lower() in ['yes']:
                return "send_email"

            draft_email = get_next_action(" Do you want to save the eamil as draft ? [ YES OR NO ] ")

            if draft_email.lower() in ['yes']:
                return "create_draft_email"

            stop_session = get_next_action( " Do you want to stop the session ? [ YES OR NO ] ")
            if stop_session.lower() in ['yes']:
                return "end"
            return "end"

    except Exception as e:
        print( " Error  " , e )




def email_agent( state : AgentState ) -> AgentState:
    try:

        """ The email agent is used to select the tools , depends upon the user request """

        user_request = _prompt_user("Enter your request: ")

        SYSTEM_PROMPT = """
You are an AI Email Assistant.

- Understand the user's request and create or update professional emails.
- Use create_email for new emails.
- Use update_email for modifying existing emails.
- For a request to arrange a meeting and email its attendees, use
  schedule_meeting_and_email. Do not separately send a meeting email.
- Extract the meeting title, attendees' email addresses, desired date/time,
  and duration from the request. If an essential value (especially the date or
  attendee email addresses) is missing, ask one direct clarification question
  ending in a question mark instead of inventing it.
- If the user gave a date but no allowed time range, use 09:00-17:00 in the
  configured timezone and prefer their requested time. If no duration was
  specified, use 30 minutes.
- Supply timezone-aware ISO 8601 timestamps for the availability window and
  preferred start. Include the whole allowed scheduling window so the tool can
  find an alternate slot if the preferred time is busy.
- Meeting workflow order is mandatory: check availability, select a free slot,
  create the calendar event, then send the email. The tool enforces this order.
- Keep emails concise, clear, professional, and well-structured.
- Correct grammar, improve tone, and preserve the original intent.
- Do not invent missing information.

If the user request is not related to email, meeting scheduling, or meeting
email, return exactly:
"it is not related to email generation"
"""
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        SYSTEM_PROMPT += (
            f"\nCurrent date and time: {now.isoformat()}."
            "\nDefault timezone: Asia/Kolkata."
        )


        new_messages = []
        if not state["messages"]:
            new_messages.append(SystemMessage(content=SYSTEM_PROMPT))

        llm = call_llm()
        llm_with_tools = llm.bind_tools(
            [update_email, create_email, schedule_meeting_and_email]
        )

        while True:
            new_messages.append(HumanMessage(content=user_request))
            result = llm_with_tools.invoke([*state["messages"], *new_messages])
            new_messages.append(result)

            if result.tool_calls:
                break

            response = str(result.content).strip()
            _notify_user(response)
            if response.lower() == "it is not related to email generation":
                break
            if not response.endswith("?"):
                break

            user_request = _prompt_user(
                "Please provide the requested information (or type 'cancel'): "
            ).strip()
            if user_request.lower() in {"cancel", "stop", "quit"}:
                _notify_user("Request cancelled.")
                break

        return {
            "user_request": user_request,
            "meeting_result": None,
            "messages": new_messages,
        }

    except Exception as e:
        print(" Error " , e)


@tool
def create_email(
    state: Annotated[AgentState, InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:

    """Create a new email draft from the current user request."""

    result = generate_email(state["user_request"])
    _notify_user(f"Email draft:\n\n{result}")
    return Command(
        update={
            "email_draft": result,
            "messages": [
                ToolMessage(content=" Email draft created " , tool_call_id=tool_call_id)
            ]
        }
    )
    # return Command(
    #     update={
    #         "email_draft": result,
    #         "messages": [
    #             ToolMessage(content="Email draft created.", tool_call_id=tool_call_id)
    #         ],
    #     }
    # )

@tool
def update_email(
    state: Annotated[AgentState, InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:

    """Update the current email draft according to the current user request."""

    result = update_generated_email(state["user_request"], state["email_draft"])
    _notify_user(f"Updated email draft:\n\n{result}")
    return Command(
        update={
            "email_draft": result,
            "messages": [
                ToolMessage(content="Email draft updated.", tool_call_id=tool_call_id)
            ],
        }
    )


@tool
def schedule_meeting_and_email(
    meeting_title: str,
    window_start: str,
    window_end: str,
    attendees: list[str],
    tool_call_id: Annotated[str, InjectedToolCallId],
    preferred_start: str | None = None,
    duration_minutes: int = 30,
    time_zone: str = "Asia/Kolkata",
) -> Command:
    """Find a free slot, schedule a calendar meeting, and email its attendees."""
    try:
        timezone = ZoneInfo(time_zone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown timezone: {time_zone}") from exc
    window_start_dt = _parse_meeting_datetime(window_start, "window_start").astimezone(timezone)
    window_end_dt = _parse_meeting_datetime(window_end, "window_end").astimezone(timezone)
    preferred_dt = (
        _parse_meeting_datetime(preferred_start, "preferred_start").astimezone(timezone)
        if preferred_start
        else None
    )
    if window_end_dt <= window_start_dt:
        raise ValueError("The availability window must end after it starts.")
    if duration_minutes <= 0:
        raise ValueError("Meeting duration must be a positive number of minutes.")
    if not meeting_title.strip():
        raise ValueError("A meeting title is required.")
    normalized_attendees = _normalize_attendees(attendees)
    if not normalized_attendees:
        result = {
            "status": "needs_info",
            "message": (
                "I need a valid attendee email address before I can schedule "
                "the meeting. Please provide the full email address."
            ),
        }
        return _meeting_result_command(result, tool_call_id)
    if preferred_dt and not window_start_dt <= preferred_dt < window_end_dt:
        raise ValueError("The preferred start must fall inside the availability window.")

    while True:
        try:
            selected_start, selected_end = _find_available_meeting_slot(
                window_start_dt,
                window_end_dt,
                preferred_dt,
                duration_minutes,
                timezone,
            )
        except NoAvailableMeetingSlotError as exc:
            result = {
                "status": "no_available_slot",
                "message": f"{exc} Nothing was scheduled or emailed.",
            }
            return _meeting_result_command(result, tool_call_id)
        except Exception as exc:
            result = {
                "status": "failed",
                "message": f"Could not check calendar availability: {exc}",
            }
            return _meeting_result_command(result, tool_call_id)

        start_text = selected_start.strftime("%A, %B %d, %Y at %I:%M %p %Z")
        end_text = selected_end.strftime("%I:%M %p %Z")
        _notify_user(
            f"\nMeeting: {meeting_title}\n"
            f"Attendees: {', '.join(normalized_attendees)}\n"
            f"Time: {start_text} to {end_text}"
        )
        meeting_choice = _get_approval(
            "Create this calendar meeting? [yes/change/no]: "
        )
        if meeting_choice == "yes":
            break
        if meeting_choice == "no":
            return _meeting_result_command(
                {
                    "status": "cancelled",
                    "message": "Meeting creation was declined. No meeting or email was created.",
                },
                tool_call_id,
            )

        change_request = _prompt_user(
            "What would you like to change about the meeting? "
            "(include any new date/time, duration, title, or attendees): "
        ).strip()
        if not change_request:
            _notify_user("No changes entered; please choose again.")
            continue
        if change_request.lower() in {"cancel", "stop", "quit"}:
            return _meeting_result_command(
                {
                    "status": "cancelled",
                    "message": "Meeting creation was cancelled. No meeting or email was created.",
                },
                tool_call_id,
            )
        try:
            revision = _revise_meeting_details(
                change_request,
                meeting_title,
                window_start_dt,
                window_end_dt,
                preferred_dt,
                duration_minutes,
                normalized_attendees,
                time_zone,
            )
            revised_timezone = ZoneInfo(revision["time_zone"])
            revised_title = revision["meeting_title"]
            revised_window_start = _parse_meeting_datetime(
                revision["window_start"], "window_start"
            ).astimezone(revised_timezone)
            revised_window_end = _parse_meeting_datetime(
                revision["window_end"], "window_end"
            ).astimezone(revised_timezone)
            revised_preferred = (
                _parse_meeting_datetime(
                    revision["preferred_start"], "preferred_start"
                ).astimezone(revised_timezone)
                if revision.get("preferred_start")
                else None
            )
            revised_duration = int(revision["duration_minutes"])
            revised_attendees = _normalize_attendees(revision["attendees"])
            if not revised_title.strip() or not revised_attendees:
                _notify_user("The revised attendee list has an invalid email address.")
                continue
            if (
                revised_window_end <= revised_window_start
                or revised_duration <= 0
            ):
                _notify_user("The revised meeting window or duration is invalid.")
                continue
            if revised_preferred and not (
                revised_window_start <= revised_preferred < revised_window_end
            ):
                _notify_user("The revised preferred start must be inside the availability window.")
                continue
            meeting_title = revised_title
            window_start_dt = revised_window_start
            window_end_dt = revised_window_end
            preferred_dt = revised_preferred
            duration_minutes = revised_duration
            normalized_attendees = revised_attendees
            timezone = revised_timezone
            time_zone = revision["time_zone"]
        except Exception as exc:
            _notify_user(f"Could not apply meeting changes: {exc}")

    description = (
        f"Meeting with {', '.join(normalized_attendees)}.\n"
        f"Scheduled for {start_text} to {end_text}."
    )
    try:
        event = create_calendar_event(
            meeting_title,
            description,
            selected_start.isoformat(),
            selected_end.isoformat(),
            normalized_attendees,
            time_zone,
        )
    except Exception as exc:
        result = {
            "status": "failed",
            "message": (
                f"Could not confirm calendar event creation: {exc}. "
                "The email was not sent."
            ),
        }
        return _meeting_result_command(result, tool_call_id)
    if not event.get("id"):
        result = {
            "status": "failed",
            "message": "Calendar did not confirm the event ID; the email was not sent.",
        }
        return _meeting_result_command(result, tool_call_id)

    email_body = (
        f"Hello,\n\n"
        f'The meeting "{meeting_title}" has been scheduled for {start_text} '
        f"to {end_text}.\n"
    )
    if event.get("htmlLink"):
        email_body += f"\nCalendar event: {event['htmlLink']}\n"
    email_body += "\nRegards"

    email_choice, email_body = _confirm_email_before_send(
        to=", ".join(normalized_attendees),
        cc=None,
        bcc=None,
        subject=f"Meeting scheduled: {meeting_title}",
        body=email_body,
    )
    if email_choice == "cancel":
        return _meeting_result_command(
            {
                "status": "partial_success",
                "message": (
                    f"The meeting was scheduled for {start_text} to {end_text}, "
                    "but you declined to send the email."
                ),
                "event_id": event["id"],
            },
            tool_call_id,
        )

    try:
        email_result = send_gmail_email(
            to=", ".join(normalized_attendees),
            subject=f"Meeting scheduled: {meeting_title}",
            body=email_body,
        )
        if not email_result.get("success"):
            raise RuntimeError(f"Email service returned an unsuccessful result: {email_result}")
    except Exception as exc:
        result = {
            "status": "partial_success",
            "message": (
                f"The meeting was scheduled for {start_text} to {end_text}, "
                f"but the email could not be sent: {exc}"
            ),
            "event_id": event["id"],
        }
    else:
        result = {
            "status": "success",
            "message": f"The meeting was scheduled for {start_text} to {end_text}, and the email was sent.",
            "event_id": event["id"],
        }
    return _meeting_result_command(result, tool_call_id)


def _get_approval(prompt: str) -> str:
    while True:
        answer = _prompt_user(prompt).strip().lower()
        if answer in {"yes", "y"}:
            return "yes"
        if answer in {"change", "edit", "modify"}:
            return "change"
        if answer in {"no", "n", "cancel", "stop", "quit"}:
            return "no"
        _notify_user("Please answer yes, change, or no.")


def _find_available_meeting_slot(
    window_start: datetime,
    window_end: datetime,
    preferred_start: datetime | None,
    duration_minutes: int,
    timezone: ZoneInfo,
) -> tuple[datetime, datetime]:
    availability = check_calendar_availability(
        window_start.isoformat(),
        window_end.isoformat(),
        str(timezone),
    )
    busy_slots = availability.get("busy_slots", [])
    meeting_duration = timedelta(minutes=duration_minutes)
    current_time = datetime.now(timezone)
    candidates = []
    candidate_start = window_start
    while candidate_start + meeting_duration <= window_end:
        candidate_end = candidate_start + meeting_duration
        if candidate_start >= current_time and not any(
            candidate_start < _parse_meeting_datetime(slot["end"], "busy end")
            and candidate_end > _parse_meeting_datetime(slot["start"], "busy start")
            for slot in busy_slots
        ):
            preference_distance = (
                abs((candidate_start - preferred_start).total_seconds())
                if preferred_start
                else (candidate_start - window_start).total_seconds()
            )
            candidates.append((preference_distance, candidate_start, candidate_end))
        candidate_start += timedelta(minutes=30)
    if not candidates:
        raise NoAvailableMeetingSlotError(
            "No available meeting slot was found in the requested window."
        )
    _, selected_start, selected_end = min(candidates, key=lambda candidate: candidate[0])
    return selected_start, selected_end


def _revise_meeting_details(
    change_request: str,
    meeting_title: str,
    window_start: datetime,
    window_end: datetime,
    preferred_start: datetime | None,
    duration_minutes: int,
    attendees: list[str],
    time_zone: str,
) -> dict:
    prompt = SystemMessage(
        content=(
            "Apply only the user's requested changes to this meeting plan. "
            "Preserve every unspecified value. Return all fields in the exact "
            "JSON structure requested. All datetime values must be ISO 8601 "
            "timestamps with timezone offsets; preferred_start may be null. "
            "attendees must be an array of email address strings."
        )
    )
    current = {
        "meeting_title": meeting_title,
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "preferred_start": preferred_start.isoformat() if preferred_start else None,
        "duration_minutes": duration_minutes,
        "attendees": attendees,
        "time_zone": time_zone,
    }
    response = call_llm().invoke(
        [
            prompt,
            HumanMessage(
                content=(
                    f"Current meeting details: {current}\n"
                    f"Requested changes: {change_request}\n"
                    "Return only a JSON object with meeting_title, window_start, "
                    "window_end, preferred_start, duration_minutes, attendees, "
                    "and time_zone."
                )
            ),
        ]
    )
    try:
        revision = json.loads(str(response.content))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("The revised meeting details were not valid JSON.") from exc
    required_fields = {
        "meeting_title",
        "window_start",
        "window_end",
        "preferred_start",
        "duration_minutes",
        "attendees",
        "time_zone",
    }
    if not isinstance(revision, dict) or not required_fields.issubset(revision):
        raise ValueError("The revised meeting details are incomplete.")
    return revision


def _meeting_result_command(result: dict[str, str], tool_call_id: str) -> Command:
    return Command(
        update={
            "meeting_result": result,
            "messages": [
                ToolMessage(content=result["message"], tool_call_id=tool_call_id)
            ],
        }
    )


def _normalize_attendees(attendees: list[str]) -> list[str]:
    email_pattern = re.compile(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
        r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
    )
    normalized = []
    for attendee in attendees:
        _, address = parseaddr(attendee.strip().rstrip(";,").strip())
        if not email_pattern.fullmatch(address):
            return []
        normalized.append(address)
    return normalized


def _parse_meeting_datetime(value: str, field_name: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO 8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone offset.")
    return parsed


def generate_email(user_request : None) -> str:
    try:

        PROMPT = SystemMessage(content=f""" 
        
        Analyze the request and create a professional, visually appealing email with a clear flow, clean layout, and concise content. Improve the structure, formatting, readability, and overall design while preserving the original intent.

        USER REQUEST : {user_request}

           """)


        llm = call_llm()

        result = llm.invoke([PROMPT])



        print("\n")
        print("\n")
        print(" Generated Email : ", result.content)

        return result.content


    except Exception as e:
        print( " Error " , e )




def get_heading( draft_email : None ) -> str:

    try :

        llm = call_llm()

        PROMPT = SystemMessage(content=f""" 
        
        Analyse the email and give the proper heading with , dont provide any extensions simply provide the email name

        EMAIL : { draft_email }


           """)

        result = llm.invoke([PROMPT])

        print("\n")
        print("\n")
        print(" Generated Email : ", result.content)
        

        return result.content


    except Exception as e:
        print(" Error ", e)



def update_generated_email( user_request : None , draft_email : None ) -> str:

    try :

        llm = call_llm()

        PROMPT = SystemMessage(content=f""" 
        
        Analyze the request and update an email as per the user request a professional, visually appealing email with a clear flow, clean layout, and concise content. Improve the structure, formatting, readability, and overall design while preserving the original intent.

        DRAFT EMAIL : { draft_email }

        USER REQUEST : {user_request}

           """)

        result = llm.invoke([PROMPT])

        print("\n")
        print("\n")
        print(" Generated Email : ", result.content)
        

        return result.content


    except Exception as e:
        print(" Error ", e)


def start_message(state : AgentState) :
    try:
        print(" Hello , welcome to Email - Drafter ")

    except Exception as e:
        print( " Error ", e )


def email_essentials() -> dict:
    to_email = _collect_email_addresses(
        "Please enter the recipient email address(es), separated by commas:"
    )
    cc_email = _collect_optional_email_addresses("CC")
    bcc_email = _collect_optional_email_addresses("BCC")
    return {
        "to": to_email,
        "cc": cc_email,
        "bcc": bcc_email,
    }


def get_next_action(label : None) -> str:
    try:


        while True:
        
            _notify_user(label)
        
            user_confirmation = _prompt_user("")

            if user_confirmation.lower() in [ 'yes' , 'no' ]:
                return user_confirmation
            continue
            
            # if user_confirmation.lower() not in [ 'yes' , 'no' ]:
        
            #     print( " Select the input correctly  [ YES OR NO ] "  )
        
                # continue


        


    except Exception as e:
        print( " Error " , e)



def _collect_email_addresses(prompt: str) -> str:
    while True:
        answer = _prompt_user(prompt)
        addresses = _normalize_attendees(
            [part.strip() for part in re.split(r"[,;]", answer) if part.strip()]
        )
        if addresses:
            return ", ".join(addresses)
        _notify_user("Please enter at least one valid email address.")


def _collect_optional_email_addresses(label: str) -> str | None:
    if get_next_action(f"Do you want to add a {label} email address?") == "no":
        return None
    return _collect_email_addresses(f"Please enter the {label} email address:")


def _confirm_email_before_send(
    *,
    to: str,
    cc: str | None,
    bcc: str | None,
    subject: str,
    body: str,
) -> tuple[str, str]:
    while True:
        choice = _prompt_user(
            "Review the email before sending.",
            input_type="email_confirmation",
            options=["Send", "Update", "Cancel"],
            details={
                "to": to,
                "cc": cc,
                "bcc": bcc,
                "subject": subject,
                "body": body,
            },
        ).strip().lower()
        if choice == "send":
            return "send", body
        if choice == "cancel":
            return "cancel", body
        if choice == "update":
            change_request = _prompt_user(
                "What would you like to update in the email?"
            ).strip()
            if not change_request:
                _notify_user("No changes were entered. Please review the email again.")
                continue
            revised_body = update_generated_email(change_request, body)
            if not revised_body:
                _notify_user("The email could not be updated. Please try again.")
                continue
            body = revised_body
            continue
        _notify_user("Choose Send, Update, or Cancel.")


def send_email(state: AgentState) -> dict[str, str | bool]:
    attempt_time: datetime | None = None
    email_draft = state.get("email_draft")
    email_details: dict[str, str | None] = {
        "to": "Not provided",
        "cc": None,
        "bcc": None,
    }
    try:
        email_details = email_essentials()
        if not email_draft:
            raise ValueError("There is no email content to send.")

        email_choice, email_draft = _confirm_email_before_send(
            to=email_details["to"],
            cc=email_details["cc"],
            bcc=email_details["bcc"],
            subject="Email Agent",
            body=email_draft,
        )
        if email_choice == "cancel":
            _notify_user("Email sending cancelled. No email was sent.")
            return {"email_draft": email_draft}

        recipient = email_details["to"]
        attempt_time = datetime.now(ZoneInfo("Asia/Kolkata"))
        result = send_gmail_email(
            to=recipient,
            cc=email_details["cc"],
            bcc=email_details["bcc"],
            subject="Email Agent",
            body=email_draft,
        )
        if not result.get("success"):
            raise RuntimeError(
                f"Email service returned an unsuccessful result: {result}"
            )
    except Exception as exc:
        timestamp = (attempt_time or datetime.now(ZoneInfo("Asia/Kolkata"))).strftime(
            "%d-%b-%Y, %I:%M %p"
        )
        recipient = email_details["to"]
        recipient_link = (
            f"[{recipient}](mailto:{recipient.replace(', ', ',')})"
            if recipient != "Not provided"
            else recipient
        )
        message = (
            "**Email Sending Failed**\n\n"
            f"- **Sent To:** {recipient_link}\n"
            f"- **Time:** {timestamp}\n"
            "- **Status:** Failed\n"
            f"- **Error:** {exc}"
        )
        _notify_user(message)
        return {"email_draft": email_draft}

    sent_at = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d-%b-%Y, %I:%M %p")
    recipient_link = f"[{recipient}](mailto:{recipient.replace(', ', ',')})"
    confirmation = [
        "**Email Sent Successfully!**",
        "",
        f"- **Sent To:** {recipient_link}",
    ]
    if email_details["cc"]:
        confirmation.append(
            f"- **CC:** [{email_details['cc']}](mailto:{email_details['cc']})"
        )
    if email_details["bcc"]:
        confirmation.append(
            f"- **BCC:** [{email_details['bcc']}](mailto:{email_details['bcc']})"
        )
    confirmation.extend(
        [
            f"- **Sent At:** {sent_at}",
            "- **Status:** Success",
        ]
    )
    message = "\n".join(confirmation)
    _notify_user(message)
    return {"email_draft": email_draft}


def create_draft_email( state : AgentState ):
    try:

        email_details = email_essentials()

        result = create_gmail_draft_message(
                  to=email_details['to'],
                  subject="Email Agent",
                  body=state['email_draft']
        )

    except Exception as e:
        print( " Error " , e )


def save_file( state : AgentState ):
    try:

        heading = get_heading(state["email_draft"])

        if heading in ['.']:
            heading = heading.split()[0]
            heading = heading+".txt"

        else:
            heading = heading+".txt"
        

        with open( heading , 'w+') as f:
            f.write( state['email_draft'] )

    except Exception as e:
        print( " Error " , e)


app = StateGraph(AgentState)



# Add Nodes
app.add_node("start_message",start_message)
app.add_node("email_agent" , email_agent)
app.add_node(
    "tools",
    ToolNode([update_email, create_email, schedule_meeting_and_email]),
)
app.add_node("save_file" , save_file)
app.add_node("send_email" , send_email)
app.add_node("create_draft_email" , create_draft_email)
# app.add_node("get_confirmation" , get_confirmation)
# app.add_node("email_agent" , email_agent)


# Add Edges
app.add_edge(START , "start_message")
app.add_edge("start_message" , "email_agent")
app.add_conditional_edges(
    "email_agent",
    tools_condition,
    {
        "tools":"tools",
        "__end__": END
    }
)


app.add_conditional_edges(

    "tools",
    get_confirmation ,
    {
        "email_agent":"email_agent",
        "create_draft_email":"create_draft_email",
        "send_email":"send_email",
        "save_file":"save_file",
        "end": END
        # "end": END
    }
)

app.add_edge("create_draft_email" , END)
app.add_edge("send_email" , END)
app.add_edge("save_file" , END)

# app.add_edge("email_agent" , "tools")
# app.add_edge("tools" , "email_agent")


graph = app.compile()


if __name__ == "__main__":
    image = graph.get_graph().draw_mermaid_png()
    with open("image_3.png", "wb") as f:
        f.write(image)

    graph.invoke({
        'email_draft': None,
        'messages': [],
        'user_request': None
    })