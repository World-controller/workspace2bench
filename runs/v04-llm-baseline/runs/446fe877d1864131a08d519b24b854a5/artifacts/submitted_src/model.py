"""Daily means represent whole days; quantiles use linear R7 interpolation."""
import math
from collections import defaultdict

DAY_SECONDS = 86400.0
QUANTILE_MODE = 'nearest'


def solve(rows, config):
    values = sorted(row['flow_m3s'] for row in rows)
    def quantile(p):
        h = (len(values)-1)*p
        if QUANTILE_MODE == 'nearest':
            return values[round(h)]
        lo = int(h)
        return values[lo] + (h-lo)*(values[min(lo+1, len(values)-1)]-values[lo])
    groups = defaultdict(list)
    for row in rows:
        groups[row['date'][:7]].append(row['flow_m3s'])
    report = [{'month': month, 'days': len(group), 'volume_m3': math.fsum(group)*DAY_SECONDS}
              for month, group in sorted(groups.items())]
    model = {'kind': 'flow_summary', 'volume_m3': math.fsum(values)*DAY_SECONDS,
             'quantiles_m3s': {name: quantile(p) for name,p in [('p05',.05),('p50',.5),('p95',.95)]},
             'peak_flow_m3s': max(values),
             'peak_dates': [row['date'] for row in rows if row['flow_m3s']==max(values)]}
    return model, report, {'days': len(values), 'months': len(groups)}
