# PolSo-19 CFD design study

2-D lattice-Boltzmann LES (D2Q9 + Smagorinsky) of the PolSo-19 enclosure: PM inlet designs,
hood geometry sweep, BME688 chamber ventilation, PMS7003 exhaust re-ingestion and rain entry.
Open `results/report.html` for the findings and the recommended rev B design.

    pip install numpy scipy numba matplotlib
    python validate.py      # solver check (square cylinder Strouhal number)
    python run.py           # 49 cases, ~3.5 h on 2 cores, resumable (results/cases/)
    python extra.py; python extra2.py   # visor variants
    python post.py          # summary.json + figures
    python report.py        # results/report.html

All physical assumptions are in `PHYS` in run.py (PMS7003 fan flow, Reynolds number, ...);
geometries are in geometry.py. Mean flow fields (.npz, 74 MB) are not included; re-run to regenerate.
Status: 2-D, reduced Reynolds number - use rankings/trends, confirm with the bench tests in report section 7.
