from flask import Flask, render_template, request, redirect, jsonify, send_file, session
import pandas as pd
import json
import logging
import os
import io
import tempfile
from datetime import datetime, timezone
from werkzeug.utils import secure_filename
from utils.processor import process
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-me-in-production")

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY") or os.getenv("SUPABASE_KEY")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "cost-calculator-data")
# Postgres RPC name (create with scripts/supabase_resident_payer_totals.sql). Empty = skip.
SUPABASE_RESIDENT_TOTALS_RPC = os.getenv("SUPABASE_RESIDENT_TOTALS_RPC", "resident_payer_totals")

logger = logging.getLogger(__name__)
DEFAULT_ORGANIZATIONS = [org.strip() for org in os.getenv("ORGANIZATIONS", "Org A,Org B,Org C").split(",") if org.strip()]
ADMIN_EMAILS = {email.strip().lower() for email in os.getenv("ADMIN_EMAILS", "").split(",") if email.strip()}
ORGS_CONFIG_PATH = "system/organizations.json"
supabase_auth: Client | None = None
supabase_storage: Client | None = None

if SUPABASE_URL and SUPABASE_ANON_KEY:
    supabase_auth = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)

if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
    supabase_storage = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
elif SUPABASE_URL and SUPABASE_ANON_KEY:
    # Fallback for simpler setup; service role key is preferred for server operations.
    supabase_storage = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


def _upload_to_supabase(path: str, data: bytes, content_type: str) -> None:
    if not supabase_storage:
        return
    supabase_storage.storage.from_(SUPABASE_BUCKET).upload(
        path,
        data,
        {"content-type": content_type, "upsert": "true"},
    )


def _download_from_supabase(path: str) -> bytes | None:
    if not supabase_storage:
        return None
    try:
        return supabase_storage.storage.from_(SUPABASE_BUCKET).download(path)
    except Exception:
        return None


def _list_supabase_files(path: str) -> list[dict]:
    if not supabase_storage:
        return []
    try:
        return supabase_storage.storage.from_(SUPABASE_BUCKET).list(path)
    except Exception:
        return []


def _run_resident_payer_totals_rpc() -> None:
    """Runs the Supabase aggregation (same logic as your grouped SQL on test_supabase)."""
    if not supabase_storage or not SUPABASE_RESIDENT_TOTALS_RPC:
        return
    try:
        supabase_storage.rpc(SUPABASE_RESIDENT_TOTALS_RPC, {}).execute()
    except Exception as e:
        logger.warning("Supabase RPC %s failed (calculate still succeeded): %s", SUPABASE_RESIDENT_TOTALS_RPC, e)


def _current_org() -> str | None:
    return session.get("org")


def _org_prefix() -> str:
    org = _current_org()
    if not org:
        return ""
    return f"orgs/{secure_filename(org)}"


def _require_login():
    if not session.get("user_email"):
        return redirect("/auth")
    return None


def _is_admin() -> bool:
    email = (session.get("user_email") or "").lower()
    if not email:
        return False
    return email in ADMIN_EMAILS


def _require_org():
    login_redirect = _require_login()
    if login_redirect:
        return login_redirect
    if not _current_org():
        return redirect("/organizations")
    return None


def _load_organizations() -> list[str]:
    payload = _download_from_supabase(ORGS_CONFIG_PATH)
    if payload:
        try:
            data = json.loads(payload.decode("utf-8"))
            orgs = [str(org).strip() for org in data if str(org).strip()]
            if orgs:
                return orgs
        except Exception:
            pass
    return DEFAULT_ORGANIZATIONS


def _save_organizations(orgs: list[str]) -> None:
    clean_orgs = sorted({org.strip() for org in orgs if org.strip()})
    _upload_to_supabase(
        ORGS_CONFIG_PATH,
        json.dumps(clean_orgs).encode("utf-8"),
        "application/json",
    )


def _step_state() -> dict:
    prefix = _org_prefix()
    if not prefix:
        return {"care_uploaded": False, "payer_uploaded": False, "csv_uploaded": False}
    return {
        "care_uploaded": _download_from_supabase(f"{prefix}/latest/care_rates.xlsx") is not None,
        "payer_uploaded": _download_from_supabase(f"{prefix}/latest/payer_rules.json") is not None,
        "csv_uploaded": _download_from_supabase(f"{prefix}/latest/current.csv") is not None,
    }


@app.route("/")
def home():
    if not session.get("user_email"):
        return redirect("/auth")
    if not _current_org():
        return redirect("/organizations")
    step_state = _step_state()
    if not step_state["care_uploaded"]:
        return redirect("/current-rates")
    if not step_state["payer_uploaded"]:
        return redirect("/payer-rule")
    if not step_state["csv_uploaded"]:
        return redirect("/upload-csv")
    return redirect("/upload-csv")


@app.route("/auth", methods=["GET", "POST"])
def auth():
    if request.method == "GET":
        if session.get("user_email"):
            return redirect("/organizations")
        return render_template("auth.html")
    if not supabase_auth:
        return render_template("auth.html", error="Supabase Auth is not configured.")
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    action = request.form.get("action")
    if not email or not password:
        return render_template("auth.html", error="Email and password are required.")
    try:
        if action == "signup":
            supabase_auth.auth.sign_up({"email": email, "password": password})
            # Attempt sign-in immediately so flow stays smooth if email confirmation is disabled.
            try:
                supabase_auth.auth.sign_in_with_password({"email": email, "password": password})
            except Exception:
                pass
            session["user_email"] = email
            session.pop("org", None)
            return redirect("/organizations")
        if action == "login":
            supabase_auth.auth.sign_in_with_password({"email": email, "password": password})
            session["user_email"] = email
            return redirect("/organizations")
    except Exception as e:
        return render_template("auth.html", error=f"Auth failed: {str(e)}")
    return render_template("auth.html", error="Invalid action.")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/auth")


@app.route("/organizations", methods=["GET", "POST"])
def organizations():
    login_redirect = _require_login()
    if login_redirect:
        return login_redirect
    organizations_list = _load_organizations()
    if request.method == "POST":
        selected_org = request.form.get("organization")
        if selected_org not in organizations_list:
            return render_template(
                "organizations.html",
                organizations=organizations_list,
                selected_org=_current_org(),
                is_admin=_is_admin(),
                user_email=session.get("user_email"),
                error="Please select a valid organization.",
            )
        session["org"] = selected_org
        return redirect("/")
    return render_template(
        "organizations.html",
        organizations=organizations_list,
        selected_org=_current_org(),
        is_admin=_is_admin(),
        user_email=session.get("user_email"),
    )


@app.route("/organizations/add", methods=["POST"])
def add_organization():
    login_redirect = _require_login()
    if login_redirect:
        return login_redirect
    if not _is_admin():
        return "Only admin can add organizations", 403
    if not supabase_storage:
        return "Supabase storage is not configured", 500
    new_org = (request.form.get("new_org") or "").strip()
    if not new_org:
        return redirect("/organizations")
    organizations_list = _load_organizations()
    if new_org not in organizations_list:
        organizations_list.append(new_org)
        _save_organizations(organizations_list)
    return redirect("/organizations")


@app.route("/organizations/remove", methods=["POST"])
def remove_organization():
    login_redirect = _require_login()
    if login_redirect:
        return login_redirect
    if not _is_admin():
        return "Only admin can remove organizations", 403
    if not supabase_storage:
        return "Supabase storage is not configured", 500
    org_to_remove = (request.form.get("remove_org") or "").strip()
    organizations_list = _load_organizations()
    if org_to_remove in organizations_list:
        organizations_list = [org for org in organizations_list if org != org_to_remove]
        _save_organizations(organizations_list)
        if _current_org() == org_to_remove:
            session.pop("org", None)
    return redirect("/organizations")


@app.route("/current-rates", methods=["GET", "POST"])
def current_rates():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    prefix = _org_prefix()
    if request.method == "POST":
        care_file = request.files.get("care_file")
        if not care_file:
            return "No care_rates.xlsx uploaded", 400

        try:
            care_bytes = care_file.read()
            care_df = pd.read_excel(io.BytesIO(care_bytes))
        except Exception:
            return "Invalid Excel file", 400

        required_cols = {"care_level", "rate"}
        care_df.columns = care_df.columns.str.strip().str.lower()
        if not required_cols.issubset(set(care_df.columns)):
            return "care_rates.xlsx must have columns: care_level, rate", 400

        care_df["care_level"] = care_df["care_level"].astype(str)
        care_df["rate"] = pd.to_numeric(care_df["rate"], errors="coerce")
        if care_df["rate"].isnull().any():
            return "All rates must be numeric", 400

        care_df = care_df[["care_level", "rate"]]
        excel_buffer = io.BytesIO()
        care_df.to_excel(excel_buffer, index=False)
        _upload_to_supabase(
            f"{prefix}/latest/care_rates.xlsx",
            excel_buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        return redirect("/payer-rule")

    existing_care = _download_from_supabase(f"{prefix}/latest/care_rates.xlsx")
    if existing_care is None:
        return render_template("current_rates.html", data=[])
    care_df = pd.read_excel(io.BytesIO(existing_care))
    data = care_df.to_dict(orient="records")
    return render_template("current_rates.html", data=data)


@app.route("/care-level")
def care_level():
    return redirect("/current-rates")


@app.route("/save-care", methods=["POST"])
def save_care():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    data = request.json
    try:
        care_df = pd.DataFrame(data)
        care_df["rate"] = care_df["rate"].astype(float)
        care_df["care_level"] = care_df["care_level"].astype(str)
        excel_buffer = io.BytesIO()
        care_df.to_excel(excel_buffer, index=False)
        _upload_to_supabase(
            f"{_org_prefix()}/latest/care_rates.xlsx",
            excel_buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        return jsonify({"status": "ok", "next": "/payer-rule"})
    except Exception as e:
        return str(e), 400


@app.route("/payer-rule")
def payer_rule():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    prefix = _org_prefix()
    if _download_from_supabase(f"{prefix}/latest/care_rates.xlsx") is None:
        return redirect("/current-rates")
    payer_blob = _download_from_supabase(f"{prefix}/latest/payer_rules.json")
    if payer_blob is None:
        data = []
    else:
        data = json.loads(payer_blob.decode("utf-8"))
    return render_template("payer_rule.html", data=data)


@app.route("/save-payer", methods=["POST"])
def save_payer():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    data = request.json
    _upload_to_supabase(
        f"{_org_prefix()}/latest/payer_rules.json",
        json.dumps(data).encode("utf-8"),
        "application/json",
    )
    return jsonify({"status": "ok", "next": "/upload-csv"})


@app.route("/upload-csv", methods=["GET", "POST"])
def upload_csv():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    prefix = _org_prefix()
    if _download_from_supabase(f"{prefix}/latest/care_rates.xlsx") is None:
        return redirect("/current-rates")
    if _download_from_supabase(f"{prefix}/latest/payer_rules.json") is None:
        return redirect("/payer-rule")
    if request.method == "POST":
        file = request.files.get("file")
        if not file:
            return "No file uploaded", 400

        filename = secure_filename(file.filename)
        csv_bytes = file.read()

        df = pd.read_csv(io.BytesIO(csv_bytes), encoding="utf-8-sig")
        df.columns = df.columns.str.replace('"', "").str.strip()
        required_cols = [
            "Resident Name",
            "Resident Number",
            "Room",
            "Room Rate",
            "# of Days",
            "Action Code",
            "Payer Code",
            "Payer Name",
            "PDPM HIPPS",
            "Care Level",
            "Alt. Care Level",
        ]
        for col in required_cols:
            if col not in df.columns:
                return f"Missing column: {col}", 400

        if supabase_storage:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _upload_to_supabase(f"{prefix}/raw/{timestamp}_{filename}", csv_bytes, "text/csv")
            _upload_to_supabase(f"{prefix}/latest/current.csv", csv_bytes, "text/csv")
        return redirect("/calculate")
    csv_uploaded = _download_from_supabase(f"{prefix}/latest/current.csv") is not None
    return render_template("upload.html", csv_uploaded=csv_uploaded)


@app.route("/calculate")
def calculate():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    prefix = _org_prefix()
    care_blob = _download_from_supabase(f"{prefix}/latest/care_rates.xlsx")
    if care_blob is None:
        return redirect("/current-rates")
    payer_blob = _download_from_supabase(f"{prefix}/latest/payer_rules.json")
    if payer_blob is None:
        return redirect("/payer-rule")
    csv_blob = _download_from_supabase(f"{prefix}/latest/current.csv")
    if csv_blob is None:
        return redirect("/upload-csv")

    try:
        with tempfile.NamedTemporaryFile(suffix=".csv") as csv_temp, tempfile.NamedTemporaryFile(
            suffix=".xlsx"
        ) as care_temp, tempfile.NamedTemporaryFile(suffix=".json") as payer_temp:
            csv_temp.write(csv_blob)
            csv_temp.flush()
            care_temp.write(care_blob)
            care_temp.flush()
            payer_temp.write(payer_blob)
            payer_temp.flush()
            df = process(csv_temp.name, care_temp.name, payer_temp.name)
        output_buffer = io.BytesIO()
        df.to_excel(output_buffer, index=False)
        output_bytes = output_buffer.getvalue()
        _upload_to_supabase(
            f"{prefix}/processed/latest/result.xlsx",
            output_bytes,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        if supabase_storage:
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _upload_to_supabase(
                f"{prefix}/processed/history/{timestamp}_result.xlsx",
                output_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        _run_resident_payer_totals_rpc()
        output_buffer.seek(0)
        return send_file(
            output_buffer,
            as_attachment=True,
            download_name="result.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception as e:
        return f"Error during processing: {str(e)}", 500


@app.route("/api/processed/files")
def processed_files():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    files = _list_supabase_files(f"{_org_prefix()}/processed/history")
    latest_exists = _download_from_supabase(f"{_org_prefix()}/processed/latest/result.xlsx") is not None
    return jsonify({"latest_exists": latest_exists, "history": files})


@app.route("/download/latest-processed")
def download_latest_processed():
    org_redirect = _require_org()
    if org_redirect:
        return org_redirect
    blob = _download_from_supabase(f"{_org_prefix()}/processed/latest/result.xlsx")
    if blob is None:
        return "No processed file found for this organization", 404
    return send_file(
        io.BytesIO(blob),
        as_attachment=True,
        download_name="latest_result.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


if __name__ == "__main__":
    app.run(debug=True)