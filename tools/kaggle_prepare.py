"""Aggregate the Kaggle "FMCG Daily Sales Data (2022-2024)" CSV (CC0, Beata Faron) into the small
monthly files the demo seeder replays.

Usage:  python tools/kaggle_prepare.py /path/to/FMCG_2022_2024.csv
Writes: custom_addons/fmcg_sop_integrity/data/kaggle/fmcg_sku.csv
        custom_addons/fmcg_sop_integrity/data/kaggle/fmcg_monthly.csv

Only the year 2024 is kept (12 months). The raw file is never committed.
"""
import csv
import os
import sys
from collections import defaultdict

YEAR = '2024'
OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'custom_addons', 'fmcg_sop_integrity',
                       'data', 'kaggle')


def aggregate(rows, year=YEAR):
    """rows: iterable of dicts from the raw CSV. Returns (skus, monthly) lists of dicts."""
    skus = {}
    acc = defaultdict(lambda: {'units': 0, 'price_sum': 0.0, 'days': 0, 'promo': 0,
                               'lead_sum': 0, 'lead_sq': 0})
    for row in rows:
        if not row['date'].startswith(year):
            continue
        skus.setdefault(row['sku'], {'sku': row['sku'], 'brand': row['brand'],
                                     'segment': row['segment'], 'category': row['category']})
        key = (int(row['date'][5:7]), row['sku'], row['channel'], row['region'])
        a = acc[key]
        lead = int(row['delivery_days'])
        a['units'] += int(row['units_sold'])
        a['price_sum'] += float(row['price_unit'])
        a['days'] += 1
        a['promo'] += int(row['promotion_flag'])
        a['lead_sum'] += lead
        a['lead_sq'] += lead * lead
    monthly = []
    for (month, sku, channel, region), a in sorted(acc.items()):
        n = a['days']
        mean = a['lead_sum'] / n
        var = max(0.0, a['lead_sq'] / n - mean * mean)
        monthly.append({
            'month': month, 'sku': sku, 'channel': channel, 'region': region,
            'units': a['units'], 'price': round(a['price_sum'] / n, 2),
            'promo_share': round(a['promo'] / n, 2),
            'lead_mean': round(mean, 2), 'lead_std': round(var ** 0.5, 2),
        })
    return sorted(skus.values(), key=lambda s: s['sku']), monthly


def write_csv(path, rows):
    with open(path, 'w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(src):
    with open(src, newline='') as fh:
        skus, monthly = aggregate(csv.DictReader(fh))
    os.makedirs(OUT_DIR, exist_ok=True)
    write_csv(os.path.join(OUT_DIR, 'fmcg_sku.csv'), skus)
    write_csv(os.path.join(OUT_DIR, 'fmcg_monthly.csv'), monthly)
    print("%d SKUs, %d monthly rows" % (len(skus), len(monthly)))


if __name__ == '__main__':
    main(sys.argv[1])
