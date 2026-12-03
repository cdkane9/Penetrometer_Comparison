'''
Plots L and E_micro for consensus profile and original profiles
'''
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
import os

script_dir = Path(__file__).resolve().parent.parent
all_profiles = pd.read_csv(os.path.join(script_dir, 'process_ingest', 'all_profiles.csv'))


smp_data = all_profiles[all_profiles['smp_profile_paths'].notna()].copy()
smp_data = smp_data[['pit_id', 'smp_profile_paths']]

def plot_micro_params(df, param):
    ids = df['pit_id']
    raw_og_paths_series = df[df.columns[1]]
    raw_og_paths_series = raw_og_paths_series.apply(
        lambda x: x.replace('samples', 'derivatives')
    )
    consensus_paths = ids.apply(
        lambda x: os.path.join(script_dir, 'data', 'consensus', 'smp', f'{x}_match_smp.csv')
    )


    for pit_id, path, og_paths_str in zip(ids, consensus_paths, raw_og_paths_series):
        try:
            consensus = pd.read_csv(path)
            og_file_paths = [os.path.join(script_dir, p.strip()) for p in og_paths_str.split(',')]

            fig, (ax1, ax2) = plt.subplots(1, 2)
            fig.suptitle(f'{pit_id}')
            ax1.set_title('Consensus Profile')
            ax1.plot(consensus[param], consensus['depth'])
            ax1.invert_yaxis()

            for og_path in og_file_paths:
                og_prof = pd.read_csv(og_path)

                L = og_prof['L2012_L [mm]']
                f0 = og_prof['L2012_f0 [N]']
                delta = og_prof['L2012_delta [mm]']

                E = f0 / (delta * L)

                ax2.plot(E, og_prof['distance [mm]'])
            ax2.invert_yaxis()
            ax2.set_title('OG profiles')
            plt.show()
            plt.close(fig)
            fig = None
            ax1 = None
            ax2 = None

        except FileNotFoundError:
            print(f"File not found: {path}")
            continue

plot_micro_params(smp_data, 'E')