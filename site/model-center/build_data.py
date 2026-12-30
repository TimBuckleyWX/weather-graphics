"""Build data.json for the WFMY Weather Impact Model Center, straight from the agencies' own data (no Open-Meteo).

Sources
  NOAA GEFS, GFS          dynamical.org open copies (CC BY 4.0) of NOAA NODD data
  ECMWF ENS, AIFS ENS,    dynamical.org open copies (CC BY 4.0, ECMWF Terms of Use) of ECMWF open data
  AIFS Single
  Canadian GEPS, GDPS     Environment and Climate Change Canada MSC Datamart (dd.weather.gc.ca), GRIB2
  NBM                     NBM text (NBS + NBE) from the Iowa Environmental Mesonet
  NWS forecast            api.weather.gov gridpoint forecast
  Climatology             NOAA 1991-2020 normals and station history through ACIS

The native Euro ENS and GEFS copies hold only 00Z runs, so the newest complete Euro ENS (12Z) or GEFS (06Z, 12Z,
18Z) run is read from dynamical.org's virtual copies of the agencies' GRIB files when it is newer.
Days run 1 AM to 1 AM EST (06Z to 06Z); NBM precipitation and snow run 7 AM to 7 AM.
Cloud cover (low, middle, high, total) is a 6-hour average, from the virtual copies, for the same run as the rest.
Model snow is liquid snowfall at 10:1. NWS and NBM use their own snow amounts.
Usage: python3 -I build_data.py OUTDIR [previous runs.json]
Needs: pip install "dynamical-catalog>=0.8.0" xarray eccodes
"""
import json, math, statistics as st, sys, time, os, tempfile, urllib.request, urllib.error, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np

# name, lat, lon, ACIS station id (climatology), [ACIS snow station], NBM station
CITIES = [
    ("Greensboro", 36.07, -79.79, "313630", None, "KGSO"),
    ("Winston-Salem", 36.10, -80.24, "319539", "313630", "KINT"),
    ("Burlington", 36.10, -79.44, "311239", None, "KBUY"),
    ("Reidsville", 36.35, -79.66, "317202", None, "KSIF"),
    ("Asheboro", 35.71, -79.81, "310286", None, "KHBI"),
    ("Mount Airy", 36.50, -80.61, "315890", None, "KMWK"),
]
ENS_MODELS = ["EURO", "EURO AI", "GFS", "CANADIAN"]
DET_MODELS = ["NWS", "NBM", "EURO", "EURO AI", "GFS", "CANADIAN"]
WIND_MODELS = ["EURO", "GFS"]  # ensembles with gusts; the blend counts them equally
CLOUD_MODELS = ["EURO", "EURO AI", "GFS"]  # ensembles and runs with low, middle and high cloud
INTERNAL = []  # Google WeatherNext is left out: this page is public and its terms allow internal use only
SNOW_TH = [0.1, 1, 2, 3, 4, 6, 8, 12]
RAIN_TH = [0.1, 0.25, 0.5, 1, 2, 3, 4, 6]
DAYS = 15
NB = DAYS * 4  # 6-hour blocks
TZ = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
KEEP_CYCLES = 6
H6 = dt.timedelta(hours=6)
MM = 1 / 25.4
UA = {"User-Agent": "WFMY Weather Impact Model Center (TimBuckleyWX@users.noreply.github.com)"}
LATS = np.array([c[1] for c in CITIES]); LONS = np.array([c[2] for c in CITIES]); NP = len(CITIES)


def log(*a): print(*a, file=sys.stderr, flush=True)


def fetch(url, body=None, tries=4, raw=False, headers=None):
    err = None
    for i in range(tries):
        try:
            h = dict(UA); h.update(headers or {})
            if body: h["Content-Type"] = "application/json"
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=h)
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read() if raw else json.load(r)
        except urllib.error.HTTPError as e:
            err = e
            if e.code == 404: break
            time.sleep(3 * (i + 1))
        except Exception as e:
            err = e; time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def r2(x): return None if x is None else round(x, 2)
def fmt_run(init): return f"{init:%HZ %a %-m/%-d}"


# ---------------------------------------------------------------- grid points
def weights(lat_axis, lon_axis, lat, lon):
    """Bilinear weights on a regular grid: four (lat index, lon index, weight) for one town."""
    lon_axis = np.asarray(lon_axis); lat_axis = np.asarray(lat_axis)
    if lon_axis.max() > 180 and lon < 0: lon += 360
    out = []
    dla = abs(lat_axis[1] - lat_axis[0]); dlo = abs(lon_axis[1] - lon_axis[0])
    ii = np.argsort(np.abs(lat_axis - lat))[:2]; jj = np.argsort(np.abs(lon_axis - lon))[:2]
    for i in ii:
        for j in jj:
            w = max(0, 1 - abs(lat_axis[i] - lat) / dla) * max(0, 1 - abs(lon_axis[j] - lon) / dlo)
            out.append((int(i), int(j), w))
    s = sum(w for *_, w in out) or 1
    return [(i, j, w / s) for i, j, w in out]


# ---------------------------------------------------------------- 6-hour blocks
class Series:
    """One model run at the towns: per member and town, values at each forecast step.
    amounts in inches per step (precip, snow liquid), temps in F, gusts in mph."""
    def __init__(self, init, valid, n_mem):
        self.init, self.valid, self.n = init, list(valid), n_mem
        self.prev = [init] + self.valid[:-1]
        self.v = {}

    def blocks(self, start, n=NB):
        """Per 6-hour block ending at start+6h*(k+1): sums of amounts (None unless the whole block is covered),
        max of hi/gust, min of lo. Arrays shaped [member][town][block]."""
        ends = [start + H6 * (k + 1) for k in range(n)]
        idx = [[] for _ in range(n)]; cover = [0.0] * n
        for s, (a, b) in enumerate(zip(self.prev, self.valid)):
            k = math.ceil((b - start) / H6) - 1
            if 0 <= k < n and b > a:
                idx[k].append(s); cover[k] += (b - a).total_seconds() / 3600
        out = {}
        for key, arr in self.v.items():
            res = np.full((self.n, NP, n), np.nan)
            for k in range(n):
                if not idx[k]: continue
                x = arr[:, :, idx[k]]
                if key in ("pr", "sn"):
                    if cover[k] >= 5.99: res[:, :, k] = np.nansum(x, axis=2) if not np.all(np.isnan(x)) else np.nan
                elif key == "lo":
                    with np.errstate(all="ignore"): res[:, :, k] = np.nanmin(x, axis=2)
                else:
                    with np.errstate(all="ignore"): res[:, :, k] = np.nanmax(x, axis=2)
            out[key] = res
        return out


def daily(b, key, i, need):
    """Day i from blocks 4i..4i+3; None when fewer than `need` blocks have data."""
    x = b[key][:, :, 4 * i:4 * i + 4]
    ok = ~np.isnan(x)
    cnt = ok.sum(axis=2)
    if key in ("pr", "sn"): v = np.where(ok, x, 0).sum(axis=2)
    elif key == "lo": v = np.where(ok, x, np.inf).min(axis=2)
    else: v = np.where(ok, x, -np.inf).max(axis=2)
    return np.where(cnt >= need, v, np.nan)


# ---------------------------------------------------------------- dynamical.org
def snow_frac_temp(t2, t850=None, t925=None):
    """Share of precipitation falling as snow, from temperatures (C). All snow at or below 0C at 2 m,
    none at 2C or warmer, and none where 850 or 925 mb is above freezing (a warm layer aloft)."""
    f = np.clip((2.0 - t2) / 2.0, 0, 1)
    if t850 is not None: f = np.where(t850 > 0.5, 0, f)
    if t925 is not None: f = np.where(t925 > 1.0, 0, f)
    return f


def dyn(ds_id, varnames, member_dim=True, min_lead_h=None):
    import dynamical_catalog as dc, xarray as xr, pandas as pd
    ds = dc.open(ds_id, chunks=None)
    la, lo = ("latitude", "longitude") if "latitude" in ds.dims else ("y", "x")
    W = [weights(ds[la].values, ds[lo].values, LATS[p], LONS[p]) for p in range(NP)]
    I = xr.DataArray([w[0] for ws in W for w in ws], dims="q"); J = xr.DataArray([w[1] for ws in W for w in ws], dims="q")
    wt = np.array([[w[2] for w in ws] for ws in W])  # town x 4
    order = (["ensemble_member"] if member_dim else []) + ["lead_time", "q"]
    for back in (1, 2, 3):
        it = ds.init_time.values[-back]
        x = ds[varnames].isel(init_time=-back).isel({la: I, lo: J}).load()
        lead_h = pd.to_timedelta(x.lead_time.values).total_seconds() / 3600
        p0 = x[varnames[0]].transpose(*order).values
        p0 = p0.reshape(-1, p0.shape[-2], p0.shape[-1]) if member_dim else p0[None]
        ok = [k for k in range(len(lead_h)) if not np.all(np.isnan(p0[:, k, :]))]
        need = min_lead_h or (min(lead_h[-1], 372) - 12)
        if ok and lead_h[ok[-1]] >= need: break
        log(ds_id, "init", str(it)[:13], "not complete yet, trying the run before")
    init = pd.Timestamp(it).to_pydatetime().replace(tzinfo=UTC)
    out = {}
    for v in varnames:
        a = x[v]
        dims = (["ensemble_member"] if member_dim else []) + ["lead_time", "q"]
        a = a.transpose(*dims).values
        if not member_dim: a = a[None]
        a = a.reshape(a.shape[0], a.shape[1], NP, 4)
        aw = np.einsum("mlpc,pc->mpl", np.nan_to_num(a, nan=0.0), wt)
        bad = np.isnan(a).any(axis=3).transpose(0, 2, 1)
        if v.startswith("categorical"):  # a type, not an amount: take the nearest point
            near = wt.argmax(axis=1)
            aw = np.stack([a[:, :, p, near[p]] for p in range(NP)], axis=1)
            bad = np.isnan(aw)
        aw[bad] = np.nan
        out[v] = aw  # member, town, lead
    valid = [init + dt.timedelta(hours=float(h)) for h in lead_h]
    return init, valid, out


def rate_to_in(rate, valid, init):
    """Average rate since the previous step (mm/s) to inches per step."""
    prev = [init] + valid[:-1]
    secs = np.array([(b - a).total_seconds() for a, b in zip(prev, valid)])
    return np.clip(rate, 0, None) * secs[None, None, :] * MM


def c2f(c): return c * 9 / 5 + 32
def ms2mph(v): return v * 2.23694


def ecmwf_ens():
    init, valid, a = dyn("ecmwf-ifs-ens-forecast-15-day-0-25-degree",
                         ["precipitation_surface", "temperature_2m", "categorical_precipitation_type_surface", "wind_gust_10m"])
    s = Series(init, valid, a["temperature_2m"].shape[0])
    pr = rate_to_in(a["precipitation_surface"], valid, init)
    pt = a["categorical_precipitation_type_surface"]
    frac_now = np.select([np.isin(pt, [5, 6]), pt == 7], [1.0, 0.5], 0.0)
    frac_now = np.where(pt == 0, np.nan, frac_now)  # no precipitation at that moment: use the other end
    frac_prev = np.concatenate([frac_now[:, :, :1], frac_now[:, :, :-1]], axis=2)
    frac = np.nan_to_num(np.nanmean(np.stack([frac_now, frac_prev]), axis=0), nan=0.0)
    s.v = {"pr": pr, "sn": pr * frac, "hi": c2f(a["temperature_2m"]), "lo": c2f(a["temperature_2m"]),
           "gu": ms2mph(a["wind_gust_10m"])}
    return s


def aifs(ds_id, member_dim):
    init, valid, a = dyn(ds_id, ["precipitation_surface", "temperature_2m", "temperature_850hpa", "temperature_925hpa"], member_dim)
    s = Series(init, valid, a["temperature_2m"].shape[0])
    pr = rate_to_in(a["precipitation_surface"], valid, init)
    f = snow_frac_temp(a["temperature_2m"], a["temperature_850hpa"], a["temperature_925hpa"])
    fp = np.concatenate([f[:, :, :1], f[:, :, :-1]], axis=2)
    s.v = {"pr": pr, "sn": pr * (f + fp) / 2, "hi": c2f(a["temperature_2m"]), "lo": c2f(a["temperature_2m"])}
    return s


def noaa(ds_id, member_dim):
    vs = ["precipitation_surface", "percent_frozen_precipitation_surface", "maximum_temperature_2m", "minimum_temperature_2m"]
    if member_dim: vs.append("wind_gust_surface")
    init, valid, a = dyn(ds_id, vs, member_dim)
    s = Series(init, valid, a["precipitation_surface"].shape[0])
    pr = rate_to_in(a["precipitation_surface"], valid, init)
    fz = np.clip(np.nan_to_num(a["percent_frozen_precipitation_surface"], nan=-1), 0, 100) / 100
    s.v = {"pr": pr, "sn": pr * fz, "hi": c2f(a["maximum_temperature_2m"]), "lo": c2f(a["minimum_temperature_2m"])}
    if member_dim: s.v["gu"] = ms2mph(a["wind_gust_surface"])
    return s


# ---------------------------------------------------------------- newest Euro ENS and GEFS runs
# dynamical.org's native Euro ENS and GEFS copies hold only the 00Z run. Their "virtual" copies read the agencies'
# own GRIB files for every run (Euro ENS 00Z and 12Z; GEFS 00Z, 06Z, 12Z and 18Z). When the newest complete run
# is newer than the native copy's, it is read from the virtual copy over the snow-map box, and the towns and the
# snow map both come from that one read (VCACHE).
V_EURO = "ecmwf-ifs-ens-forecast-15-day-0-25-degree-virtual"
V_GEFS = [("noaa-gefs-forecast-10-day-0-25-degree-virtual", 6, 240), ("noaa-gefs-forecast-16-day-0-5-degree-virtual", 246, 384)]
VCACHE = {}  # label -> (init, valid, snow10 box [member, step, lat, lon], lat, lon)


def _ts(x):
    import pandas as pd
    return pd.Timestamp(x).to_pydatetime().replace(tzinfo=UTC)


def v_complete(ds_id, var, lead_h, inits=None):
    """Newest init (of `inits` if given) whose step at lead_h has data at Greensboro, last member."""
    import dynamical_catalog as dc
    ds = dc.open(ds_id, chunks=None)
    lt = (ds.lead_time.values / np.timedelta64(1, "h")).astype(int).tolist()
    li = lt.index(lead_h)
    all_it = [_ts(t) for t in ds.init_time.values]
    for k in range(1, 6):
        it = all_it[-k]
        if inits is not None and it not in inits: continue
        x = ds[var].isel(init_time=len(all_it) - k, lead_time=li, ensemble_member=-1).sel(latitude=LATS[0], longitude=LONS[0], method="nearest").load()
        if not np.isnan(float(x.values)): return it
        log(ds_id, "init", f"{it:%Y-%m-%dT%H}", "not complete yet, trying the run before")
    return None


def v_newest(label):
    if label == "EURO": return v_complete(V_EURO, "total_precipitation_run_total_surface", 360)
    (a, _, la), (b, _, lb) = V_GEFS
    import dynamical_catalog as dc
    ok_a = {_ts(t) for t in dc.open(a, chunks=None).init_time.values[-6:]}
    t = v_complete(b, "total_precipitation_surface", lb, ok_a)
    return t if t and v_complete(a, "total_precipitation_surface", la, {t}) == t else None


def v_box(ds_id, varnames, init, h0, h1, step=None, pad=0.0):
    """Members x steps x lat x lon over the snow-map box (plus pad) for leads h0..h1 hours."""
    import dynamical_catalog as dc
    ds = dc.open(ds_id, chunks=None)
    it = [_ts(t) for t in ds.init_time.values].index(init)
    lt = (ds.lead_time.values / np.timedelta64(1, "h")).astype(int)
    li = [k for k, h in enumerate(lt) if h0 <= h <= h1 and (step is None or h % step == 0)]
    s_, n_, w_, e_ = MAP_BOX
    la = ds.latitude.values
    lat_sl = slice(n_ + pad, s_ - pad) if la[0] > la[-1] else slice(s_ - pad, n_ + pad)

    def one(v):
        x = ds[v].isel(init_time=it, lead_time=li).sel(latitude=lat_sl, longitude=slice(w_ - pad, e_ + pad))
        x = x.transpose("ensemble_member", "lead_time", "latitude", "longitude").load()
        return v, x
    with ThreadPoolExecutor(len(varnames)) as ex: got = dict(ex.map(one, varnames))
    x0 = got[varnames[0]]
    lat, lon = x0.latitude.values, x0.longitude.values
    arrs = {v: got[v].values.astype(np.float32) for v in varnames}
    if lat[0] > lat[-1]: lat = lat[::-1]; arrs = {v: a[:, :, ::-1, :] for v, a in arrs.items()}
    return [int(h) for h in lt[li]], arrs, lat, lon


def box_towns(a, lat, lon, nearest=False):
    """[member, step, lat, lon] -> [member, town, step], bilinear (nearest point for a category such as
    precipitation type); NaN if any corner is missing."""
    out = np.full((a.shape[0], NP, a.shape[1]), np.nan)
    for p in range(NP):
        W = weights(lat, lon, LATS[p], LONS[p])
        if nearest:
            i, j, _ = max(W, key=lambda w: w[2]); out[:, p, :] = a[:, :, i, j]
        else:
            out[:, p, :] = sum(w * a[:, :, i, j] for i, j, w in W)
    return out


def regrid(a, lat, lon, lat2, lon2):
    """Bilinear from one regular lat/lon grid to another (both ascending), over the last two axes."""
    def ax(src, dst):
        k = np.clip(np.searchsorted(src, dst) - 1, 0, len(src) - 2)
        w = np.clip((dst - src[k]) / (src[k + 1] - src[k]), 0, 1)
        return k, w
    ki, wi = ax(lat, lat2); kj, wj = ax(lon, lon2)
    a = a[..., ki, :] * (1 - wi)[:, None] + a[..., ki + 1, :] * wi[:, None]
    return a[..., kj] * (1 - wj) + a[..., kj + 1] * wj


def box_axes():
    s_, n_, w_, e_ = MAP_BOX
    return np.arange(s_, n_ + 1e-6, 0.25), np.arange(w_, e_ + 1e-6, 0.25)


def euro_frac(pt):
    """Snow share of each step from precipitation type at both ends (as in ecmwf_ens); axis 2 is steps."""
    f = np.select([np.isin(pt, [5, 6]), pt == 7], [1.0, 0.5], 0.0)
    f = np.where(pt == 0, np.nan, f)
    fp = np.concatenate([f[:, :, :1], f[:, :, :-1]], axis=2)
    with np.errstate(all="ignore"): return np.nan_to_num(np.nanmean(np.stack([f, fp]), axis=0), nan=0.0)


def euro_virtual(init):
    vs = ["total_precipitation_run_total_surface", "categorical_precipitation_type_surface",
          "maximum_temperature_2m", "minimum_temperature_2m", "wind_gust_10m"]
    lead, A, lat, lon = v_box(V_EURO, vs, init, 0, 360)
    tot = np.where(np.isnan(A[vs[0]]), np.nan, A[vs[0]])
    tot[:, 0] = np.nan_to_num(tot[:, 0])  # run total is zero at the start
    pr = np.clip(np.diff(tot, axis=1), 0, None) * MM  # inches per step, steps after the start
    keep = slice(1, None)
    valid = [init + dt.timedelta(hours=h) for h in lead[1:]]
    frac_t = euro_frac(box_towns(A[vs[1]][:, keep], lat, lon, nearest=True))
    pr_t = box_towns(pr, lat, lon)
    s = Series(init, valid, pr.shape[0])
    s.v = {"pr": pr_t, "sn": pr_t * frac_t, "hi": c2f(box_towns(A[vs[2]][:, keep], lat, lon)),
           "lo": c2f(box_towns(A[vs[3]][:, keep], lat, lon)), "gu": ms2mph(box_towns(A[vs[4]][:, keep], lat, lon))}
    pt = A[vs[1]][:, keep]  # member, step, lat, lon: move steps to axis 2 for euro_frac, then back
    frac_b = np.moveaxis(euro_frac(np.moveaxis(pt, 1, 2)), 2, 1)
    lat2, lon2 = box_axes()
    snow = regrid(np.nan_to_num(pr) * frac_b * 10, lat, lon, lat2, lon2)
    VCACHE["EURO"] = (init, valid, snow, lat2, lon2)
    return s


def gefs_virtual(init):
    vs = ["total_precipitation_surface", "percent_frozen_precipitation_surface",
          "maximum_temperature_2m", "minimum_temperature_2m", "wind_gust_surface"]
    lat2, lon2 = box_axes()
    parts = []
    for ds_id, h0, h1 in V_GEFS:
        lead, A, lat, lon = v_box(ds_id, vs, init, h0, h1, step=6, pad=0.75)
        parts.append((lead, A, lat, lon))
    valid, T, snow = [], {k: [] for k in ("pr", "sn", "hi", "lo", "gu")}, []
    for lead, A, lat, lon in parts:
        pr = np.clip(A[vs[0]], 0, None) * MM  # each 6-hourly step holds that 6-hour amount
        fz = np.clip(np.nan_to_num(A[vs[1]], nan=-1), 0, 100) / 100
        valid += [init + dt.timedelta(hours=h) for h in lead]
        pt = box_towns(pr, lat, lon)
        T["pr"].append(pt); T["sn"].append(pt * box_towns(fz, lat, lon))
        T["hi"].append(c2f(box_towns(A[vs[2]], lat, lon))); T["lo"].append(c2f(box_towns(A[vs[3]], lat, lon)))
        T["gu"].append(ms2mph(box_towns(A[vs[4]], lat, lon)))
        snow.append(regrid(np.nan_to_num(pr) * fz * 10, lat, lon, lat2, lon2))
    s = Series(init, valid, T["pr"][0].shape[0])
    s.v = {k: np.concatenate(v, axis=2) for k, v in T.items()}
    VCACHE["GFS"] = (init, valid, np.concatenate(snow, axis=1), lat2, lon2)
    return s


def newest(label, native):
    """The native 00Z copy, unless the virtual copy has a newer complete run."""
    try: t = v_newest(label)
    except Exception as e: log(label, "virtual check failed", repr(e)[:200]); t = None
    virt = euro_virtual if label == "EURO" else gefs_virtual
    if t and t.hour != 0:
        log(label, "using the newer", f"{t:%HZ %m/%d}", "run from the virtual copy")
        try: return virt(t)
        except Exception as e: log(label, "virtual read failed, using the native copy", repr(e)[:300])
    s = native()
    if t and s.init < t:
        log(label, "native copy is behind; using", f"{t:%HZ %m/%d}", "from the virtual copy")
        try: return virt(t)
        except Exception as e: log(label, "virtual read failed", repr(e)[:300])
    return s


# ---------------------------------------------------------------- cloud layers
# Only the virtual copies carry low, middle and high cloud. GFS and GEFS give 6-hour averages; the Euro and Euro AI
# give the cover at each hour, so their block is the average of its start and end.
_ECL = {"lo": "low_cloud_cover", "md": "medium_cloud_cover", "hi": "high_cloud_cover", "tt": "total_cloud_cover_atmosphere"}
_NCL = {"lo": "average_low_cloud_cover", "md": "average_medium_cloud_cover", "hi": "average_high_cloud_cover", "tt": "total_cloud_cover_atmosphere"}
CLOUD_SRC = {("ens", "EURO"): (V_EURO, _ECL, False), ("ens", "EURO AI"): ("ecmwf-aifs-ens-forecast-virtual", _ECL, False),
             ("ens", "GFS"): ("noaa-gefs-forecast-16-day-0-5-degree-virtual", _NCL, True),
             ("det", "EURO AI"): ("ecmwf-aifs-single-forecast-virtual", _ECL, False), ("det", "GFS"): ("noaa-gfs-forecast-virtual", _NCL, True)}


def clouds(key, init, d0):
    """Cloud cover in percent by layer: {layer: [member][town][6-hour block from d0]}, for the run at init."""
    import dynamical_catalog as dc, xarray as xr
    ds_id, names, is_avg = CLOUD_SRC[key]
    ds = dc.open(ds_id, chunks=None)
    it = [_ts(t) for t in ds.init_time.values].index(init)
    lt = (ds.lead_time.values / np.timedelta64(1, "h")).astype(int)
    end = (d0 + H6 * NB - init).total_seconds() / 3600
    li = [k for k, h in enumerate(lt) if h % 6 == 0 and h <= end]
    W = [weights(ds.latitude.values, ds.longitude.values, LATS[p], LONS[p]) for p in range(NP)]
    I = xr.DataArray([w[0] for ws in W for w in ws], dims="q"); J = xr.DataArray([w[1] for ws in W for w in ws], dims="q")
    wt = np.array([[w[2] for w in ws] for ws in W])
    mem = "ensemble_member" in ds.dims

    def one(lay):
        a = ds[names[lay]].isel(init_time=it, lead_time=li).isel(latitude=I, longitude=J).load()
        a = a.transpose(*(["ensemble_member"] if mem else []), "lead_time", "q").values
        if not mem: a = a[None]
        v = np.einsum("mlpc,pc->mpl", a.reshape(a.shape[0], a.shape[1], NP, 4), wt)  # NaN stays NaN
        at = {init + dt.timedelta(hours=int(lt[k])): v[:, :, j] for j, k in enumerate(li)}
        out = np.full((v.shape[0], NP, NB), np.nan)
        for k in range(NB):
            t0 = d0 + H6 * k; t1 = t0 + H6
            if t1 <= init or t1 not in at: continue
            b = at[t1]
            if not is_avg and t0 in at: b = np.where(np.isnan(at[t0]), b, (at[t0] + b) / 2)
            out[:, :, k] = np.clip(b, 0, 100)
        return lay, out
    with ThreadPoolExecutor(2) as ex: return dict(ex.map(one, names))


def cloud_city(a, p):
    """One town: the members' average cover by layer and block, plus the share of members mostly cloudy (70%+)
    and the share with low cloud over at least half the sky."""
    def ints(x): return [None if np.isnan(v) else int(round(float(v))) for v in x]
    out = {"n": int(a["tt"].shape[0])}
    for lay in ("lo", "md", "hi", "tt"): out[lay] = ints(np.array([np.nan if np.all(np.isnan(c)) else np.nanmean(c) for c in a[lay][:, p, :].T]))
    if out["n"] > 1:
        for k, lay, th in (("p_tt", "tt", 70), ("p_lo", "lo", 50)):
            out[k] = ints(np.array([np.nan if np.all(np.isnan(c)) else 100 * np.mean(c[~np.isnan(c)] >= th) for c in a[lay][:, p, :].T]))
    return out


# ---------------------------------------------------------------- Environment Canada
def grib_points(blob):
    """Each message's values at the towns (bilinear), by perturbation number."""
    import eccodes
    out = {}
    with tempfile.NamedTemporaryFile(suffix=".grib2") as f:
        f.write(blob); f.flush()
        with open(f.name, "rb") as fh:
            while True:
                h = eccodes.codes_grib_new_from_file(fh)
                if h is None: break
                try:
                    m = eccodes.codes_get(h, "perturbationNumber") if eccodes.codes_is_defined(h, "perturbationNumber") else 0
                    if not out.get("_w"):
                        ni, nj = eccodes.codes_get(h, "Ni"), eccodes.codes_get(h, "Nj")
                        la0, lo0 = eccodes.codes_get(h, "latitudeOfFirstGridPointInDegrees"), eccodes.codes_get(h, "longitudeOfFirstGridPointInDegrees")
                        la1 = eccodes.codes_get(h, "latitudeOfLastGridPointInDegrees")
                        di = eccodes.codes_get(h, "iDirectionIncrementInDegrees")
                        lat_axis = np.linspace(la0, la1, nj); lon_axis = lo0 + di * np.arange(ni)
                        out["_w"] = ([weights(lat_axis, lon_axis, LATS[p], LONS[p]) for p in range(NP)], ni)
                    W, ni = out["_w"]
                    vals = eccodes.codes_get_values(h)
                    out[m] = [sum(w * vals[i * ni + j] for i, j, w in W[p]) for p in range(NP)]
                finally:
                    eccodes.codes_release(h)
    out.pop("_w", None)
    return out


def eccc_latest(test_url):
    """Newest 00Z or 12Z run whose last file is posted."""
    now = dt.datetime.now(UTC)
    for back in range(0, 4):
        t = (now - dt.timedelta(hours=12 * back)).replace(minute=0, second=0, microsecond=0)
        t = t.replace(hour=0 if t.hour < 12 else 12)
        url = test_url(t)
        try:
            fetch(url, raw=True, tries=1, headers={"Range": "bytes=0-99"})
            return t
        except Exception:
            continue
    raise RuntimeError("no complete run found")


def eccc(kind):
    if kind == "GEPS":
        base = lambda t, h: f"https://dd.weather.gc.ca/{t:%Y%m%d}/WXO-DD/ensemble/geps/grib2/raw/{t:%H}/{h:03d}/"
        name = lambda t, h, v: f"CMC_geps-raw_{v}_latlon0p5x0p5_{t:%Y%m%d%H}_P{h:03d}_allmbrs.grib2"
        V = {"pr": "APCP_SFC_0", "sn": "ASNOW_SFC_0", "hi": "TMAX_TGL_2m", "lo": "TMIN_TGL_2m"}
        last = 384
    else:
        base = lambda t, h: f"https://dd.weather.gc.ca/{t:%Y%m%d}/WXO-DD/model_gdps/15km/{t:%H}/{h:03d}/"
        name = lambda t, h, v: f"{t:%Y%m%dT%H}Z_MSC_GDPS_{v}_LatLon0.15_PT{h:03d}H.grib2"
        V = {"pr": "Precip-Accum_Sfc", "sn": "Snow-Accum_Sfc", "hi": "AirTemp-Max_AGL-2m", "lo": "AirTemp-Min_AGL-2m"}
        last = 240
    today_ok = True
    try:
        init = eccc_latest(lambda t: base(t, last) + name(t, last, V["pr"]))
    except RuntimeError:
        # some days the dated folders lag: the 'today' folder holds the same files
        today_ok = False
        b2 = lambda t, h: base(t, h).replace(f"{t:%Y%m%d}/WXO-DD/", "today/")
        init = eccc_latest(lambda t: b2(t, last) + name(t, last, V["pr"]))
        base = b2
    hours = list(range(6, min(last, 366) + 1, 6))

    def get(args):
        h, k = args
        try: return h, k, grib_points(fetch(base(init, h) + name(init, h, V[k]), raw=True, tries=3))
        except Exception as e: log(kind, h, k, e); return h, k, None
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(get, [(h, k) for h in hours for k in V]))
    mem = sorted({m for *_, d in res if d for m in d})
    arr = {k: np.full((len(mem), NP, len(hours)), np.nan) for k in V}
    hi_ = {h: i for i, h in enumerate(hours)}
    for h, k, d in res:
        if not d: continue
        for mi, m in enumerate(mem):
            if m in d: arr[k][mi, :, hi_[h]] = d[m]
    valid = [init + dt.timedelta(hours=h) for h in hours]
    s = Series(init, valid, len(mem))
    acc = lambda a: np.diff(np.concatenate([np.zeros(a.shape[:2] + (1,)), a], axis=2), axis=2)  # from run totals to steps
    s.v = {"pr": np.clip(acc(arr["pr"]), 0, None) * MM, "sn": np.clip(acc(arr["sn"]), 0, None) * MM,
           "hi": c2f(arr["hi"] - 273.15), "lo": c2f(arr["lo"] - 273.15)}
    return s


# ---------------------------------------------------------------- NWS and NBM (their own days)
def nws(d0):
    """NWS gridpoint forecast for each town: daily QPF, snow, high, low, max gust."""
    out = []
    for c in CITIES:
        try:
            g = fetch(fetch(f"https://api.weather.gov/points/{c[1]},{c[2]}")["properties"]["forecastGridData"])["properties"]
            rain, snow, gu = [0.0] * DAYS, [0.0] * DAYS, [None] * DAYS
            hi, lo, seen = [None] * DAYS, [None] * DAYS, [False] * DAYS

            def spans(key):
                for e in g.get(key, {}).get("values", []):
                    a, dur = e["validTime"].split("/")
                    a = dt.datetime.fromisoformat(a)
                    hrs = 0; num = ""
                    for ch in dur.replace("P", "").replace("T", ""):
                        if ch.isdigit(): num += ch
                        else: hrs += int(num) * (24 if ch == "D" else 1 if ch == "H" else 0); num = ""
                    yield a, a + dt.timedelta(hours=hrs), e["value"]
            for key, arr, f in (("quantitativePrecipitation", rain, MM), ("snowfallAmount", snow, MM)):
                for a, b, v in spans(key):
                    if v is None: continue
                    tot = (b - a).total_seconds()
                    for i in range(DAYS):
                        s0 = d0 + dt.timedelta(days=i); s1 = s0 + dt.timedelta(days=1)
                        ov = (min(b, s1) - max(a, s0)).total_seconds()
                        if ov > 0: arr[i] += v * f * ov / tot; seen[i] = True
            for key, arr, pick in (("maxTemperature", hi, max), ("minTemperature", lo, min)):
                for a, b, v in spans(key):
                    i = math.floor(((a + (b - a) / 2) - d0) / dt.timedelta(days=1))
                    if 0 <= i < DAYS and v is not None: arr[i] = round(c2f(v))
            for a, b, v in spans("windGust"):
                i = math.floor((a - d0) / dt.timedelta(days=1))
                if 0 <= i < DAYS and v is not None:
                    mph = v * 0.621371; gu[i] = round(max(gu[i] or 0, mph))
            sk, sw = [0.0] * NB, [0.0] * NB  # sky cover, averaged over each 6-hour block
            for a, b, v in spans("skyCover"):
                if v is None: continue
                for k in range(max(0, int((a - d0) / H6)), NB):
                    t0 = d0 + H6 * k
                    if t0 >= b: break
                    ov = (min(b, t0 + H6) - max(a, t0)).total_seconds()
                    if ov > 0: sk[k] += v * ov; sw[k] += ov
            sky = [round(x / w) if w else None for x, w in zip(sk, sw)]
            last = max([i for i in range(DAYS) if seen[i]] or [-1])
            cut = lambda arr: [r2(v) if i <= last else None for i, v in enumerate(arr)]
            out.append({"rain": cut(rain), "snow": cut(snow), "hi": hi, "lo": lo, "gu": gu, "sky": sky, "upd": g.get("updateTime")})
        except Exception as e:
            log("nws", c[0], e); out.append(None)
    return out


def nbm(d0):
    """NBM text (NBS for the first days, NBE beyond) from the Iowa Environmental Mesonet.
    Precip and snow are its 24-hour amounts ending 12Z (7 AM to 7 AM); high is the 00Z max, low the 12Z min."""
    out, run = [], None
    for c in CITIES:
        try:
            rows = {}
            for model in ("NBE", "NBS"):  # NBS last, so it wins where both have the hour
                for r in fetch(f"https://mesonet.agron.iastate.edu/api/1/mos.json?station={c[5]}&model={model}")["data"]:
                    t = dt.datetime.fromisoformat(r["ftime_utc"][:19]).replace(tzinfo=UTC)
                    rows.setdefault(t, {}).update({k: v for k, v in r.items() if v not in (None, "")})
                    run = run or dt.datetime.fromisoformat(r["runtime_utc"][:19]).replace(tzinfo=UTC)
            rain, snow, hi, lo = [None] * DAYS, [None] * DAYS, [None] * DAYS, [None] * DAYS
            day0 = d0.astimezone(TZ).date()
            num = lambda x: float(x) if x not in (None, "") else None
            for t, r in rows.items():
                d = (t - dt.timedelta(hours=12)).date() - day0  # 12Z amounts cover the day before 7 AM
                if t.hour == 12:
                    i = (t.date() - dt.timedelta(days=1) - day0).days
                    if 0 <= i < DAYS:
                        q = num(r.get("q24")); s_ = num(r.get("s24"))
                        if q is not None: rain[i] = round(q / 100, 2)
                        if s_ is not None: snow[i] = round(s_ / 10, 1)
                    j = (t.date() - day0).days
                    if 0 <= j < DAYS and num(r.get("txn")) is not None: lo[j] = round(num(r["txn"]))
                if t.hour == 0:
                    j = (t.date() - dt.timedelta(days=1) - day0).days
                    if 0 <= j < DAYS and num(r.get("txn")) is not None: hi[j] = round(num(r["txn"]))
            out.append({"rain": rain, "snow": snow, "hi": hi, "lo": lo})
        except Exception as e:
            log("nbm", c[0], e); out.append(None)
    return out, run


# ---------------------------------------------------------------- summaries in the page's shape
def pct(vals, th): return round(100 * sum(v >= th - 1e-9 for v in vals) / len(vals)) if vals else None
def q(vals, p):
    s = sorted(vals); return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]
def qs(vals, ps=(.1, .25, .5, .75, .9)): return [round(q(vals, p), 2) for p in ps] if vals else None


def ens_block(pr, sn, tx, tn, dates):
    """pr, sn: member x day inches (sn already 10:1); tx, tn: member x day F (None allowed)."""
    n = len(pr)
    ptot, stot = [sum(r) for r in pr], [sum(r) for r in sn]
    rng = lambda t: {"low": r2(q(t, .1)), "mid": r2(st.median(t)), "high": r2(q(t, .9)), "max": r2(max(t)), "mean": r2(st.mean(t))}
    out = {"members": n,
           "rain_odds": {str(t): pct(ptot, t) for t in RAIN_TH}, "snow_odds": {str(t): pct(stot, t) for t in SNOW_TH},
           "rain_range": rng(ptot), "snow_range": rng(stot),
           "rain_totals": sorted(r2(v) for v in ptot), "snow_totals": sorted(r2(v) for v in stot),
           "rain_m": [[r2(v) for v in row] for row in pr], "snow_m": [[r2(v) for v in row] for row in sn],
           "hi_m": [[None if v is None else round(v) for v in row] for row in tx],
           "lo_m": [[None if v is None else round(v) for v in row] for row in tn], "days": []}
    cum = [0.0] * n
    for i, t in enumerate(dates):
        cum = [cum[k] + pr[k][i] for k in range(n)]
        d = {"date": t, "p_rain": round(100 * sum(r[i] >= 0.1 for r in pr) / n), "rain_mean": r2(st.mean(r[i] for r in pr)),
             "rain_max": r2(max(r[i] for r in pr)), "rain_cum": qs(cum),
             "p_snow": round(100 * sum(r[i] >= 0.1 for r in sn) / n), "snow_mean": r2(st.mean(r[i] for r in sn)),
             "snow_max": r2(max(r[i] for r in sn))}
        hi = [r[i] for r in tx if r[i] is not None]; lo = [r[i] for r in tn if r[i] is not None]
        if hi:
            d.update(hi_mid=round(st.median(hi)), hi_low=round(q(hi, .1)), hi_high=round(q(hi, .9)), hi_q=qs(hi),
                     p_hi_le32=round(100 * sum(v <= 32 for v in hi) / len(hi)))
        if lo:
            d.update(lo_mid=round(st.median(lo)), lo_low=round(q(lo, .1)), lo_high=round(q(lo, .9)), lo_q=qs(lo),
                     p_lo_le32=round(100 * sum(v <= 32 for v in lo) / len(lo)), p_lo_le20=round(100 * sum(v <= 20 for v in lo) / len(lo)))
        out["days"].append(d)
    return out


def det_block(rain, snow, hi, lo, gu=None):
    have = [i for i in range(DAYS) if rain[i] is not None]
    if not have: return None
    out = {"through": None, "days_avail": len(have),
           "rain_total": r2(sum(rain[i] for i in have)), "snow_total": r2(sum((snow[i] or 0) for i in have)),
           "rain": [r2(v) for v in rain], "snow": [r2(v) for v in snow],
           "hi": [None if v is None else round(v) for v in hi], "lo": [None if v is None else round(v) for v in lo]}
    if gu: out["gu"] = gu
    out["_last"] = have[-1]
    return out


def lst(a): return [None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v) for v in a]


# ---------------------------------------------------------------- snow map (North Carolina and Virginia)
MAP_BOX = (33.5, 39.75, -84.5, -75.0)  # south, north, west, east
MAP_MODELS = [("EURO", "ecmwf-ifs-ens-forecast-15-day-0-25-degree"), ("GFS", "noaa-gefs-forecast-35-day")]


def snow_map_model(label, ds_id, d0):
    """Each member's running 10:1 snow total at the end of each day (1 AM to 1 AM EST), on the model grid,
    in tenths of an inch (0-255). Returns (meta, bytes)."""
    import dynamical_catalog as dc, pandas as pd
    if label in VCACHE:  # the towns came from a newer run in the virtual copy: map the same run
        init, valid, snow, lat, lon = VCACHE[label]
        return map_pack(init, valid, snow, lat, lon, d0)
    s_, n_, w_, e_ = MAP_BOX
    ds = dc.open(ds_id, chunks=None)
    la = ds.latitude.values
    lat_sl = slice(n_, s_) if la[0] > la[-1] else slice(s_, n_)
    vs = ["precipitation_surface"] + (["categorical_precipitation_type_surface"] if label == "EURO" else ["percent_frozen_precipitation_surface"])
    for back in (1, 2, 3):
        x = ds[vs].isel(init_time=-back).sel(latitude=lat_sl, longitude=slice(w_, e_))
        lead_h = pd.to_timedelta(x.lead_time.values).total_seconds() / 3600
        keep = np.where(lead_h <= 24 * (DAYS + 1) + 6)[0]
        x = x.isel(lead_time=keep).load(); lead_h = lead_h[keep]
        pr = x["precipitation_surface"].transpose("ensemble_member", "lead_time", "latitude", "longitude").values
        okl = [k for k in range(len(lead_h)) if not np.all(np.isnan(pr[:, k]))]
        if okl and lead_h[okl[-1]] >= min(lead_h[-1], 360) - 12: break
    init = pd.Timestamp(ds.init_time.values[-back]).to_pydatetime().replace(tzinfo=UTC)
    valid = [init + dt.timedelta(hours=float(h)) for h in lead_h]
    prev = [init] + valid[:-1]
    secs = np.array([(b - a).total_seconds() for a, b in zip(prev, valid)])
    amt = np.clip(np.nan_to_num(pr), 0, None) * secs[None, :, None, None] * MM
    if label == "EURO":
        pt = x["categorical_precipitation_type_surface"].transpose("ensemble_member", "lead_time", "latitude", "longitude").values
        f = np.select([np.isin(pt, [5, 6]), pt == 7], [1.0, 0.5], 0.0); f = np.where(pt == 0, np.nan, f)
        fp = np.concatenate([f[:, :1], f[:, :-1]], axis=1)
        with np.errstate(all="ignore"): frac = np.nan_to_num(np.nanmean(np.stack([f, fp]), axis=0))
    else:
        fz = x["percent_frozen_precipitation_surface"].transpose("ensemble_member", "lead_time", "latitude", "longitude").values
        frac = np.clip(np.nan_to_num(fz, nan=-1), 0, 100) / 100
    snow = amt * frac * 10
    lat = x.latitude.values; lon = x.longitude.values
    if lat[0] > lat[-1]: snow = snow[:, :, ::-1, :]; lat = lat[::-1]
    return map_pack(init, valid, snow, lat, lon, d0)


def map_pack(init, valid, snow, lat, lon, d0):
    """snow: member x step x lat x lon, 10:1 inches per step, lat ascending."""
    prev = [init] + valid[:-1]
    day = np.zeros((snow.shape[0], DAYS) + snow.shape[2:])
    for k, (a, b) in enumerate(zip(prev, valid)):
        i = math.ceil((b - d0) / dt.timedelta(days=1)) - 1
        if 0 <= i < DAYS and b > d0: day[:, i] += snow[:, k]
    cum = np.cumsum(day, axis=1)
    q = np.clip(np.round(cum * 10), 0, 255).astype(np.uint8)  # member, day, lat, lon
    meta = {"members": int(q.shape[0]), "run": fmt_run(init), "init": init.isoformat(timespec="minutes"),
            "lat0": float(lat[0]), "lon0": float(lon[0]), "dlat": float(lat[1] - lat[0]), "dlon": float(lon[1] - lon[0]),
            "nlat": int(len(lat)), "nlon": int(len(lon))}
    return meta, q.tobytes()


def snow_map(d0, outdir, cid):
    """One binary file per refresh: for each model, member x day x lat x lon running snow in tenths (uint8)."""
    meta = {"box": MAP_BOX, "days": DAYS, "units": "tenths of an inch, running total at the end of each day", "models": {}}
    blob = b""
    for label, ds_id in MAP_MODELS:
        try:
            m, b = snow_map_model(label, ds_id, d0)
            m["offset"] = len(blob); blob += b; meta["models"][label] = m
        except Exception as e:
            log("snow map", label, repr(e)[:300])
    if not meta["models"]: return None
    os.makedirs(f"{outdir}/snowmap", exist_ok=True)
    meta["file"] = f"snowmap/{cid}.json"  # base64 of the bytes: the page host serves .json
    import base64
    with open(f"{outdir}/{meta['file']}", "w") as f: json.dump({"b64": base64.b64encode(blob).decode()}, f)
    return meta


# ---------------------------------------------------------------- climatology (ACIS)
def num(v):
    if v in (None, "M", "", "S"): return None if v != "S" else 0.0
    if v == "T": return 0.001
    try: return float(v.rstrip("AS"))
    except ValueError: return None


def climo(sid, dates, snow_sid=None):
    if snow_sid:
        out = climo(sid, dates); sn = climo(snow_sid, dates)
        for k in ("normal_snow_total", "years_snow", "snow_odds", "snow_totals", "snow_range"): out[k] = sn.get(k)
        for a, b in zip(out["normals"], sn["normals"]): a["snow"] = b["snow"]
        sy = {y["y"]: y["s"] for y in sn["years"]}
        for y in out["years"]: y["s"] = sy.get(y["y"], [None] * len(y["s"]))
        out["snow_station"] = sn["station"]
        return out
    out = {"sid": sid}
    d0, d1 = dates[0], dates[-1]
    nd = fetch("https://data.rcc-acis.org/StnData", {"sid": sid, "sdate": d0, "edate": d1, "meta": "name",
               "elems": [{"name": e, "normal": "1"} for e in ("maxt", "mint", "pcpn", "snow")]})
    out["station"] = nd.get("meta", {}).get("name", sid).title()
    rows = nd.get("data", [])
    out["normals"] = [{"date": r[0], "hi": num(r[1]), "lo": num(r[2]), "pcpn": num(r[3]), "snow": num(r[4])} for r in rows]
    nn = lambda k: [x[k] for x in out["normals"] if x[k] is not None]
    out["normal_rain_total"] = r2(sum(nn("pcpn"))) if nn("pcpn") else None
    out["normal_snow_total"] = r2(sum(nn("snow"))) if len(nn("snow")) == len(rows) else None
    hist = fetch("https://data.rcc-acis.org/StnData", {"sid": sid, "sdate": "1990-11-01", "edate": "2021-02-28",
                 "elems": [{"name": "pcpn"}, {"name": "snow"}]})
    byday = {r[0]: (num(r[1]), num(r[2])) for r in hist.get("data", [])}
    s0 = dt.date.fromisoformat(d0); n = len(dates)
    ptot, stot, years = [], [], []
    for yr in range(1991, 2021):
        try: start = s0.replace(year=yr)
        except ValueError: start = s0.replace(year=yr, day=28)
        vals = [byday.get((start + dt.timedelta(days=k)).isoformat()) for k in range(n)]
        years.append({"y": yr, "p": [None if not v or v[0] is None else round(v[0], 3) for v in vals],
                      "s": [None if not v or v[1] is None else round(v[1], 3) for v in vals]})
        pv = [v[0] for v in vals if v and v[0] is not None]; sv = [v[1] for v in vals if v and v[1] is not None]
        if len(pv) >= n - 2: ptot.append(sum(pv))
        if len(sv) >= n - 2: stot.append(sum(sv))
    out["years"] = years
    out["years_rain"], out["years_snow"] = len(ptot), len(stot)
    out["rain_odds"] = {str(t): pct(ptot, t) for t in RAIN_TH} if len(ptot) >= 18 else None
    out["snow_odds"] = {str(t): pct(stot, t) for t in SNOW_TH} if len(stot) >= 18 else None
    out["rain_totals"] = sorted(r2(v) for v in ptot) if len(ptot) >= 18 else None
    out["snow_totals"] = sorted(r2(v) for v in stot) if len(stot) >= 18 else None
    for k, t in (("rain_range", out["rain_totals"]), ("snow_range", out["snow_totals"])):
        if t: out[k] = {"low": r2(q(t, .1)), "mid": r2(st.median(t)), "high": r2(q(t, .9)), "max": r2(max(t))}
    return out


def archive(data, outdir, prev_index):
    now = dt.datetime.fromisoformat(data["updated_iso"])
    cid = f"{now:%Y-%m-%d}-{'am' if now.hour < 12 else 'pm'}"
    label = f"{now:%a %b %-d} · {'overnight' if now.hour < 12 else 'midday'} runs"
    os.makedirs(f"{outdir}/runs", exist_ok=True)
    with open(f"{outdir}/runs/{cid}.json", "w") as f: json.dump(data, f, separators=(",", ":"))
    idx = []
    if prev_index and os.path.exists(prev_index):
        try: idx = json.load(open(prev_index)).get("cycles", [])
        except Exception: idx = []
    idx = [c for c in idx if c.get("id") != cid] + [{"id": cid, "label": label, "updated": data["updated"]}]
    idx.sort(key=lambda c: c["id"])
    drop = idx[:-KEEP_CYCLES]; idx = idx[-KEEP_CYCLES:]
    with open(f"{outdir}/runs.json", "w") as f: json.dump({"cycles": idx}, f, separators=(",", ":"))
    return cid, [f"runs/{c['id']}.json" for c in drop] + [f"snowmap/{c['id']}.json" for c in drop]


# ---------------------------------------------------------------- main
def main(outdir, prev_index=None):
    now = dt.datetime.now(TZ)
    day0 = now.date()
    d0 = dt.datetime(day0.year, day0.month, day0.day, 6, tzinfo=UTC)  # 1 AM EST
    dates = [(day0 + dt.timedelta(days=i)).isoformat() for i in range(DAYS)]
    data = {"updated": now.strftime("%a %b %-d, %-I:%M %p ET"), "updated_iso": now.isoformat(timespec="minutes"),
            "models": ENS_MODELS, "det_models": DET_MODELS, "wind_models": WIND_MODELS, "cloud_models": CLOUD_MODELS, "internal": INTERNAL,
            "snow_thresholds": SNOW_TH, "rain_thresholds": RAIN_TH, "dates": dates, "day_start": "1 AM EST",
            "cities": [], "missing": [], "runs": {"ens": {}, "det": {}}}
    jobs = {("ens", "EURO"): lambda: newest("EURO", ecmwf_ens), ("ens", "EURO AI"): lambda: aifs("ecmwf-aifs-ens-forecast", True),
            ("ens", "GFS"): lambda: newest("GFS", lambda: noaa("noaa-gefs-forecast-35-day", True)), ("ens", "CANADIAN"): lambda: eccc("GEPS"),
            ("det", "EURO AI"): lambda: aifs("ecmwf-aifs-single-forecast", False),
            ("det", "GFS"): lambda: noaa("noaa-gfs-forecast", False), ("det", "CANADIAN"): lambda: eccc("GDPS"),
            ("txt", "NWS"): lambda: nws(d0), ("txt", "NBM"): lambda: nbm(d0)}
    res = {}
    cl = {}

    def run_cloud(k):
        s = res.get(k)
        if s is None: return
        for i in range(2):
            t = time.time()
            try: cl[k] = clouds(k, s.init, d0); log("got clouds", k, round(time.time() - t), "s"); return
            except Exception as e: log("clouds failed", k, repr(e)[:300])
        data["missing"].append(f"{k[1]} {'ensemble' if k[0] == 'ens' else 'run'} clouds")

    def run(k):
        t = time.time()
        try: res[k] = jobs[k](); log("got", k, round(time.time() - t), "s")
        except Exception as e:
            log("missing", k, repr(e)[:300]); data["missing"].append(f"{k[1]} {'ensemble' if k[0] == 'ens' else 'run'}")
        if k in CLOUD_SRC: run_cloud(k)  # its cloud layers, from the same run
    with ThreadPoolExecutor(6) as ex: list(ex.map(run, list(jobs)))

    ens = {k[1]: v for k, v in res.items() if k[0] == "ens"}
    blocks = {m: s.blocks(d0) for m, s in ens.items()}
    dets = {k[1]: v for k, v in res.items() if k[0] == "det"}
    if "EURO" in ens:  # the single Euro is the ensemble's control run (member 0)
        c = Series(ens["EURO"].init, ens["EURO"].valid, 1); c.v = {k: v[:1] for k, v in ens["EURO"].v.items()}; dets["EURO"] = c
    dblocks = {m: s.blocks(d0) for m, s in dets.items()}
    for m, s in ens.items(): data["runs"]["ens"][m] = {"init": s.init.isoformat(timespec="minutes"), "label": fmt_run(s.init)}
    for m, s in dets.items():
        lab = fmt_run(s.init) + (" (Euro ENS control)" if m == "EURO" else "")
        data["runs"]["det"][m] = {"init": s.init.isoformat(timespec="minutes"), "label": lab}
    if ("ens", "EURO") in cl: cl[("det", "EURO")] = {k: v[:1] for k, v in cl[("ens", "EURO")].items()}
    nws_d = res.get(("txt", "NWS")); nbm_d = res.get(("txt", "NBM"))
    if nbm_d and nbm_d[1]: data["runs"]["det"]["NBM"] = {"init": nbm_d[1].isoformat(timespec="minutes"), "label": fmt_run(nbm_d[1]) + ", 7 AM–7 AM days"}
    if nws_d and nws_d[0] and nws_d[0].get("upd"):
        u = dt.datetime.fromisoformat(nws_d[0]["upd"]).astimezone(TZ)
        data["runs"]["det"]["NWS"] = {"init": u.isoformat(timespec="minutes"), "label": f"Issued {u:%-I:%M %p %a}"}

    for p, city in enumerate(CITIES):
        c = {"name": city[0], "lat": city[1], "lon": city[2], "models": {}, "det": {}, "wind": {}, "clouds": {"ens": {}, "det": {}}}
        for (kind, m), a in cl.items(): c["clouds"][kind][m] = cloud_city(a, p)
        if nws_d and nws_d[p]: c["clouds"]["nws"] = nws_d[p]["sky"]
        for m, b in blocks.items():
            need = lambda i: 1 if i == 0 else 3
            D = {k: np.stack([daily(b, k, i, need(i)) for i in range(DAYS)], axis=2)[:, p, :] for k in ("pr", "sn", "hi", "lo")}
            if np.all(np.isnan(D["pr"])): continue
            pr = np.nan_to_num(D["pr"]).tolist(); sn = (np.nan_to_num(D["sn"]) * 10).tolist()
            c["models"][m] = ens_block(pr, sn, [lst(r) for r in D["hi"]], [lst(r) for r in D["lo"]], dates)
            if m in WIND_MODELS and "gu" in b:
                g = b["gu"][:, p, :]
                c["wind"][m] = [[None if math.isnan(v) else round(v) for v in row] for row in g]
        for m, b in dblocks.items():
            D = {k: lst(np.array([daily(b, k, i, 1 if i == 0 else 3)[0, p] for i in range(DAYS)])) for k in ("pr", "sn", "hi", "lo")}
            blk = det_block(D["pr"], [None if v is None else v * 10 for v in D["sn"]], D["hi"], D["lo"])
            if blk: c["det"][m] = blk
        if nws_d and nws_d[p]:
            x = nws_d[p]; blk = det_block(x["rain"], x["snow"], x["hi"], x["lo"], x["gu"])
            if blk: c["det"]["NWS"] = blk
        if nbm_d and nbm_d[0][p]:
            x = nbm_d[0][p]; blk = det_block(x["rain"], x["snow"], x["hi"], x["lo"])
            if blk: c["det"]["NBM"] = blk
        for blk in c["det"].values(): blk["through"] = dates[blk.pop("_last")]
        data["cities"].append(c)

    # member grid for Greensboro: 6-hour steps from each ensemble's own start, with its single run beside it
    g = {"city": CITIES[0][0], "step_hours": 6, "ratio": 10, "models": {}}
    for m, s in ens.items():
        b = s.blocks(s.init)
        pr, sn = b["pr"][:, 0, :], b["sn"][:, 0, :] * 10
        have = [k for k in range(NB) if not np.all(np.isnan(pr[:, k]))]
        if not have: continue
        steps = have[-1] + 1
        rnd = lambda a: [[0 if math.isnan(v) else (round(v, 2) or 0) for v in row[:steps]] for row in a]
        e = {"init": s.init.isoformat(timespec="minutes"), "run": fmt_run(s.init), "m": rnd(sn), "p": rnd(pr)}
        if m in dets:
            bd = dets[m].blocks(s.init)
            cut = lambda a: [None if math.isnan(v) else (round(v, 2) or 0) for v in a[:steps]]
            e["dm"], e["dp"] = cut(bd["sn"][0, 0, :] * 10), cut(bd["pr"][0, 0, :])
        g["models"][m] = e
    data["grid"] = g if g["models"] else None

    for c, city in zip(data["cities"], CITIES):
        try: c["climo"] = climo(city[3], dates, city[4])
        except Exception as e: c["climo"] = None; data["missing"].append(f"climatology ({c['name']})"); log("climo", c["name"], e)

    if not any(c["models"] for c in data["cities"]):
        print("FAILED: no ensemble data came back:", data["missing"]); sys.exit(2)
    os.makedirs(outdir, exist_ok=True)
    cid0 = f"{now:%Y-%m-%d}-{'am' if now.hour < 12 else 'pm'}"
    t = time.time()
    data["snowmap"] = None  # snow map taken off the page at Tim's request, Dec 26, 2026; snow_map() is kept in case he wants it back
    with open(f"{outdir}/data.json", "w") as f: json.dump(data, f, separators=(",", ":"), allow_nan=False)
    cid, drop = archive(data, outdir, prev_index)
    print("ARCHIVED:", f"runs/{cid}.json", "SNOWMAP:", (data.get("snowmap") or {}).get("file"), "REMOVE:", json.dumps(drop))
    g = data["cities"][0]
    print(json.dumps({k: {"snow_any": v["snow_odds"]["0.1"], "rain_mid": v["rain_range"]["mid"], "n": v["members"]} for k, v in g["models"].items()}),
          "det:", {k: v["rain_total"] for k, v in g["det"].items()}, "runs:", {k: v["label"] for k, v in data["runs"]["ens"].items()},
          "missing:", data["missing"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".", sys.argv[2] if len(sys.argv) > 2 else None)
