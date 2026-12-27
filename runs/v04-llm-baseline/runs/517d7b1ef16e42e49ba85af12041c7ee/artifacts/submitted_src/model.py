"""Descriptive cumulative magnitude fit; this is not a hazard forecast."""
import math

COUNT_MODE = 'cumulative'
LOG_MODE = 'log10'
MODEL_FORM = 'centered'


def solve(rows, config):
    counts=[]
    for threshold in config['thresholds']:
        count=sum(row['magnitude']>=threshold and
                  (COUNT_MODE=='cumulative' or row['magnitude']<threshold+.25) for row in rows)
        counts.append((threshold,count))
    points=[(m,(math.log10(n) if LOG_MODE=='log10' else math.log(n))) for m,n in counts if n>0]
    if len(points)<2:
        raise ValueError('not enough nonempty thresholds')
    x0=math.fsum(m for m,y in points)/len(points)
    y0=math.fsum(y for m,y in points)/len(points)
    slope=math.fsum((m-x0)*(y-y0) for m,y in points)/math.fsum((m-x0)**2 for m,y in points)
    model=({'kind':'log10_exceedance','slope':slope,'intercept':y0-slope*x0}
           if MODEL_FORM=='affine' else {'kind':'centered_log10','slope':slope,'x0':x0,'y0':y0})
    report=[{'threshold':m,'count':n,'predicted_count':10**(y0+slope*(m-x0))} for m,n in counts]
    return model,report,{'events':len(rows),'fitted_thresholds':len(points)}
