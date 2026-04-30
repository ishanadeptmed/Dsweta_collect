import pandas as pd
import json
import io

def process(csv_path, care_path, payer_path):
    # Use utf-8-sig to handle potential BOM from Excel-exported CSVs
    df = pd.read_csv(csv_path, encoding='utf-8-sig')

    # # Clean headers to remove quotes and extra spaces
    # df.columns = df.columns.str.replace('"', '').str.strip()

    # Calculating only 'A' days
    cols_to_sum = df.iloc[:, 10:]
    df['Num_of_Days'] = (cols_to_sum == 'A').sum(axis=1)

    # Filter all columns and keeping what is required
    df = df.filter(items=['Resident Name', 'Resident Number', 'Payer Name', 'Care Level', 'Num_of_Days'])

    #Now rename all columns
    df = df.rename(columns={'Resident Name': 'resident_name',
    'Resident Number': 'resident_number',
    'Payer Name': 'payer_name',
    'Care Level': 'care_level',
    'Num_of_Days': 'num_of_days'})

    # Excluding payers other than payer_to_have
    payer_to_have = 'medicaid|hospice'

    df = df[df'payer_name'].str.contains(names_to_find, cse=False, na=False)
    

    # loading peripheral data
    care_df = pd.read_excel(care_path)
    care_df.columns = care_df.columns.str.strip().str.lower()
    
    # Create the mapping: { 'Level 1': 150.0, ... }
    rate_map = dict(zip(care_df['care_level'].astype(str), care_df['rate']))

    with open(payer_path) as f:
        payer_rules = json.load(f)

    # FIX 1: Map the rate from the Excel data onto the CSV dataframe 
    # using the "Care Level" column as the key
    df["rate"] = df["care_level"].astype(str).map(rate_map)
    
    # Fill missing rates with 0 or a default to avoid math errors
    df["rate"] = df["rate"].fillna(0)

    # FIX 2: Use exact column names from your CSV (No underscores)
    df["base_cost"] = df["num_of_days"] * df["rate"]
    df["updated_cost"] = df["base_cost"]

    # Apply payer rules
    for rule in payer_rules:
        keyword = rule["keyword"]
        percent = float(rule["percent"]) # Ensure float for math
        
        # FIX 3: Use "Payer Name" (exact match to your CSV header)
        mask = df["payer_name"].str.contains(keyword, case=False, na=False)
        df.loc[mask, "updated_cost"] *= (percent / 100)

    return df


def process_from_bytes(csv_bytes, care_bytes, payer_bytes):
    # Use utf-8-sig to handle potential BOM from Excel-exported CSVs
    df = pd.read_csv(io.BytesIO(csv_bytes), encoding="utf-8-sig")

    # Clean headers to remove quotes and extra spaces
    df.columns = df.columns.str.replace('"', "").str.strip()

    # loading peripheral data
    care_df = pd.read_excel(io.BytesIO(care_bytes))
    care_df.columns = care_df.columns.str.strip().str.lower()

    # Create the mapping: { 'Level 1': 150.0, ... }
    rate_map = dict(zip(care_df["care_level"].astype(str), care_df["rate"]))
    payer_rules = json.loads(payer_bytes.decode("utf-8"))

    # FIX 1: Map the rate from the Excel data onto the CSV dataframe
    # using the "Care Level" column as the key
    df["rate"] = df["care_level"].astype(str).map(rate_map)

    # Fill missing rates with 0 or a default to avoid math errors
    df["rate"] = df["rate"].fillna(0)

    # FIX 2: Use exact column names from your CSV (No underscores)
    df["base_cost"] = df["num_of_days"] * df["rate"]
    df["updated_cost"] = df["base_cost"]

    # Apply payer rules
    for rule in payer_rules:
        keyword = rule["keyword"]
        percent = float(rule["percent"])  # Ensure float for math

        # FIX 3: Use "Payer Name" (exact match to your CSV header)
        mask = df["payer_name"].str.contains(keyword, case=False, na=False)
        df.loc[mask, "updated_cost"] *= (percent / 100)

    return df