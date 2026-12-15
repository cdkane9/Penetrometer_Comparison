import matplotlib.pyplot as plt
import pandas as pd
from pathlib import Path
import numpy as np
from sklearn.linear_model import LinearRegression, HuberRegressor
import mplcursors
from plot_force import reg_line

project_dir = Path(__file__).resolve().parent.parent
cache_dir = project_dir / 'data' / 'cache'


ram_smp = pd.read_pickle(cache_dir / 'ram_smp.pkl')
scope_smp = pd.read_pickle(cache_dir / 'smp_scope.pkl')

axis_labels = {
    'ram_mean_N': 'Ram Resistance [N]',
    'scope_mean_N': 'Scope Force [N]',
    'smp_mean_N': 'SMP Force [N]',
    'grain avg_mm': 'Grain Size [mm]',
    'type': 'Grain Type',
    'density_kgm3': 'Density [kg/m3]',
    'ram_max_N': 'Max Ram Resistance [N]',
    'scope_max_N': 'Max Scope Force [N]'
}

grain_type = {
    'RG': 'EQ',
    'PP': 'NS',
    'DF': 'NS',
    'FC': 'KN',
    'DH': 'KN',
    'MF': 'MF',
    'IF': 'MF',
}