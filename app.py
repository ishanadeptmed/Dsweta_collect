from flask import Flask, render_template, request, redirect, jsonify, send_file
import pandas as pd
import json
import os
from werkzeug.utils import secure_filename
from utils.processor import process

app = Flask(__name__)

DATA_DIR = "data"
OUTPUT_DIR = "outputs"

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

CSV_PATH = os.path.join(DATA_DIR, "current.csv")
CARE_PATH = os.path.join(DATA_DIR, "care_rates.xlsx")
PAYER_PATH = os.path.join(DATA_DIR, "payer_rules.json")


@app.route("/", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        file = request.files.get("file")

        if not file:
            return "No file uploaded", 400

        filename = secure_filename(file.filename)
        file.save(CSV_PATH)

        # Use utf-8-sig to handle hidden characters (BOM) from Excel CSV exports
        df = pd.read_csv(CSV_PATH, encoding='utf-8-sig')
        
        # CLEANING: Remove quotes and whitespace from headers so validation works
        df.columns = df.columns.str.replace('"', '').str.strip()

        # Validation List
        required_cols = [
            "Resident Name", "Resident Number", "Room", "Room Rate", "# of Days",
            "Action Code", "Payer Code", "Payer Name", "PDPM HIPPS", "Care Level",
            "Alt. Care Level"
        ]
        
        for col in required_cols:
            if col not in df.columns:
                return f"Missing column: {col}", 400

        # Initialize payer rules if not exists
        if not os.path.exists(PAYER_PATH):
            with open(PAYER_PATH, "w") as f:
                json.dump([], f)

        # Check if care rates exist; if so, proceed to rules, otherwise stay on upload
        if os.path.exists(CARE_PATH):
            return redirect("/care-level")

        return redirect("/?csv_uploaded=1")

    csv_uploaded = os.path.exists(CSV_PATH)
    care_uploaded = os.path.exists(CARE_PATH)
    return render_template("upload.html", csv_uploaded=csv_uploaded, care_uploaded=care_uploaded)


@app.route("/upload-care", methods=["POST"])
def upload_care():
    care_file = request.files.get("care_file")
    if not care_file:
        return "No care_rates.xlsx uploaded", 400

    try:
        care_df = pd.read_excel(care_file)
    except Exception:
        return "Invalid Excel file", 400

    required_cols = {"care_level", "rate"}
    # Standardize column names for validation
    care_df.columns = care_df.columns.str.strip().str.lower()
    
    if not required_cols.issubset(set(care_df.columns)):
        return "care_rates.xlsx must have columns: care_level, rate", 400

    # Data Type Enforcement
    care_df["care_level"] = care_df["care_level"].astype(str)
    care_df["rate"] = pd.to_numeric(care_df["rate"], errors='coerce')
    
    if care_df["rate"].isnull().any():
        return "All rates must be numeric", 400

    care_df = care_df[["care_level", "rate"]]
    care_df.to_excel(CARE_PATH, index=False)

    return redirect("/care-level")


@app.route("/care-level")
def care_level():
    if not os.path.exists(CARE_PATH):
        return redirect("/")

    care_df = pd.read_excel(CARE_PATH)
    data = care_df.to_dict(orient="records")
    return render_template("care_level.html", data=data)


@app.route("/save-care", methods=["POST"])
def save_care():
    data = request.json
    try:
        care_df = pd.DataFrame(data)
        care_df["rate"] = care_df["rate"].astype(float)
        care_df["care_level"] = care_df["care_level"].astype(str)
        care_df.to_excel(CARE_PATH, index=False)
        return jsonify({"status": "ok"})
    except Exception as e:
        return str(e), 400


@app.route("/payer-rule")
def payer_rule():
    if not os.path.exists(PAYER_PATH):
        data = []
    else:
        with open(PAYER_PATH) as f:
            data = json.load(f)
    return render_template("payer_rule.html", data=data)


@app.route("/save-payer", methods=["POST"])
def save_payer():
    data = request.json
    with open(PAYER_PATH, "w") as f:
        json.dump(data, f)
    return jsonify({"status": "ok"})


@app.route("/calculate")
def calculate():
    if not all(os.path.exists(p) for p in [CSV_PATH, CARE_PATH, PAYER_PATH]):
        return "Missing required data files to process", 400
        
    try:
        df = process(CSV_PATH, CARE_PATH, PAYER_PATH)
        output_path = os.path.join(OUTPUT_DIR, "result.xlsx")
        df.to_excel(output_path, index=False)
        return send_file(output_path, as_attachment=True)
    except Exception as e:
        return f"Error during processing: {str(e)}", 500


if __name__ == "__main__":
    app.run(debug=True)