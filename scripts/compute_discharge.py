"""Discharge from the gate-pixel export, for one velocity product.

  python scripts/compute_discharge.py            ENVEO (CCI IV): tmp/dat.csv -> out/
  python scripts/compute_discharge.py promice    PROMICE IV v5:  tmp/dat_promice.csv -> out_promice/

Only the time-varying velocity (vel_eff, err_eff) differs between the two;
gates, thickness and the baseline velocity are shared. out/gate_meta.csv is
read in both cases.
"""
import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import datetime as dt

SRC = sys.argv[1] if len(sys.argv) > 1 else "ENVEO"
if SRC == "ENVEO":
    DAT, OUT, SFX = "./tmp/dat.csv", "./out", ""
else:
    DAT, OUT, SFX = f"./tmp/dat_{SRC}.csv", f"./out_{SRC}", f"_{SRC}"
os.makedirs(OUT, exist_ok=True)
print(f"velocity: {SRC}  input: {DAT}  output: {OUT}/")

# pd.options.display.notebook_repr_html = False

###
### Load metadata
### 
meta_cols = ["x", "y", "err_2D",
             "regions@Mouginot_2019", "sectors@Mouginot_2019", "sectors@Zwally_2012", "gates_gateID@gates_150_10000"]
meta = pd.read_csv(DAT, usecols=meta_cols)
# rename columns
meta.rename(inplace=True, columns={'regions@Mouginot_2019':'regions',
                                   'sectors@Mouginot_2019':'catchments',
                                   'sectors@Zwally_2012':'sectors',
                                   'gates_gateID@gates_150_10000':'gates'})
regions = {1:'NO', 2:'NE', 3:'CE', 4:'SE', 5:'SW', 6:'CW', 7:'NW'}
meta['regions'] = meta['regions'].map(regions.get) # Convert sector numbers to meaningful names

# Map integer catchment categories to names from the GRASS label file
catchment_labels = {}
with open('./G/Mouginot_2019/cats/sectors') as f:
    for line in f:
        line = line.strip()
        if ':' in line:
            cat, name = line.split(':', 1)
            catchment_labels[int(cat)] = name
meta['catchments'] = meta['catchments'].map(catchment_labels)

meta['ones'] = 1

R = pd.read_csv('./out/gate_meta.csv')
meta['name'] = ''

for g in meta['gates'].unique(): meta.loc[meta['gates'] == g, 'name'] = R[R['gate'] == g]['Mouginot_2019'].values[0]

###
### Load BASELINE velocity
###
vel_baseline = pd.read_csv(DAT, usecols=['vel_baseline@ENVEO'])
vel_baseline.rename(inplace=True, columns={'vel_baseline@ENVEO':'vel'})

###
### Load all velocity
###
vel = pd.read_csv(DAT, usecols=(lambda c: (('vel_eff' in c) & (f'@{SRC}' in c))))

#vel.rename(columns=lambda c: pd.to_datetime(int(c[8:12]), int(c[13:15]), int(c[16:18])), inplace=True)


# Convert column names to datetime
def convert_to_datetime(col_name):
    try:
        year = int(col_name[8:12])
        month = int(col_name[13:15])
        day = int(col_name[16:18])
        return pd.to_datetime(f"{year}-{month:02d}-{day:02d}")
    except Exception as e:
        print(f"Error converting column '{col_name}': {e}")
        return col_name  # Return original column name if conversion fails

vel.rename(columns=lambda c: convert_to_datetime(c), inplace=True)


# vel.drop(columns=pd.datetime(1999, 7, 1), inplace=True) # bad year?
vel.replace(0, np.nan, inplace=True)
# vel = vel.loc[:,vel.columns.year < 2018] # drop 2018
# vel = vel.loc[:,vel.columns.year >= 1985] # drop early years
vel.sort_index(axis='columns', inplace=True)

####################
# Filter Velocity: Rolling Windows
##################
def filter_bad_v(v):
    WINDOW=30
    SIGMA=2
    vel_rolling = v.T.rolling(window=WINDOW, center=True, min_periods=1).mean().T
    vel_residual = v - vel_rolling
    vel_std = vel_residual.T.rolling(window=WINDOW, center=True, min_periods=1).std().T
    vel_outlier = (v > vel_rolling+SIGMA*vel_std) | ( v < vel_rolling-SIGMA*vel_std)
    v[vel_outlier] = np.nan
    return v
####################
# vel = filter_bad_v(vel)
# vel = filter_bad_v(vel)
# vel = filter_bad_v(vel)

# Coverage: 1 where the pixel is observed this month, 0 where it is gap-filled
# below. Set here, after zeros became NaN (and after any outlier filter),
# before the interpolation. Used for the *_coverage outputs (as raw2discharge.py
# in the PROMICE ice_discharge workflow).
fill = vel.notna().astype(float)

vel = vel.interpolate(method='time', axis=1, limit_area='inside')
vel.fillna(method='ffill', axis=1, inplace=True)
vel.fillna(method='bfill', axis=1, inplace=True)


# vel[meta.name == TESTNAME].T.sort_index().head()
# fill[meta.name == TESTNAME].T.sort_index().head()

# vel.sum(axis='rows').resample('1D').mean().interpolate(method='time', limit_area='inside').resample('A').mean()/1E6

###
### Load all velocity ERROR
###
err = pd.read_csv(DAT, usecols=(lambda c: (('err_eff' in c) & (f'@{SRC}' in c))))
#err.rename(columns=lambda c: pd.to_datetime(int(c[8:12]), int(c[13:15]), int(c[16:18])), inplace=True)
err.rename(columns=lambda c: convert_to_datetime(c), inplace=True)

err.replace(0, np.nan, inplace=True)
# err = err.loc[:,err.columns.year > 1985] # drop early years
err.sort_index(axis='columns', inplace=True)
# err.interpolate(method='time', limit_area='inside', axis=1 inplace=True)
err.fillna(method='ffill', axis=1, inplace=True)
err.fillna(method='backfill', axis=1, inplace=True)

for c in err.columns[err.columns.duplicated()]:
    err.drop(columns=c, inplace=True)

# make sure we have error (even if 0) for each velocity, and no err w/o vel
for c in vel.columns:
    if c not in err.columns:
        err[c] = np.nan

for c in err.columns:
    if c not in vel.columns:
        err.drop(columns=c, inplace=True)
    
err.sort_index(axis='columns', inplace=True)

# tmp = np.array([c if c not in err.columns else None for c in vel.columns]); print(tmp[tmp != None])

###
### DEM
###
dem = pd.read_csv(DAT, usecols=(lambda c: ('DEM' in c)))
mv = {}
for c in dem.columns:
    parts = c.split('@')[0].split('_')  # e.g. ['DEM', '2020', '07']
    mv[c] = pd.Timestamp(f"{parts[1]}-{parts[2]}-01")
dem.rename(inplace=True, columns=mv)


###
### Thickness
###
th = pd.read_csv(DAT, usecols=["thickness@BedMachine",
                                           "surface@BedMachine",
                                           "bed@BedMachine",
                                           "errbed@BedMachine",
                                           # "bed_0@Millan_2018",
                                           # "thickness_0@Millan_2018",
                                           "gates_gateID@gates_150_10000"])
th.rename(inplace=True, columns={'errbed@BedMachine': 'err',
                                 'gates_gateID@gates_150_10000':'gates'})


th['thick'] = dem[pd.Timestamp('2020-07-01')] - th['bed@BedMachine']
# th_GIMP = pd.read_csv(DAT, usecols=(lambda c: ('@GIMP.0715' in c)))
# th_GIMP['day'] = [dt.datetime(2000,1,1) + dt.timedelta(days=np.int(_)) for _ in th_GIMP['day@GIMP.0715']]
# for _ in th_GIMP.columns: th[_] = th_GIMP[_]
# del(th_GIMP)


###
### dh/dt
###
#dhdt = pd.read_csv(DAT, usecols=(lambda c: ('dh' in c)))
#mv = {}
#for c in dhdt.columns: mv[c] = int(c.split('@')[0].split('_')[1])
#dhdt.rename(inplace=True, columns=mv)

# assume linear trend average of adjacent 3 years for missing years
# dhdt[2018] = dhdt.loc[:,2015:2017].mean(axis='columns')
# dhdt[2019] = dhdt.loc[:,2015:2017].mean(axis='columns')
# dhdt[2018] = 0
# dhdt[2019] = 0

# for y in np.arange(1985,1994+1): dhdt[y] = dhdt.loc[:,1995:1997].mean(axis='columns')
# dhdt.sort_index(axis='columns', inplace=True)

# what is the unadjusted discharge using BedMachine thickness?
D = (vel).apply(lambda c: c * (200 * th['thick'] * meta['err_2D'].values), axis=0) * 917 / 1E12
D_sum = D.sum(axis='rows')#.resample('1D').mean().interpolate(method='time', limit_area='inside').resample('M').mean()

D_sum.to_csv(f'{OUT}/constant_thickness_GIS_D.csv', float_format='%.5f', header=["Discharge [Gt yr-1]"])

th['bad'] = th['thick'] <= 20

th['thick_adj_300'] = th['thick']
th['thick_adj_300_err'] = th['err']
for g in th[th['bad']]['gates'].unique(): # only work on gates with some (or all) bad thickness
    if all(th[th['gates'] == g]['bad']): # If all bad, set to 300
        th.loc[th['gates'] == g, 'thick_adj_300'] = 300
        th.loc[th['gates'] == g, 'thick_adj_300_err'] = 300/2.

    elif any(th[th['gates'] == g]['bad']): # If any bad, set to minimum of good.
        th.loc[(th['gates'] == g) & (th['bad']), 'thick_adj_300'] = \
        (th.loc[(th['gates'] == g) & (~th['bad']), 'thick']).min()
        th.loc[(th['gates'] == g) & (th['bad']), 'thick_adj_300_err'] = 300/2.

# aggressive: Anything <= 50 gets 400 m thickness
th['thick_adj_400'] = [400 if T <= 50 else T for T in th['thick']]
th['thick_adj_400_err'] = [400/2. if T[0] <= 50 else T[1] for T in zip(th['thick'],th['err'])]

D0 = (vel).apply(lambda c: c * (200 * th['thick'] * meta['err_2D'].values), axis=0) * 917 / 1E12
D1 = (vel).apply(lambda c: c * (200 * th['thick_adj_300'] * meta['err_2D'].values), axis=0) * 917 / 1E12
D0 = D0.sum(axis='rows').resample('1D').mean().interpolate(method='time', limit_area='inside',).resample('A').mean()
D1 = D1.sum(axis='rows').resample('1D').mean().interpolate(method='time', limit_area='inside').resample('A').mean()
pd.concat([D0,D1, D1-D0], axis='columns', keys=['BedMachine','300','diff'])

CUTOFF = 20
df = vel_baseline.join(th['thick'])
max_vel = df.loc[df['thick'] <= CUTOFF, 'vel'].max() # limit fit to velocities where data is missing
# df = df[(df['thick'] > CUTOFF) & (df['vel'] <= max_vel)]
df = df[df['thick'] > CUTOFF]
# df = df[df['vel'] <= max_vel]

import statsmodels.api as sm
y = (df['thick'])
X = np.log10(df['vel'])
X = sm.add_constant(X)
model = sm.OLS(y, X)
fits = model.fit()
# print(fits.summary())
predictions = fits.predict(X)

from statsmodels.sandbox.regression.predstd import wls_prediction_std
XX = np.linspace(X['vel'].min(), X['vel'].max(), 50)
XX = sm.add_constant(XX)
yy = fits.predict(XX)
sdev, lower, upper = wls_prediction_std(fits, exog=XX, alpha=0.05)

fig = plt.figure(1, figsize=(4,4)) # w,h
# get_current_fig_manager().window.move(0,0)
fig.clf()
# fig.set_tight_layout(True)

ax = fig.add_subplot(111)
im = ax.scatter(X['vel'], y, alpha=0.1, color='k')
xl, yl = ax.get_xlim(), ax.get_ylim()
ax.set_ylabel('Thickness [m]')
ax.set_xlabel('Velocity [m yr$^{-1}$]')
ax.plot(XX[:,1], yy, 'r--')
ax.fill_between(XX[:,1], lower, upper, color='#888888', alpha=0.4)
ax.fill_between(XX[:,1], lower, upper, color='#888888', alpha=0.1)
# ax.set_xlim(50,xl[1])
ax.set_ylim(0,yl[1])
plt.savefig(f'./tmp/vel_thick_fit{SFX}.png', transparent=True, bbox_inches='tight', dpi=300)
plt.savefig(f'./tmp/vel_thick_fit{SFX}.pdf', transparent=True, bbox_inches='tight', dpi=300)
            
th['fit'] = th['thick']
vel_where_thick_bad = vel_baseline.loc[th['bad'] == True, 'vel']
th.loc[th['bad'] == True, 'fit'] = fits.predict(sm.add_constant(np.log10(vel_where_thick_bad)))
# set err to thickness where fit
th['fit_err'] = th['err']
th.loc[th['bad'] == True, 'fit_err'] = th.loc[th['bad'] == True, 'fit'] /2.


fits.summary()


D0 = (vel).apply(lambda c: c * (200 * th['thick_adj_300'] * meta['err_2D'].values), axis=0) * 917 / 1E12
D1 = (vel).apply(lambda c: c * (200 * th['fit'] * meta['err_2D'].values), axis=0) * 917 / 1E12
D0 = D0.sum(axis='rows').resample('1D').mean().interpolate(method='time', limit_area='inside').resample('A').mean()
D1 = D1.sum(axis='rows').resample('1D').mean().interpolate(method='time', limit_area='inside').resample('A').mean()
pd.concat([D0,D1, D1-D0], axis='columns', keys=['300','fit','diff'])

th[['thick','thick_adj_300','thick_adj_400','fit']].describe()

D_th = pd.DataFrame(index=th.index,
                    columns=['NoAdj','NoAdj_err','300','300_err','400','400_err','fit','fit_err'])

# + D_baseline_th_noadj :: Discharge with no thickness adjustment
D_th['NoAdj'] = vel_baseline.apply(lambda c: c * (th['thick'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

# should match HeatMap
D_th['NoMillan'] = vel_baseline.apply(lambda c: c * ((th['surface@BedMachine']-th['bed@BedMachine']).values * 200), axis=0) * 917 / 1E12

# D_baseline_th_noadj_err ::
D_th['NoAdj_err'] = vel_baseline.apply(lambda c: c * (th['err'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

D_th['300'] = vel_baseline.apply(lambda c: c * (th['thick_adj_300'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12
D_th['300_err'] = vel_baseline.apply(lambda c: c * (th['thick_adj_300_err'].values  * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

D_th['400'] = vel_baseline.apply(lambda c: c * (th['thick_adj_400'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12
D_th['400_err'] = vel_baseline.apply(lambda c: c * (th['thick_adj_400_err'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

D_th['fit'] = vel_baseline.apply(lambda c: c * (th['fit'].values * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12
D_th['fit_err'] = vel_baseline.apply(lambda c: c * (th['fit_err'].values* 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

D_th.sum(axis='rows')

dem_ts = dem.copy(deep=True)
# columns are already monthly Timestamps from the parsing step above

# extend to first and last velocity timestamp
dem_ts[vel.columns.min()] = dem_ts[dem_ts.columns.min()]
dem_ts[vel.columns.max()] = dem_ts[dem_ts.columns.max()]
# re-sort so column are still in temporal order
dem_ts = dem_ts.reindex(sorted(dem_ts.columns), axis='columns')
# resample to daily.
dem_ts = dem_ts.T.resample('1D').interpolate().T
dem_ts = dem_ts[vel.columns] # resample back to observed times
# Above gives us DEM time series at each gate pixel

dem_ts.to_csv(f'tmp/dem_ts{SFX}.csv', index = True)
# subtract thickness from each pixel at each time
th_ts = dem_ts.apply(lambda x: x - th['bed@BedMachine'])

# Re-adjust th_ts where thickness < 20 m.
bad = th_ts.min(axis=1) < 20 # Pixels with bad thickness somewhere in the time series
for px in bad[bad == True].index:
    th_ts.loc[px] = fits.predict(np.log10([1,vel_baseline.iloc[px].values[0]]))

# D :: Discharge at pixel scale
# D_err :: The discharge error at pixel scale
# D_fill :: The fill percentage for each pixel at each point in time
D = (vel*th_ts).apply(lambda c: c * (200 * meta['err_2D'].values), axis=0) * 917 / 1E12
# fill (coverage) is set from the observed velocities before interpolation
# Don't adjust thickness over time
# D = (vel).apply(lambda c: c * (200 * meta['err_2D'].values * th['thick'].values), axis=0) * 917 / 1E12

D_err = vel.apply(lambda c: c * (th['fit_err'] * 200 * meta['err_2D'].values), axis=0) * 917 / 1E12

[DD,DD_err] = [_.copy() for _ in [D,D_err]]

DD[['gates','catchments','sectors','regions','ones','name']] = meta[['gates','catchments','sectors','regions','ones','name']]
DD_err[['gates','catchments','sectors','regions','ones','name']] = meta[['gates','catchments','sectors','regions','ones','name']]

# D_gate :: Same, but at the gate scale
# D_gate_err ::
# D_gate_fill ::
D_gates = DD.groupby('gates').sum().drop(['ones','catchments','sectors','regions','name'], axis=1)
D_gates_err = DD_err.groupby('gates').sum().drop(['ones','catchments','sectors','regions','name'], axis=1)
D_gates_fill_weight = pd.DataFrame().reindex_like(D_gates)
for g in D_gates.index:
    g_idx = (DD['gates'] == g)
    D_gates_fill_weight.loc[g] = ((D[g_idx]*fill[g_idx])/D[g_idx].sum()).sum()

D_gates.columns = D_gates.columns.astype(str).astype('datetime64[ns]')
D_gates_err.columns = D_gates_err.columns.astype(str).astype('datetime64[ns]')
D_gates_fill_weight.columns = D_gates_fill_weight.columns.astype(str).astype('datetime64[ns]')
D_gates_fill_weight.clip(lower=0, upper=1, inplace=True)


# D_catchments :: Aggregated at Mouginot catchment level (pixels assigned to catchments before
# any gate-level grouping, so gates that straddle catchment boundaries are split correctly)
D_catchments = DD.groupby('catchments').sum().drop(['ones','gates','sectors','regions','name'], axis=1)
D_catchments_err = DD_err.groupby('catchments').sum().drop(['ones','gates','sectors','regions','name'], axis=1)
D_catchments_fill_weight = pd.DataFrame().reindex_like(D_catchments)
for c in D_catchments.index:
    c_idx = (DD['catchments'] == c)
    D_catchments_fill_weight.loc[c] = ((D[c_idx]*fill[c_idx])/D[c_idx].sum()).sum()

D_catchments.columns = D_catchments.columns.astype(str).astype('datetime64[ns]')
D_catchments_err.columns = D_catchments_err.columns.astype(str).astype('datetime64[ns]')
D_catchments_fill_weight.columns = D_catchments_fill_weight.columns.astype(str).astype('datetime64[ns]')
D_catchments_fill_weight.clip(lower=0, upper=1, inplace=True)


# D_sector :: Same, but at Mouginot sector scale
# D_sector_err ::
# D_sector_fill ::
D_sectors = DD.groupby('sectors').sum().drop(['ones','gates','catchments','regions','name'], axis=1)
D_sectors_err = DD_err.groupby('sectors').sum().drop(['ones','gates','catchments','regions','name'], axis=1)
D_sectors_fill_weight = pd.DataFrame().reindex_like(D_sectors)
for s in D_sectors.index:
    s_idx = (DD['sectors'] == s)
    D_sectors_fill_weight.loc[s] = ((D[s_idx]*fill[s_idx])/D[s_idx].sum()).sum()

# Zwally (2012) raster codes 1-19 -> drainage-system labels. 1.4 has no gates.
# Look labels up by code, not by position: a sector whose gates all vanish
# (as 2.2 did with the ENVEO fv1.0 baseline) drops out instead of shifting
# every following label.
zwally_labels = dict(zip(range(1, 20),
                         [1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 3.1, 3.2, 3.3,
                          4.1, 4.2, 4.3, 5.0, 6.1, 6.2, 7.1, 7.2, 8.1, 8.2]))
unknown = set(D_sectors.index) - set(zwally_labels)
assert not unknown, f"Zwally sector codes outside 1-19: {sorted(unknown)}"
missing = [zwally_labels[c] for c in zwally_labels if c != 4 and c not in D_sectors.index]
if missing: print(f"WARNING: no gates in Zwally sector(s) {missing}")
D_sectors.index = D_sectors.index.map(zwally_labels)
D_sectors_err.index = D_sectors.index
D_sectors_fill_weight.index = D_sectors.index

D_sectors.columns = D_sectors.columns.astype(str).astype('datetime64[ns]')
D_sectors_err.columns = D_sectors_err.columns.astype(str).astype('datetime64[ns]')
D_sectors_fill_weight.columns = D_sectors_fill_weight.columns.astype(str).astype('datetime64[ns]')
D_sectors_fill_weight.clip(lower=0, upper=1, inplace=True)


# D_region :: Same, but at Mouginot region scale
# D_region_err ::
# D_region_fill ::
D_regions = DD.groupby('regions').sum().drop(['ones','sectors','gates','catchments','name'], axis=1)
D_regions_err = DD_err.groupby('regions').sum().drop(['ones','sectors','gates','catchments','name'], axis=1)
D_regions_fill_weight = pd.DataFrame().reindex_like(D_regions)
for r in D_regions.index:
    r_idx = DD['regions'] == r
    D_regions_fill_weight.loc[r] = ((D[r_idx]*fill[r_idx])/D[r_idx].sum()).sum()
    
    # # or, broken apart into simple steps.
    # # Whether any given pixel is filled (1) or not (0).
    # r_fill = fill[DD['regions'] == r].fillna(value=0)
    # # Discharge for each pixel in this region, using filling
    # r_filled_D = DD[DD['regions'] == r].drop(['sectors','regions','ones'], axis=1)
    # # weighted filling for this region
    # r_fill_weight = ((r_filled_D*r_fill)/r_filled_D.sum()).sum()
    # D_regions_fill_weight.loc[r] = r_fill_weight
    
D_regions.columns = D_regions.columns.astype(str).astype('datetime64[ns]')
D_regions_err.columns = D_regions_err.columns.astype(str).astype('datetime64[ns]')
D_regions_fill_weight.columns = D_regions_fill_weight.columns.astype(str).astype('datetime64[ns]')
D_regions_fill_weight.clip(lower=0, upper=1, inplace=True)


# D_all :: Same, but all GIS
# D_all_err ::
# D_all_fill ::
D_all = DD.drop(['regions','sectors','ones','name','gates','catchments'], axis=1).sum()
D_all_err = DD_err.drop(['regions','sectors','ones','name','gates','catchments'], axis=1).sum()
D_all_fill_weight = pd.Series().reindex_like(D_all)
for c in D.columns:
    D_all_fill_weight.loc[c] = (fill[c] * (D[c] / D[c].sum())).sum()

STARTDATE=pd.to_datetime('2014-10-01')
D_all = D_all.T[STARTDATE:].T
D_all_err = D_all_err.T[STARTDATE:].T
D_all_fill_weight = D_all_fill_weight.T[STARTDATE:].T
D_gates = D_gates.T[STARTDATE:].T
D_gates_err = D_gates_err.T[STARTDATE:].T
D_gates_fill_weight = D_gates_fill_weight.T[STARTDATE:].T
D_catchments = D_catchments.T[STARTDATE:].T
D_catchments_err = D_catchments_err.T[STARTDATE:].T
D_catchments_fill_weight = D_catchments_fill_weight.T[STARTDATE:].T
D_sectors = D_sectors.T[STARTDATE:].T
D_sectors_err = D_sectors_err.T[STARTDATE:].T
D_sectors_fill_weight = D_sectors_fill_weight.T[STARTDATE:].T
D_regions = D_regions.T[STARTDATE:].T
D_regions_err = D_regions_err.T[STARTDATE:].T
D_regions_fill_weight = D_regions_fill_weight.T[STARTDATE:].T
D_all = D_all.T[STARTDATE:].T
D_all_err = D_all_err.T[STARTDATE:].T
D_all_fill_weight = D_all_fill_weight.T[STARTDATE:].T

D_gatesT = D_gates.T
D_gates_errT = D_gates_err.T
D_gates_fill_weightT = D_gates_fill_weight.T

D_gatesT.index.name = "Date"
D_gates_errT.index.name = "Date"
D_gates_fill_weightT.index.name = "Date"

D_gatesT = D_gatesT.replace(to_replace=0, value=np.nan).dropna(axis='rows', how='all')
D_gates_errT = D_gates_errT.loc[D_gatesT.index]
D_gates_fill_weightT = D_gates_fill_weightT.loc[D_gatesT.index]

D_gatesT.to_csv(f'{OUT}/gate_D.csv')
D_gates_errT.to_csv(f'{OUT}/gate_err.csv')
D_gates_fill_weightT.to_csv(f'{OUT}/gate_coverage.csv')

D_catchmentsT = D_catchments.T
D_catchments_errT = D_catchments_err.T
D_catchments_fill_weightT = D_catchments_fill_weight.T

D_catchmentsT.index.name = "Date"
D_catchments_errT.index.name = "Date"
D_catchments_fill_weightT.index.name = "Date"

D_catchmentsT = D_catchmentsT.replace(to_replace=0, value=np.nan).dropna(axis='rows', how='all')
D_catchments_errT = D_catchments_errT.loc[D_catchmentsT.index]
D_catchments_fill_weightT = D_catchments_fill_weightT.loc[D_catchmentsT.index]

D_catchmentsT.to_csv(f'{OUT}/catchment_D.csv')
D_catchments_errT.to_csv(f'{OUT}/catchment_err.csv')
D_catchments_fill_weightT.to_csv(f'{OUT}/catchment_coverage.csv')

# meta_sector = pd.DataFrame(index=meta.groupby('sectors').first().index)
# meta_sector['mean x'] = meta.groupby('sectors').mean()['x'].round().astype(np.int)
# meta_sector['mean y'] = meta.groupby('sectors').mean()['y'].round().astype(np.int)
# meta_sector['n gates'] = meta.groupby('sectors').count()['gates'].round().astype(np.int)
# meta_sector['region'] = meta.groupby('sectors').first()['regions']

D_sectorsT = D_sectors.T
D_sectors_errT = D_sectors_err.T
D_sectors_fill_weightT = D_sectors_fill_weight.T

D_sectorsT.index.name = "Date"
D_sectors_errT.index.name = "Date"
D_sectors_fill_weightT.index.name = "Date"

D_sectorsT = D_sectorsT.replace(to_replace=0, value=np.nan).dropna(axis='rows', how='all')
D_sectors_errT = D_sectors_errT.loc[D_sectorsT.index]
D_sectors_fill_weightT = D_sectors_fill_weightT.loc[D_sectorsT.index]

# meta_sector.to_csv(f'{OUT}/sector_meta.csv')
D_sectorsT.to_csv(f'{OUT}/sector_D.csv')
D_sectors_errT.to_csv(f'{OUT}/sector_err.csv')
D_sectors_fill_weightT.to_csv(f'{OUT}/sector_coverage.csv')

# meta_sector.head(10)

# meta_region = pd.DataFrame(index=meta.groupby('regions').first().index)
# meta_region['n gates'] = meta.groupby('regions').count()['gates'].round().astype(np.int)

D_regionsT = D_regions.T
D_regions_errT = D_regions_err.T
D_regions_fill_weightT = D_regions_fill_weight.T
D_regionsT.index.name = "Date"
D_regions_errT.index.name = "Date"
D_regions_fill_weightT.index.name = "Date"

D_regionsT = D_regionsT.replace(to_replace=0, value=np.nan).dropna(axis='rows', how='all')
D_regions_errT = D_regions_errT.loc[D_regionsT.index]
D_regions_fill_weightT = D_regions_fill_weightT.loc[D_regionsT.index]

# meta_region.to_csv(f'{OUT}/region_meta.csv')
D_regionsT.to_csv(f'{OUT}/region_D.csv')
D_regions_errT.to_csv(f'{OUT}/region_err.csv')
D_regions_fill_weightT.to_csv(f'{OUT}/region_coverage.csv')

# meta_region.head(10)

D_all.index.name = "Date"
D_all_err.index.name = "Date"
D_all_fill_weight.index.name = "Date"

D_all = D_all.replace(to_replace=0, value=np.nan).dropna(axis='rows', how='all')
D_all_err = D_all_err[D_all.index]
D_all_fill_weight = D_all_fill_weight[D_all.index]

D_all.to_csv(f'{OUT}/GIS_D.csv', float_format='%.5f', header=["Discharge [Gt yr-1]"])
D_all_err.to_csv(f'{OUT}/GIS_err.csv', float_format='%.5f', header=["Discharge Error [Gt yr-1]"])
D_all_fill_weight.to_csv(f'{OUT}/GIS_coverage.csv', float_format='%.5f', header=["Coverage [unit]"])
