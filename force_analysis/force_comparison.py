'''
Generates Data Frames with force values and stratigraphic properties
'''

import pandas as pd
import numpy as np
from pathlib import Path
import os
import re
from DTW.profile_matching import *

project_dir = Path(__file__).resolve().parent.parent
cache_dir = project_dir / 'data' / 'cache'


# layers where DTW didn't line up profiles well enough

SMP_SCOPE_EXCLUDE = {
    'FREM_20260226': [(0, 1)],
    #'BOG_20250219': [],
    'BOG_20250326': [(0, 209)],
    #'BOG_20250305': [],
    #'BOG_20260205': [],
    'UM_20260113': [(0, 44)],
    'BDG_20260324': [( 0, 80)],
    'MCSSS_20260315': [(0, 82)],
    #'AVYAL_20260326': [],
    #'JPLMet_20250407_TS_1045': []
}


SMP_RAM_EXCLUDE = {
    #'BDG_20250107': [],
    'BDG_20260227': [(4, 12)],
    'BOG_20250326': [(0, 209)],
    'FREM_20260226': [(33.5, 47)],
    'BOG_20250205': [(90.5, 90)],
    'AVYAL_20260210': [(95, 101)],
    'AVYAL_20260310': [(104, 113)],
    'BDG_20260324': [(0, 180)],
    'BDG_20250107': [(1, 13)]

}

RAM_SCOPE_EXCLUDE = {
    'SLMet_20250226': [(0, 1)],
    'JPLMet_20250225': [(0, 1)],
    'CLPX_FAD16_20250213': [(0, 112)],
    'FST_20250227': [(106, 125)],
    'BDG_20260227': [(192, 201), (201, 204)],
    'FREM_20260226': [(109, 116)],
    'BOG_20241217': [(53, 61)],
    'BOG_20250107': [(1, 14), (14, 22)],
    'CCY_20250206': [(0, 0.5), (1, 9)],
    'BDG_20260324': [(153, 155)],
    'BOG_20250205': []
}


script_dir = Path(__file__).resolve().parent.parent
cache_dir = script_dir / 'data' / 'cache'
cache_dir.mkdir(parents=True, exist_ok=True)

def cache_dataframe(df: pd.DataFrame, name:str) -> Path:
    '''Save a df to local cache directory'''
    cache_path = cache_dir / f'{name}.pkl'
    df.to_pickle(cache_path)
    return cache_path

def load_cached_dataframe(name: str) -> pd.DataFrame:
    '''load df from local cache directory'''
    cache_path = cache_dir / f'{name}.pkl'
    return pd.read_pickle(cache_path)

def get_cached_dataframe(name: str, generator_func, refresh: bool=False) -> pd.DataFrame:
    '''
    Load cached df if available, otherwise generate and cache it
    :param name: cache filename w/o extension
    :param generator_func: function that creates df
    :param refresh: if True, regenerate even if cache exists
    :return: df
    '''

    cache_path = cache_dir / f'{name}.pkl'

    if cache_path.exists() and not refresh:
        return pd.read_pickle(cache_path)

    df = generator_func()
    df.to_pickle(cache_path)
    return df

def get_ids(a_list):
    ''' Returns list of SITE_YYYYMMDD ids'''
    pattern = r'^.*?\d{8}(?:_TS_\d+)?'
    return [re.match(pattern, f).group(0) for f in a_list if re.match(pattern, f)]

def clean_pit_id(val: str) -> str:
    """Extracts base SITE_YYYYMMDD by stripping scope/smp suffixes and extensions."""
    s = str(val).strip()
    s = re.sub(
        r"([._]smp|[._]scope)?(\.csv)?$", "", s, flags=re.IGNORECASE
    )
    return s.strip()  # the suffix can leave a trailing space behind

# directory for smp, scope, and ram profiles, stratigraphy profiles
consensus_dir = os.path.join(script_dir, 'data', 'consensus')

smp_dir = os.path.join(consensus_dir, 'smp')
smp_files = os.listdir(smp_dir)
smp_ids = get_ids(smp_files)
scope_dir = os.path.join(consensus_dir, 'scope')
scope_files = os.listdir(scope_dir)
scope_ids = get_ids(scope_files)

ram_dir = os.path.join(script_dir, 'data', 'pen_profiles', 'ram_files')
ram_files = os.listdir(ram_dir)
ram_ids = get_ids(ram_files)

strat_dir = os.path.join(script_dir, 'data', 'pit_matrix')
strat_files = [i for i in os.listdir(strat_dir) if i.endswith('_strat.csv')]
strat_ids = get_ids(strat_files)

def get_hardness(pen_df:pd.DataFrame, top:pd.Series, bot:pd.Series, col:str='force'):
    '''
    Function to calculate force across stratigraphic layers
    :param pen_df: data from penetrometer with columns ['depth', 'force']
    :param top: top of layer
    :param bot: bottom of layer
    :NOTE: top_depth and bot_depth should be in units that match penetrometer
        (i.e. [mm] for scope and SMP, [cm] for ram)
    :return:
    '''

    # convert top and bot to depths, add 20% buffer
    hs = top.iloc[0]
    delta = top - bot
    t_depths = ((hs - top) + (-0.1 * delta))
    b_depths = ((hs - bot) - (-0.1 * delta))

    means, maxs, mins = [], [], []

    # Iterate over each layer's scalar boundaries
    for t_depth, b_depth in zip(t_depths, b_depths):
        # Compare penetrometer depth Series against scalar floats
        mask = (pen_df['depth'] >= t_depth) & (pen_df['depth'] <= b_depth)
        layer_force = pen_df.loc[mask, col].replace([np.inf, -np.inf], np.nan).dropna()

        if layer_force.empty:
            means.append(np.nan)
            maxs.append(np.nan)
            mins.append(np.nan)

        else:
            means.append(np.nanmedian(layer_force))
            maxs.append(np.nanmax(layer_force))
            mins.append(np.nanmin(layer_force))


    return means, maxs, mins

def drop_excluded_layers(df: pd.DataFrame, exclude: dict, how: str = 'center',
                         coords: str = 'depth', name: str = '') -> pd.DataFrame:
    '''
    Remove layers that fall in the excluded ranges for each pit
    :param df: master df with 'pit_id', 'top_cm', 'bottom_cm' (layers ordered top to bottom)
    :param exclude: dict {pit_id: [(start, end), ...]}
    :param how: 'center' drops layers whose midpoint is inside the range,
                'overlap' drops any layer that touches the range
    :param coords: 'depth' if ranges are cm below the snow surface,
                   'height' if they use the strat file's top_cm/bottom_cm values
    :param name: label for the printed summary
    :return: filtered df
    '''
    df = df.copy()

    # snow surface of each pit = top_cm of its first layer
    surface = df.groupby('pit_id')['top_cm'].transform('first')

    if coords == 'depth':
        top = surface - df['top_cm']
        bot = surface - df['bottom_cm']
    else:
        top, bot = df['top_cm'], df['bottom_cm']

    edge_lo = np.minimum(top, bot)
    edge_hi = np.maximum(top, bot)
    mid = (top + bot) / 2

    present = set(df['pit_id'])
    drop = pd.Series(False, index=df.index)

    for pit, ranges in exclude.items():
        if pit not in present:
            print(f'{name}: {pit} not in data (check the id)')
            continue

        rows = df['pit_id'] == pit
        for a, b in ranges:
            lo, hi = sorted((a, b))
            if how == 'center':
                hit = (mid >= lo) & (mid <= hi)
            else:
                hit = (edge_lo < hi) & (edge_hi > lo)
            drop |= rows & hit

    print(f'{name}: dropping {drop.sum()} of {len(df)} layers')
    return df[~drop].reset_index(drop=True)

def ram_smp() -> pd.DataFrame:
    '''
    Compares SMP and Ram force across stratigraphic layers
    :return: DF with stratigraphic parameters, max, min, mean force from each instrument
    '''
    common_ids = list(set(ram_ids).intersection(smp_ids, strat_ids))
    common_ids = [i for i in common_ids if i not in RAM_SCOPE_EXCLUDE]
    all_pit_dfs = []


    for site_date in common_ids:
        print(site_date)
        ram_path = os.path.join(ram_dir, site_date + '_sram.csv')
        smp_path = os.path.join(smp_dir, site_date + '_match_smp.csv')
        strat_path = os.path.join(strat_dir, site_date + '_strat.csv')

        # read in data files
        strat_df = pd.read_csv(strat_path).copy()
        ram_df_raw = pd.read_csv(ram_path)

        # pull out depth and force from ram profile
        ram_df = pd.DataFrame({
            'depth': ram_df_raw['l_cm'] * 10,
            'force': ram_df_raw['rr_N']
        })

        # read in consensus SMP profile
        smp_df = pd.read_csv(smp_path)

        # match the ram to the SMP profile
        formatted_profiles, common_depths = prep_profs(smp_df, ram_df)
        smp_trimmed, ram_matched = match_profile(formatted_profiles,
                                                 common_depths,
                                                 itakura_max_slope=2)

        '''
        fig, (ax1, ax2) = plt.subplots(1, 2)
        ax1.step(ram_trimmed['force'], ram_trimmed['depth'])
        ax1.set_title('Ram')
        ax1.invert_yaxis()


        ax2.plot(smp_matched['force'], smp_matched['depth'])
        ax2.set_title('MatchedSMP')
        ax2.invert_yaxis()
        fig.suptitle(site_date)
        plt.show()'''

        # find top and bottom of layers, convert to mm
        top_mm = strat_df['top_cm'] * 10
        bot_mm = strat_df['bottom_cm'] * 10

        ram_mean, ram_max, ram_min = get_hardness(ram_df, top_mm, bot_mm)
        smp_mean, smp_max, smp_min = get_hardness(smp_df, top_mm, bot_mm)
        E_mean, E_max, E_min = get_hardness(smp_df, top_mm, bot_mm, col='E')

        # Assign identifiers and calculated stats directly to strat_df
        strat_df.insert(0, 'pit_id', site_date)

        strat_df['ram_mean_N'] = ram_mean
        strat_df['ram_min_N'] = ram_min
        strat_df['ram_max_N'] = ram_max

        strat_df['smp_mean_N'] = smp_mean
        strat_df['smp_min_N'] = smp_min
        strat_df['smp_max_N'] = smp_max

        strat_df['smp_E_mean_MPa'] = E_mean
        strat_df['smp_E_min_MPa'] = E_min
        strat_df['smp_E_max_MPa'] = E_max

        # Collect the populated DataFrame
        all_pit_dfs.append(strat_df)
    master_df = pd.concat(all_pit_dfs, ignore_index=True)
    master_df = drop_excluded_layers(master_df, SMP_RAM_EXCLUDE, name='ram_smp')

    return master_df

def ram_scope() -> pd.DataFrame:
    common_ids = list(set(ram_ids).intersection(scope_ids, strat_ids))
    common_ids = [i for i in common_ids if i not in RAM_SCOPE_EXCLUDE]
    all_pit_dfs = []
    skipped_profiles = []

    for site_date in common_ids:
        ram_path = os.path.join(ram_dir, site_date + '_sram.csv')
        scope_path = os.path.join(scope_dir, site_date + '_match_scope.csv')
        strat_path = os.path.join(strat_dir, site_date + '_strat.csv')

        # read in data files
        strat_df = pd.read_csv(strat_path).copy()
        ram_df_raw = pd.read_csv(ram_path)

        # pull out depth and force from ram profile
        ram_df = pd.DataFrame({
            'depth': ram_df_raw['l_cm'] * 10,
            'force': ram_df_raw['rr_N']
        })


        # read in consensus scope profile
        scope_df = pd.read_csv(scope_path)


        try:
            # match profiles
            formatted_profiles, common_depths = prep_profs(scope_df, ram_df)
            scope_trimmed, ram_matched = match_profile(formatted_profiles,
                                                       common_depths,
                                                       itakura_max_slope=2)
        except ValueError as exc:
            skipped_profiles.append((site_date, str(exc)))
            print(f'Skipping {site_date}: {exc}')
            continue

        # find top and bottom of layers, convert to mm
        top_mm = strat_df['top_cm'] * 10
        bot_mm = strat_df['bottom_cm'] * 10

        ram_mean, ram_max, ram_min = get_hardness(ram_matched, top_mm, bot_mm)
        scope_mean, scope_max, scope_min = get_hardness(scope_trimmed, top_mm, bot_mm)


        # add calculated stats to the stratigraphy df
        strat_df.insert(0, 'pit_id', site_date)

        strat_df['ram_mean_N'] = ram_mean
        strat_df['ram_min_N'] = ram_min
        strat_df['ram_max_N'] = ram_max

        strat_df['scope_mean_N'] = scope_mean
        strat_df['scope_min_N'] = scope_min
        strat_df['scope_max_N'] = scope_max

        all_pit_dfs.append(strat_df)

    master_df = pd.concat(all_pit_dfs, ignore_index=True)
    master_df = drop_excluded_layers(master_df, RAM_SCOPE_EXCLUDE, name='ram_scope')
    return master_df

def smp_scope() -> pd.DataFrame:
    common_ids = list(set(smp_ids).intersection(scope_ids, strat_ids))
    common_ids = [i for i in common_ids if i not in SMP_SCOPE_EXCLUDE]
    all_pit_dfs = []

    for site_date in common_ids:
        smp_path = os.path.join(smp_dir, site_date + '_match_smp.csv')
        scope_path = os.path.join(scope_dir, site_date + '_match_scope.csv')
        strat_path = os.path.join(strat_dir, site_date + '_strat.csv')
        if not os.path.exists(strat_path):
            continue

        # read in data files

        strat_df = pd.read_csv(strat_path).copy()
        scope_df = pd.read_csv(scope_path)
        smp_df = pd.read_csv(smp_path)

        # match the scope to the SMP
        formatted_profiles, common_depths = prep_profs(smp_df, scope_df)
        smp_trimmed, scope_matched = match_profile(formatted_profiles,
                                                   common_depths,
                                                   itakura_max_slope=2)

        # find top and bottom of stratigraphy layers, convert to mm
        top_mm = strat_df['top_cm'] * 10
        bot_mm = strat_df['bottom_cm'] * 10

        print(smp_path)

        scope_mean, scope_max, scope_min = get_hardness(scope_matched, top_mm, bot_mm)
        smp_mean, smp_max, smp_min = get_hardness(smp_df, top_mm, bot_mm)
        E_mean, E_max, E_min = get_hardness(smp_df, top_mm, bot_mm, col='E')

        # add calculated stats to stratigraphy df
        strat_df.insert(0, 'pit_id', site_date)

        strat_df['smp_mean_N'] = smp_mean
        strat_df['smp_min_N'] = smp_min
        strat_df['smp_max_N'] = smp_max

        strat_df['scope_mean_N'] = scope_mean
        strat_df['scope_min_N'] = scope_min
        strat_df['scope_max_N'] = scope_max

        strat_df['smp_E_mean_MPa'] = E_mean
        strat_df['smp_E_min_MPa'] = E_min
        strat_df['smp_E_max_MPa'] = E_max

        all_pit_dfs.append(strat_df)
    master_df = pd.concat(all_pit_dfs, ignore_index=True)
    master_df = drop_excluded_layers(master_df, SMP_SCOPE_EXCLUDE, name='smp_scope')
    return master_df

def get_ram_smp(refresh: bool=False) -> pd.DataFrame:
    return get_cached_dataframe('ram_smp', ram_smp, refresh=refresh)

def get_ram_scope(refresh: bool=False) -> pd.DataFrame:
    return get_cached_dataframe('ram_scope', ram_scope, refresh=refresh)

def get_smp_scope(refresh: bool=False) -> pd.DataFrame:
    return get_cached_dataframe('smp_scope', smp_scope, refresh=refresh)

if __name__ == '__main__':
    smp_ram = get_ram_smp(refresh=True)
    #scope_ram = get_ram_scope(refresh=True)
    scope_smp = get_smp_scope(refresh=True)
    pass