import importlib.util
import multiprocessing
from pathlib import Path

import gspread
from flask import Flask, jsonify, render_template, request
from oauth2client.service_account import ServiceAccountCredentials


def load_local_secrets_module():
    secrets_path = Path(__file__).resolve().with_name("secrets.py")
    spec = importlib.util.spec_from_file_location("student_app_secrets", secrets_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load secrets module from {secrets_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


secrets = load_local_secrets_module()

app = Flask(
    __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
)


def resolve_secret_path():
    candidates = [
        Path(__file__).resolve().parent.parent / "timeclock24" / "2399_secret.json",
        Path(__file__).resolve().parent.parent / "2399_secret.json",
        Path("/app/timeclock24/2399_secret.json"),
        Path("/app/2399_secret.json"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


secretpath = resolve_secret_path()
if not secretpath.exists():
    raise FileNotFoundError(f"Google service account file not found at {secretpath}")

# Define the scope and credentials for Google Sheets API
scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]
credentials = ServiceAccountCredentials.from_json_keyfile_name(str(secretpath), scope)
client = gspread.authorize(credentials)


G_workbook = client.open("StudentAttendance2627")  # name of workbook
G_sheet_data = G_workbook.worksheet(
    "Cumulative"
)  # name of worksheet with cumulative data
G_sheet_checklist = G_workbook.worksheet(
    "Checklist"
)  # name of worksheet with checklist items
G_sheet_meetings = G_workbook.worksheet("TeamMeetings")

def refresh_sheet(sheet, _lock=multiprocessing.Lock()):
    with _lock:
        data = sheet.get_all_records()
        # fix up to string
        for member in data:
            if "HBID" in member:
                member["HBID"] = str(member["HBID"])
        return data

def refresh_meetings_sheet(sheet, _lock=multiprocessing.Lock()):
    with _lock:
        rows = sheet.get_all_values()
    if not rows:
        return [], {}

    headers = rows[0]
    dates_by_meeting = {}
    data_start = 1
    if len(rows) > 1:
        date_row = rows[1]
        if len(date_row) >= 2 and not date_row[0].strip() and not date_row[1].strip():
            dates_by_meeting = {
                meeting: date_row[index]
                for index, meeting in enumerate(headers)
                if index >= 2 and index < len(date_row) and date_row[index].strip()
            }
            data_start = 2

    records = []
    for row in rows[data_start:]:
        record = {
            header: row[index] if index < len(row) else ""
            for index, header in enumerate(headers)
        }
        if record.get("HBID"):
            record["HBID"] = str(record["HBID"])
            records.append(record)
    return records, dates_by_meeting

G_data = refresh_sheet(G_sheet_data)
G_checklist = refresh_sheet(G_sheet_checklist)
G_meetings, G_meeting_dates = refresh_meetings_sheet(G_sheet_meetings)


@app.route("/refresh", methods=["GET", "POST"])
def refresh():
    global G_data, G_checklist, G_meetings, G_meeting_dates
    G_data = refresh_sheet(G_sheet_data)
    G_checklist = refresh_sheet(G_sheet_checklist)
    G_meetings, G_meeting_dates = refresh_meetings_sheet(G_sheet_meetings)
    refresh = len(G_data)
    return jsonify({"refreshed": refresh})

@app.route("/")
def home():
    return render_template("homepage.html.jinja")


@app.route("/resources")
def resources():
    resource_links = [
        {
            "title": "Team Handbook",
            "description": "Read the team handbook and key policies.",
            "url": secrets.handbook_link,
        },
        {
            "title": "Student/Parent Contracts",
            "description": "Read the handbook and submit your student/parent contracts.",
            "url": secrets.contract_link,
            "badge": "Student Access Only",
        },
        {
            "title": "Robotics Information Night Slides",
            "description": "Slides from the 2026-2027 Robotics Information Night.",
            "url": secrets.parent_info_night_link,
        },
        {
            "title": "Meal Signup Form",
            "description": "Sign up for meals during the build season.",
            "url": secrets.meal_signup_link,
        },
        {
            "title": "Team Registration",
            "description": "Register for the team with FIRST.",
            "url": secrets.first_link,
        },
        {
            "title": "Discord",
            "description": "Join the team Discord.",
            "url": secrets.discord_link,
            "badge": "Student Access Only",
         },
         {
            "title": "JV/Varsity Intention Form",
            "description": "Indicate JV/Varsity intent for the 2026-2027 season.",
            "url": secrets.jv_var_link,
            "badge": "Student Access Only",
         },
    ]
    meetings_competitions_links = [
        {
            "title": "Team Calendar",
            "description": "View upcoming meetings, events, and team schedule updates.",
            "url": "/calendar",
        },
        {
            "title": "Pre-Season Attendance Sheet",
            "description": "Please fill out your weekly Pre-Season Attendance.",
            "url": secrets.preseason_attendance_link,
            "badge": "Student Access Only",
        },
        {
            "title": "V3 Off-Season Registration",
            "description": "Register for V3, held on October 18th.",
            "url": secrets.v3_registration_link,
        },
        {
            "title": "Outreach Event Sheet",
            "description": "Sign up for outreach events.",
            "url": secrets.outreach_signup_link,
            "badge": "Student Access Only",
        },
    ]
    documentation_links = [
        {
            "title": "Business Documentation",
            "description": "Document your business objectives.",
            "url": secrets.business_documentation_link,
            "badge": "Student Access Only",
        },
        {
            "title": "Tech Hours Documentation",
            "description": "Document your outside of shop tech hours.",
            "url": secrets.tech_hours_documentation,
            "badge": "Student Access Only",
        },
        {
            "title": "Outreach Documentation",
            "description": "Document your outreach involvement.",
            "url": secrets.outreach_documentation_link,
            "badge": "Student Access Only",
        },
    ]
    return render_template(
        "resources.html.jinja",
        resources=resource_links,
        meetings_competitions=meetings_competitions_links,
        documentation=documentation_links,
    )


@app.route("/calendar")
def calendar():
    return render_template("calendar.html.jinja")


@app.route("/get_data", methods=["GET"])
def get_data():
    try:
        id_number = request.args.get("id")

        if not id_number:
            error_msg = "No ID Provided"
            return render_template("error.html.jinja", error_msg=error_msg)
        elif len(id_number) != 7:
            error_msg = "Invalid ID"
            return render_template("error.html.jinja", error_msg=error_msg)

        user_found = False
        for member in G_data:
            if member["HBID"] == id_number:
                user_found = True
                break
        if user_found:
            data = student_data(member)
            for member in G_checklist:
                if member["HBID"] == id_number:
                    checklist = student_checklist(member)
                    break
            meetings = {}
            for member in G_meetings:
                if member["HBID"] == id_number:
                    meetings = student_meetings(member, G_meeting_dates)
                    break
            # TODO: dont show leadership JV
            return render_template(
                "display.html.jinja", data=data, checklist=checklist, meetings=meetings
            )
        else:
            error_msg = "HBID not found"
            return render_template("error.html.jinja", error_msg=error_msg)

    except Exception as e:
        error_msg = "Hanna is bad at writing code: " + e
        return render_template("error.html.jinja", error_msg=error_msg)

def student_data(member):
    # general requirements
    outreach_target = 20
    tech_target = 125
    pre_target = 30
    biz_target = 3

    # 8 week build season
    jv_build = 24  # 8x3
    v_build = 72  # 8x9

    # honors - blanket across the board, so could live somewhere else. or here
    biz_honors = 6
    outreach_honors = 35
    tech_honors = 250

    name = member["Name"]

    if member["Rookie"] == "TRUE":
        outreach_target = 10

    if member["Leadership"] == "TRUE":
        v_build = 96  # 8x12
        tech_target = 175

    pre_hrs = member["Pre-Season"]
    build_hrs = member["Build Season"]
    tech_hrs = member["Total Tech Hours"]
    outreach_hrs = member["Outreach"]
    business_obj = member["Business"]
    business_proof = member["Proofread"]
    business_fundraising = member["Value"]
    outreach_ec = False
    if member["Outreach EC"] == "TRUE":
        outreach_ec = True

    data = {
        "name": name,
        "outreach_target": outreach_target,
        "tech_target": tech_target,
        "biz_target": biz_target,
        "pre_target": pre_target,
        "jv_build": jv_build,
        "v_build": v_build,
        "pre_hrs": pre_hrs,
        "build_hrs": build_hrs,
        "tech_hrs": tech_hrs,
        "outreach_hrs": outreach_hrs,
        "biz_obj": business_obj,
        "biz_fund": business_fundraising,
        "biz_proof": business_proof,
        "outreach_ec": outreach_ec,
    }
    return data


def student_checklist(member):
    try:
        # Map of checklist items with their descriptions
        checklist_definitions = {
            "FIRST": {
                "name": "FIRST Online Registration",
                "description": "Register for the team with FIRST",
                "link": secrets.first_link
            },
            "SC": {
                "name": "2399 Student Contract",
                "description": "Submit your signed student contract",
                "link": secrets.contract_link
            },
            "PC": {
                "name": "2399 Parent Contract",
                "description": "Submit your signed parent contract",
                "link": secrets.contract_link
            },
            "Discord": {
                "name": "Discord",
                "description": "Join the team Discord",
                "link": secrets.discord_link
            },
            "Info Night": {
                "name": "Parent/Guardian Attendance at Info Night",
                "description": "Please email Hanna if your parent/guardian was unable to attend the team info night",
                "link": ""
            },
            "JV/Var Survey": {
                "name": "JV/Varsity Intention Form",
                "description": "Indicate JV/Varsity intent for the 2026-2027 season",
                "link": secrets.jv_var_link
            }
        }

        checklist = {}
        for key, item_def in checklist_definitions.items():
            if key in member:
                # Convert "TRUE"/"FALSE" strings to boolean
                checked = member[key].upper() == "TRUE"
                checklist[item_def["name"]] = [checked, item_def["description"]]

        return checklist
    except Exception as e:
        print("Error loading checklist: " + str(e))
        return {}
    
def student_meetings(member, dates_by_meeting):
    try:
        attendance_values = {"yes", "no", "no - makeup work"}
        return {
            meeting: {
                "date": dates_by_meeting.get(meeting, "—"),
                "status": status or "—",
            }
            for meeting, status in member.items()
            if meeting not in {"HBID", "Name", "StudentFirst"}
            and (not status or str(status).strip().lower() in attendance_values)
        }
    except Exception as e:
        print("Error loading meetings: " + str(e))
        return {}


if __name__ == "__main__":
    app.run(host="0.0.0.0")
