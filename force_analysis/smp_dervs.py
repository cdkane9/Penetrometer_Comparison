'''
Calculate elastic modulus from SMP consensus profiles
'''
import os

import pandas as pd
import numpy as np

from pathlib import Path
import shutil


E_REQUIRED_COLS = ['L2012_f0 [N]', 'L2012_delta [mm]', 'L2012_L [mm]']
project_dir = Path(__file__).resolve().parent.parent
smp_dir = project_dir / 'data' / 'consensus' / 'smp'

consensus_list = os.listdir(smp_dir)

def calc_E(df: pd.DataFrame) -> pd.DataFrame:
    '''Calculate the E-value of a profile'''
    f0 = df['L2012_f0 [N]']
    delta = df['L2012_delta [mm]']
    L = df['L2012_L [mm]']
    df['E'] = f0 / (delta * L)
    return df

def add_E_to_all(directory: Path) -> None:
    '''Add E-value to all profiles in a directory'''
    updated, skipped = [], []

    for path in sorted(directory.glob('*_match_smp.csv')):
        try:
            df = pd.read_csv(path)

            missing = [c for c in E_REQUIRED_COLS if c not in df.columns]
            if missing:
                skipped.append((path.name, f'missing columns {missing}'))
                continue

            calc_E(df).to_csv(path, index=False)
            updated.append(path.name)

        except Exception as exc:
            skipped.append((path.name, str(exc)))

    print(f'Updated {len(updated)} files, skipped {len(skipped)}')
    for name, reason in skipped:
        print(f'  skipped {name}: {reason}')

if __name__ == '__main__':
    add_E_to_all(smp_dir)