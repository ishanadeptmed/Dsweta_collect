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
CARE_PATH = os.path.join(DATA_DIR, "care_rates.json")
PAYER_PATH = os.path.join(DATA_DIR, "payer_rules.json")


@app.route("/", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        file = request.files["file"]

        if not file:
            return "No file uploaded", 400

        filename = secure_filename(file.filename)
        file.save(CSV_PATH)

        df = pd.read_csv(CSV_PATH)

        # Validation
        required_cols = ["careLevel", "Payer_Name", "Units", "Rate"]
        for col in required_cols:
            if col not in df.columns:
                return f"Missing column: {col}", 400

        # Initialize care rates
        care_levels = df["careLevel"].dropna().unique().tolist()
        care_data = [{"care_level": c, "rate": 1.0} for c in care_levels]

        with open(CARE_PATH, "w") as f:
            json.dump(care_data, f)

        # Initialize payer rules
        with open(PAYER_PATH, "w") as f:
            json.dump([], f)

        return redirect("/care-level")

    return render_template("upload.html")


@app.route("/care-level")
def care_level():
    with open(CARE_PATH) as f:
        data = json.load(f)

    return render_template("care_level.html", data=data)


@app.route("/save-care", methods=["POST"])
def save_care():
    data = request.json

    for row in data:
        try:
            float(row["rate"])
        except:
            return "Invalid rate", 400

    with open(CARE_PATH, "w") as f:
        json.dump(data, f)

    return jsonify({"status": "ok"})


@app.route("/payer-rule")
def payer_rule():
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
    df = process(CSV_PATH, CARE_PATH, PAYER_PATH)

    output_path = os.path.join(OUTPUT_DIR, "result.xlsx")
    df.to_excel(output_path, index=False)

    return send_file(output_path, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True)