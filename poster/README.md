# ICC-12 poster, supplement and video

| Output | Source | Build (from `poster/`) |
|---|---|---|
| `poster.pdf` (A0 portrait) | `poster.tex` | `xelatex poster.tex` |
| `supplement.pdf` (proofs, numerical checks; the QR code links here) | `supplement.tex` | `xelatex supplement.tex` (twice) |
| `figures/*.pdf` | `experiments/make_figures.py` | `python experiments/make_figures.py` |
| `video/poster_video.mp4` + `.srt` (about 1:45) | `video/slides.tex`, `video/narration.md` | `python video/build_video.py` |

The QR code points to `https://github.com/PallabBiswas3/BTP_EV/blob/main/poster/supplement.pdf`,
so it only works after `poster/supplement.pdf` is committed and pushed.

## Experiments

All runs call the frozen `backend/sim.py` / `backend/network_engine.py` unchanged.
Results are written to `results/<tag>.json`, with logs in `results/logs/`.

```powershell
# one run
python -u poster/experiments/run_pricing.py --tag e1_H5 --horizon 5 --workers 4
# a list of runs, several at a time (skips tags whose result is already "ok")
python -u poster/experiments/launch_queue.py --concurrent 3 poster/experiments/jobs_figures.txt
# checks of Theorems 1-3 that need no long run -> results/theorem_checks.json
python poster/experiments/check_theorems.py
# fixed-price traffic orbit at capacity (supplement figure)
python -u poster/experiments/orbit_capacity.py                     # 30 000 time units, every 50
python -u poster/experiments/orbit_capacity.py --span 3000 --dt 5 --out e0_orbit_fine
```

Memory: keep the number of concurrent jobs times (workers + 1) at about 15 or fewer while Chrome
and VS Code are open. More than that ran the laptop out of paging file on 2026-12-01, which shows
up as `MemoryError`, `DLL load failed ... paging file is too small` or `BrokenProcessPool` in the
log. The runner records the failure in the JSON and still exits 0, so check `"status"`.

| Tag | Network | Purpose |
|---|---|---|
| `e1_H{1,2,5,10,eq}` | base `i` | look-ahead, panel (a) |
| `e2_{A,B}_k{0.10,0.19,0.22,0.25}` | base, asymmetric start | gain vs kappa* = 0.207, panel (b) |
| `e3_mu0.5_k{0.05,0.1,0.2}` | base, mu_s = 0.5 | saturation steps, panel (c) |
| `e0_fixed_mu0.5`, `e0_orbit*` | base, mu_s = 0.5, fixed price 0.337 | Theorem 1 at capacity |
| `e5_i3_p{0.5,0.3,0.2}_H1`, `e5_i3_p0.5_H5` | expanded `i3` | priced-out rest point, panel (d) |

## Video

`build_video.py` compiles `video/slides.tex`, whose diagrams are vector crops of `poster.pdf`, so
build the poster first. It renders 1920x1080 frames and narrates `video/narration.md` with Windows
text-to-speech (`--voice Zira|David`, `--rate`). It writes `poster_video.srt` and an MP4 with that
subtitle track. To use your own voice, record `video/voice/slide1.wav` ... `slide8.wav` (any
format ffmpeg reads, named `slideN.*`); each recording replaces the synthetic voice for that slide,
and the slide timing follows the recording. The script prints the total length and warns above
2:00. It needs `pip install imageio-ffmpeg` for the bundled ffmpeg.
