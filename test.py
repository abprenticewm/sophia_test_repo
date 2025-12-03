import pandas as pd

df = pd.read_csv("data/gauge_data_processed.csv")

print("dtype site_no:", df['site_no'].dtype)
print("Unique DOY in processed data:", len(df['day_of_year'].unique()))
print("Sample DOY values:", df['day_of_year'].unique()[:10])

df_hist = pd.read_csv("data/historical_p90.csv")

print("\nhistorical dtype site_no:", df_hist['site_no'].dtype)
print("Historical DOY range:", df_hist['day_of_year'].min(), "to", df_hist['day_of_year'].max())