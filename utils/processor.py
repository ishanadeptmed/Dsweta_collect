import pandas as pd
import json


def process(csv_path, care_path, payer_path):
    df = pd.read_csv(csv_path)

    with open(care_path) as f:
        care_data = json.load(f)

    with open(payer_path) as f:
        payer_rules = json.load(f)

    care_map = {x["care_level"]: float(x["rate"]) for x in care_data}

    # Feature Engineering
    df["BaseCost"] = df["Units"] * df["Rate"]

    # Apply care rates (vectorized)
    df["UpdatedCost"] = df["BaseCost"] * df["careLevel"].map(care_map).fillna(1)

    # Apply payer rules
    for rule in payer_rules:
        keyword = rule["keyword"]
        percent = float(rule["percent"])

        mask = df["Payer_Name"].str.contains(keyword, case=False, na=False)
        df.loc[mask, "UpdatedCost"] *= (1 + percent / 100)

    return df