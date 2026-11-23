import openpyxl
import pandas as pd
import numpy as np
import warnings
from tslearn.barycenters import dtw_barycenter_averaging
from tslearn.metrics import dtw_path_from_metric
import os
import ast
import re
import shutil
from pathlib import Path
project_dir = Path(__file__).resolve().parent.parent.parent
'''
Uses dynamic time warping (DTW) to generate a consensus SMP and Scope profile for each pit.
'''

######################################################
def clean_pit_id(val: str) -> str:
    """Extracts base SITE_YYYYMMDD by stripping scope/smp suffixes and extensions."""
    s = str(val).strip()
    s = re.sub(
        r"([._]smp|[._]scope)?(\.csv)?$", "", s, flags=re.IGNORECASE
    )
    return s.strip()  # the suffix can leave a trailing space behind

def parse_paths(val):
    '''
    Parses profile paths from all_profiles.csv
    '''
    if pd.isna(val) or not isinstance(val, str) or val.strip() in ['', 'nan', '[]']:
        return []

    valid_paths = []

    for p in val.split(','):
        path_str = p.strip()

        if not path_str or path_str.lower in ('nan', 'none', ''): continue
        if os.path.exists(os.path.join(project_dir, path_str)):
            valid_paths.append(path_str)
        else:
            print(f'File not found: {path_str}')
    return valid_paths
######################################################
# pull out depth and force columns from each penetrometer type
def smp_head(path_in):
    '''
    Reads in raw force/distance SMP profile
    :param path_in: path to raw force profile
    :return: .csv of force depth
    '''
    try:
        prof_raw = pd.read_csv(path_in, low_memory=False, skiprows=0, usecols=[1, 2])
        prof_raw.columns = ['depth', 'force']
    except pd.errors.ParserError:
        prof_raw = pd.read_csv(path_in, low_memory=False)
        prof_raw.columns = ['depth', 'force']
    return prof_raw
def scope_head(path_in):
    df = pd.read_csv(path_in, skiprows=1, usecols=[0, 1])
    idx_init = df[df.iloc[:, 0] == 'depth (mm)'].index[0]
    scope_prof = df.iloc[idx_init + 1:].reset_index(drop=True).astype(float)
    scope_prof.columns = ['depth', 'force']
    # convert from kPa to N
    scope_prof['force'] *= 1000 * 0.0000554
    return scope_prof
######################################################
SMP_DEPTH_COL = 'distance [mm]'
SMP_FORCE_COL = 'force_median [N]'


def smp_derivatives_head(path_in):
    '''
    Reads an SMP *_derivatives.csv export
    :param path_in: path to the derivatives file
    :return: df with 'depth', 'force' and one column per derived parameter
             (L2012_*, CR2020_*, ...), named as in the file
    '''
    df = pd.read_csv(path_in, low_memory=False)
    df = df.loc[:, ~df.columns.str.startswith('Unnamed')]  # drop the saved index column
    df = df.rename(columns={SMP_DEPTH_COL: 'depth', SMP_FORCE_COL: 'force'})
    return df.apply(pd.to_numeric, errors='coerce')
######################################################
def prep_prof(paths, penetrometer, step_mm=1.0):
    '''Reads in all profiles at a pit, then returns an array of profiles and common depth vector
        Essentially resamples all the profiles with common depth values before DTW
    '''
    raw_dfs = []
    # read in profiles
    for path in paths:
        if not os.path.exists(os.path.join(project_dir, path)):
            print(f' skip path')

        try:
            if penetrometer == 'smp':
                df = smp_head(os.path.join(project_dir, path))
            elif penetrometer == 'scope':
                df = scope_head(os.path.join(project_dir, path))
            #elif penetrometer == 'ram':
            #    df = ram_head(pd.read_csv(path))

            if df is not None and not df.empty:
                df = df.sort_values('depth').drop_duplicates(subset=['depth'])
                raw_dfs.append(df)
        except Exception as e:
            print(f"Error reading {path}: {e}")



    # determine global max/min depth for all profiles
    min_depth = max(df['depth'].min() for df in raw_dfs)
    max_depth = min(df['depth'].max() for df in raw_dfs)

    # create common depth axis to map profiles to
    common_depths = np.arange(min_depth, max_depth, step_mm)

    resampled_forces = []
    for df in raw_dfs:
        forces_interp = np.interp(common_depths, df['depth'].values, df['force'].values)
        resampled_forces.append(forces_interp)

    formatted_profiles = np.array(resampled_forces)[..., np.newaxis]

    return formatted_profiles, common_depths
######################################################
def dba_absolute_distance(X, max_iter=30, tol=1e-5,
                          itakura_max_slope=2):
    '''
    Uses absolute distance (cityblock) to calculate distance between profiles
    :param X: 3D numpy array w/ shape (n_profiles, length, 1)
    :param max_iter: total number of iterations (might remove)
    :param tol: cost improvement threshold (might remove)
    :param sakoe_chiba_radius:
    :return: 1D numpy array of consensus force values
    '''

    n_series, length, _ = X.shape

    # generate initial consensus profile (i.e. mean of all profiles)
    barycenter = np.median(X, axis=0)
    prev_cost = np.inf

    constraint_kwargs = {}
    if itakura_max_slope is not None and itakura_max_slope > 0:
        constraint_kwargs = {
            'global_constraint': 'itakura',
            'itakura_max_slope': int(itakura_max_slope)
        }

    for _ in range(max_iter):
        aligned_values = [[] for _ in range(length)]
        total_cost = 0

        # align each profile to current consensus using absolute distance
        for i in range(n_series):
            path, cost = dtw_path_from_metric(
                barycenter,
                X[i],
                metric='cityblock',
                **constraint_kwargs
            )
            total_cost += cost
            for idx_b, idx_x in path:
                aligned_values[idx_b].append(X[i, idx_x, 0])

        # update new consensus profile with mean of wapred profiles
        new_barycenter = np.copy(barycenter)
        for t in range(length):
            if aligned_values[t]:
                new_barycenter[t] = np.median(aligned_values[t])

        barycenter = new_barycenter

        # check convergence
        if abs(prev_cost - total_cost) < tol:
            break
        prev_cost = total_cost

    return barycenter.ravel()

######################################################
def export_consensus_profile(row, output_dir, pen):
    pit_id = row['id']
    formatted_arr = row['formatted']
    depths = row['common_depth']

    if formatted_arr is None or depths is None or len(formatted_arr) == 0:
        print(f"Skipping pit '{pit_id}': No valid formatted data.")
        return None

    try:
        consensus_force = dba_absolute_distance(
            formatted_arr,
            max_iter=30,
            tol=1e-5,
            itakura_max_slope=3
        )

        # 3. Create clean DataFrame
        matched_df = pd.DataFrame({
            'depth': depths,
            'force': consensus_force
        })

        # 4. Save to matched_scopes/{pit_id}_match_scope.csv
        filename = f"{pit_id}_match_{pen}.csv"
        filepath = os.path.join(output_dir, filename)

        matched_df.to_csv(filepath, index=False)
        print(f"Saved matched profile: {filepath}")
        return filepath


    except Exception as e:
        print(f"Error processing pit '{pit_id}': {e}")
        return None
######################################################
def prep_smp_prof(paths, step_mm=1.0):
    '''
    Same resampling as prep_prof, but also resamples every derived parameter
    onto the common depth axis.
    :return: formatted_profiles (n_profiles, length, 1) - force, for DBA
             common_depths (length,)
             params (n_profiles, length, n_params)
             param_cols list of parameter names
    '''
    raw_dfs = []
    for path in paths:
        try:
            df = smp_derivatives_head(os.path.join(project_dir, path))
        except Exception as e:
            print(f'Error reading {path}: {e}')
            continue

        df = df.dropna(subset=['depth', 'force'])
        df = df.sort_values('depth').drop_duplicates(subset=['depth'])
        if not df.empty:
            raw_dfs.append(df)

    if not raw_dfs:
        raise ValueError('No valid SMP derivatives profiles')

    param_cols = [c for c in raw_dfs[0].columns if c not in ('depth', 'force')]

    min_depth = max(df['depth'].min() for df in raw_dfs)
    max_depth = min(df['depth'].max() for df in raw_dfs)
    common_depths = np.arange(min_depth, max_depth, step_mm)

    forces, params = [], []
    for df in raw_dfs:
        forces.append(np.interp(common_depths, df['depth'].values, df['force'].values))

        cols = []
        for c in param_cols:
            out = np.full(len(common_depths), np.nan)
            if c in df.columns:
                valid = df[c].notna()
                if valid.sum() >= 2:
                    d = df.loc[valid, 'depth'].values
                    out = np.interp(common_depths, d, df.loc[valid, c].values)
                    # don't extrapolate beyond where this parameter exists
                    out[(common_depths < d.min()) | (common_depths > d.max())] = np.nan
            cols.append(out)

        params.append(np.stack(cols, axis=1) if cols
                      else np.empty((len(common_depths), 0)))

    formatted_profiles = np.array(forces)[..., np.newaxis]
    return formatted_profiles, common_depths, np.array(params), param_cols
######################################################
def dba_absolute_distance(X, max_iter=30, tol=1e-5,
                          itakura_max_slope=2):
    '''
    Uses absolute distance (cityblock) to calculate distance between profiles
    :param X: 3D numpy array w/ shape (n_profiles, length, 1)
    :param max_iter: total number of iterations (might remove)
    :param tol: cost improvement threshold (might remove)
    :param sakoe_chiba_radius:
    :return: 1D numpy array of consensus force values
    '''

    n_series, length, _ = X.shape

    # generate initial consensus profile (i.e. mean of all profiles)
    barycenter = np.median(X, axis=0)
    prev_cost = np.inf

    constraint_kwargs = {}
    if itakura_max_slope is not None and itakura_max_slope > 0:
        constraint_kwargs = {
            'global_constraint': 'itakura',
            'itakura_max_slope': int(itakura_max_slope)
        }

    for _ in range(max_iter):
        aligned_values = [[] for _ in range(length)]
        total_cost = 0

        # align each profile to current consensus using absolute distance
        for i in range(n_series):
            path, cost = dtw_path_from_metric(
                barycenter,
                X[i],
                metric='cityblock',
                **constraint_kwargs
            )
            total_cost += cost
            for idx_b, idx_x in path:
                aligned_values[idx_b].append(X[i, idx_x, 0])

        # update new consensus profile with mean of wapred profiles
        new_barycenter = np.copy(barycenter)
        for t in range(length):
            if aligned_values[t]:
                new_barycenter[t] = np.median(aligned_values[t])

        barycenter = new_barycenter

        # check convergence
        if abs(prev_cost - total_cost) < tol:
            break
        prev_cost = total_cost

    return barycenter.ravel()

######################################################
def warp_params_to_consensus(X, params, consensus, itakura_max_slope=3):
    '''
    Carry the extra SMP parameters onto the consensus profile using the DTW
    alignment between the consensus force and each individual profile.
    For every consensus depth, takes the median of the parameter values of all
    profile samples aligned to it (same rule used for the consensus force).
    :param X: (n_profiles, length, 1) force array used to build the consensus
    :param params: (n_profiles, length, n_params)
    :param consensus: 1D consensus force from dba_absolute_distance
    :return: (length, n_params) array
    '''
    n_series, length, _ = X.shape
    n_params = params.shape[2]

    constraint_kwargs = {}
    if itakura_max_slope is not None and itakura_max_slope > 0:
        constraint_kwargs = {
            'global_constraint': 'itakura',
            'itakura_max_slope': int(itakura_max_slope)
        }

    barycenter = np.asarray(consensus).reshape(-1, 1)
    aligned = [[] for _ in range(length)]

    for i in range(n_series):
        path, _ = dtw_path_from_metric(
            barycenter, X[i], metric='cityblock', **constraint_kwargs
        )
        for idx_b, idx_x in path:
            aligned[idx_b].append(params[i, idx_x, :])

    out = np.full((length, n_params), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', category=RuntimeWarning)  # all-NaN slices
        for t, vals in enumerate(aligned):
            if vals:
                out[t] = np.nanmedian(np.vstack(vals), axis=0)
    return out
######################################################
def export_consensus_smp(pit_id, paths, output_dir, step_mm=1.0):
    '''
    Build the SMP consensus profile (force + all derived parameters) for one pit
    and save it as {pit_id}_match_smp.csv
    '''
    try:
        formatted, depths, params, param_cols = prep_smp_prof(paths, step_mm=step_mm)

        consensus_force = dba_absolute_distance(
            formatted, max_iter=30, tol=1e-5, itakura_max_slope=3
        )
        consensus_params = warp_params_to_consensus(
            formatted, params, consensus_force, itakura_max_slope=3
        )

        matched_df = pd.concat(
            [pd.DataFrame({'depth': depths, 'force': consensus_force}),
             pd.DataFrame(consensus_params, columns=param_cols)],
            axis=1
        )

        filepath = os.path.join(output_dir, f'{pit_id}_match_smp.csv')
        matched_df.to_csv(filepath, index=False)
        print(f'Saved matched profile: {filepath}')
        return filepath

    except Exception as e:
        print(f"Error processing pit '{pit_id}': {e}")
        return None
######################################################

if __name__ == '__main__':
    # read in all_profiles.csv

    all_pen_paths = pd.read_csv(os.path.join(project_dir, 'process_ingest', 'all_profiles_CLEANED.csv'))
    all_pen_paths['pit_id'] = all_pen_paths['pit_id'].astype(str).str.strip()

    # group all pit_id and scope_paths together
    scope_profs = pd.DataFrame({
        'id': all_pen_paths['pit_id'].tolist(),
        'scope_paths': all_pen_paths['scope_profile_paths'].apply(parse_paths)
    })

    # group all pit_id and smp_paths together
    smp_profs = pd.DataFrame({
        'id': all_pen_paths['pit_id'].tolist(),
        'smp_paths': all_pen_paths['smp_profile_paths'].apply(parse_paths)
    })

    # filter out empty rows from scope_profs and smp_profs
    scope_profs = scope_profs[scope_profs['scope_paths'].map(len) > 0].copy()
    smp_profs = smp_profs[smp_profs['smp_paths'].map(len) > 0].copy()

    smp_out_dir = os.path.join(project_dir, 'data', 'consensus', 'smp')
    for pit_id, paths in zip(smp_profs['id'], smp_profs['smp_paths']):
        export_consensus_smp(pit_id, paths, smp_out_dir, step_mm=1.0)

    # move consensus files that no longer correspond to a valid pit out of the folder
    expected = {f'{pit}_match_smp.csv' for pit in smp_profs['id']}
    stale_dir = Path(smp_out_dir).with_name('smp_stale')
    stale_dir.mkdir(exist_ok=True)
    for f in Path(smp_out_dir).glob('*_match_smp.csv'):
        if f.name not in expected:
            print(f'Moving stale file: {f.name}')
            shutil.move(str(f), stale_dir / f.name)