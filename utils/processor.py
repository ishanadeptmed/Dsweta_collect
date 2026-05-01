import pandas as pd
import json
import io

def process(csv_path, care_path, payer_path):
    # Use utf-8-sig to handle potential BOM from Excel-exported CSVs
    df = pd.read_csv(csv_path, encoding='utf-8-sig')

    # Clean headers to remove quotes and extra spaces
    df.columns = df.columns.str.replace('"', '').str.strip()

    # --- FIXED LOGIC: Calculating only 'A' days safely ---
    # We look at columns from index 10 onwards. 
    # (cols_to_sum == 'A') creates a True/False table, and .sum(axis=1) counts the Trues.
    cols_to_sum = df.iloc[:, 10:]
    df['Num_of_Days'] = (cols_to_sum == 'A').sum(axis=1).astype(int)

    # Filter columns and keep what is required
    df = df.filter(items=['Resident Name', 'Resident Number', 'Payer Name', 'PDPM HIPPS', 'Num_of_Days'])

    # Rename all columns to snake_case
    df = df.rename(columns={
        'Resident Name': 'resident_name',
        'Resident Number': 'resident_number',
        'Payer Name': 'payer_name',
        'PDPM HIPPS': 'care_level',
        'Num_of_Days': 'num_of_days'
    })

    # Excluding payers other than medicaid or hospice
    payer_to_have = 'medicaid|hospice'
    # Fixed syntax: added missing brackets and used correct variable name
    df = df[df['payer_name'].str.contains(payer_to_have, case=False, na=False)].copy()

    #Feature Engineering PDPM HIPPS:
    df['care_level'] = df['care_level'].str[2]

    # loading peripheral data
    care_df = pd.read_excel(care_path)
    care_df.columns = care_df.columns.str.strip().str.lower()
    
    # Create the mapping: { 'Level 1': 150.0, ... }
    rate_map = dict(zip(care_df['care_level'].astype(str), care_df['rate']))

    with open(payer_path) as f:
        payer_rules = json.load(f)

    # Map the rate from the Excel data onto the CSV dataframe 
    df["rate"] = df["care_level"].astype(str).map(rate_map)
    df["rate"] = df["rate"].fillna(0)

    # Calculate costs
    df["base_cost"] = df["num_of_days"] * df["rate"]
    df["updated_cost"] = df["base_cost"]

    # Apply payer rules
    for rule in payer_rules:
        keyword = rule["keyword"]
        percent = float(rule["percent"]) 
        
        # Fixed typo: changed 'cse' to 'case'
        mask = df["payer_name"].str.contains(keyword, case=False, na=False)
        df.loc[mask, "updated_cost"] *= (percent / 100)

    return df


def process_from_bytes(csv_bytes, care_bytes, payer_bytes):
    df = pd.read_csv(io.BytesIO(csv_bytes), encoding="utf-8-sig")
    df.columns = df.columns.str.replace('"', "").str.strip()

    # Apply same logic as above for bytes processing
    cols_to_sum = df.iloc[:, 10:]
    df['num_of_days'] = (cols_to_sum == 'A').sum(axis=1).astype(int)

    # Keep and Rename
    df = df.filter(items=['Resident Name', 'Resident Number', 'Payer Name', 'Care Level', 'num_of_days'])
    df = df.rename(columns={
        'Resident Name': 'resident_name',
        'Resident Number': 'resident_number',
        'Payer Name': 'payer_name',
        'Care Level': 'care_level'
    })

    # Filter Payers
    payer_to_have = 'medicaid|hospice'
    df = df[df['payer_name'].str.contains(payer_to_have, case=False, na=False)].copy()

    df['care_level'] = df['care_level'].str[2]

    # loading peripheral data
    care_df = pd.read_excel(io.BytesIO(care_bytes))
    care_df.columns = care_df.columns.str.strip().str.lower()

    rate_map = dict(zip(care_df["care_level"].astype(str), care_df["rate"]))
    payer_rules = json.loads(payer_bytes.decode("utf-8"))

    df["rate"] = df["care_level"].astype(str).map(rate_map)
    df["rate"] = df["rate"].fillna(0)

    df["base_cost"] = df["num_of_days"] * df["rate"]
    df["updated_cost"] = df["base_cost"]

    for rule in payer_rules:
        keyword = rule["keyword"]
        percent = float(rule["percent"])
        mask = df["payer_name"].str.contains(keyword, case=False, na=False)
        df.loc[mask, "updated_cost"] *= (percent / 100)

    #Feature Engineering Sum of Updated Cost for unique resident_name AND payer_name:
    df = df.groupby(['resident_name', 'payer_name', 'resident_number', 'care_level'], as_index=False).agg({
    'num_of_days': 'sum',
    'base_cost': 'sum',
    'updated_cost': 'sum'
    })
    return df
