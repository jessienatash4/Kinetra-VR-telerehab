# Kinetra

**Train. Practice. Recover from Home.**

Can a laptop webcam and a phone coach hand rehabilitation after a stroke, at home?

Stroke survivors often have to practise hand movements every day, but they rarely get feedback between clinic visits. Kinetra watches the hand with an ordinary webcam, tells the patient how well each movement was done, turns the exercise into a small VR game on a phone, and gives the therapist a report afterwards.

It works in four steps:

1. **Track the hand.** MediaPipe Hands finds 21 points on each hand in the webcam image. Kinetra smooths them and measures finger joint angles.
2. **Judge the movement.** The laptop scores flexibility, smoothness, speed, range of motion per joint and, for painting, path accuracy, and gives live feedback ("Too stiff", "Jerky", "Good").
3. **Play.** The phone, in a cardboard holder or on its own, shows a virtual 3D hand doing one of four activities: mirror therapy, putting coins in a piggy bank, moving blocks, or painting.
4. **Report.** Each session is saved with automatic recommendations, charts, CSV export and a printable report for the nurse or physiotherapist.

Kinetra is a training and monitoring aid. It is not a diagnostic device.

**Maintainer.** Jessie ([@jessienatash4](https://github.com/jessienatash4)).

---

## Background

[#background](#background)

Task-specific, repeated practice drives motor recovery after stroke, but dose and supervision are hard to deliver outside the clinic. Commercial rehabilitation robots and VR headsets are expensive. Kinetra asks how far a laptop webcam, a phone and a cardboard viewer can go: markerless hand tracking for measurement, game-like tasks for motivation, and automatic summaries for the clinician.

The mirror therapy activity follows the usual clinical idea: the patient watches the healthy hand move, and a virtual avatar shows the affected side moving as a mirror image. Published evidence, including a Cochrane review, supports mirror therapy as an adjunct for post-stroke motor function. The virtual version needs no force, so it can start early.

## Objectives

[#objectives](#objectives)

- Track both hands from a standard webcam with stable labels and low jitter, including when the hand briefly leaves the frame.
- Measure finger joint angles and compare them with published normative range of motion (ROM).
- Offer activities that train opening and closing, reaching, pinching, finger extension and bilateral movement.
- Store every session locally and produce recommendations a therapist can review.
- Keep everything runnable on a laptop and a phone on the same Wi-Fi, with no cloud service.

## Activities

[#activities](#activities)

Kinetra has four activities, chosen to cover the levels of occupational therapy (adjunct, enabling, purposeful, occupational) with movements a webcam can track and that need no force. All four are implemented.

| Activity | Therapy level | What the patient does | What it trains | Status |
| --- | --- | --- | --- | --- |
| Mirror Therapy (`Mirror Therapy (Cermin Virtual)`) | Adjunct | Moves the healthy hand or arm while a virtual avatar shows the affected side moving as a mirror image. Tasks alternate between opening and closing the hand, raising and lowering the arm, touching a target, and turning a knob. The patient tries to follow with the affected side without being forced. | Bilateral movement; observation of the affected side's response (onset latency, symmetry) | Available |
| Putting Coins in a Piggy Bank (`Memasukkan Koin ke Celengan`) | Enabling | Picks up a coin with a pinch, carries it to the slot on the piggy bank and releases it until it drops in. A tray of six coins refills when empty. The therapist sets coin size (large, medium, small) and slot width (wide, medium, narrow) before the session. | Reach, pinch control and release accuracy | Available |
| Moving Blocks (`Memindahkan Balok`) | Purposeful | Pinches one of five blocks, lifts it over a partition and releases it on the other side. The partition blocks a block that is pushed through at low height, so it has to be lifted. When all five have crossed, a round is done and the blocks reset. The therapist sets block size and partition height before the session. | Grasp, carry, release and speed (blocks per minute) | Available |
| Painting (`Melukis`) | Occupational | Holds a virtual brush and paints on a canvas in three stages: guided line, shapes (circle and square), then free painting. | Path control, smooth movement, hand-eye coordination | Available (stages 1 to 3) |

**Painting stages.** Pick the stage on the laptop before starting. In the guided stages the brush path is compared with the blue guide line: Kinetra reports a path accuracy score and the root mean square error (RMSE) in millimetres. In the free stage there is no guide and no accuracy score; Kinetra reports active painting time and the share of the canvas painted. Brush colour is chosen on the phone.

**Mirror therapy.** Pick the healthy side before starting. Points are given per repetition completed at the chosen tempo. Stars are given when the real affected side, if the webcam can see it, starts to move along with the avatar, with a bonus when the onset latency improves. Mirror therapy needs one side that works well; it is not suitable when both sides are affected.

## Method

[#method](#method)

1. **Hand tracking.** `tracker.py` runs MediaPipe Hands (legacy solutions API, `mediapipe==0.10.21`, `model_complexity=1`, up to 2 hands). The webcam frame is mirrored first, which is what MediaPipe's handedness labels assume.
2. **Stability layer.**
   - Each hand gets a stable ID by matching wrist positions between frames, and its Left/Right label is smoothed by voting, so a flickering or duplicated label from MediaPipe does not mix the filters of two hands. If both hands come back with the same label, screen position decides.
   - Landmarks are smoothed with a One Euro filter, which keeps slow movements steady without lagging fast ones.
   - If detection drops for less than `grace_s` (0.3 s by default), the last result is held and filters are not reset. Longer losses reset the tracker.
   - Dark or low-contrast frames are enhanced (CLAHE, plus gamma when very dark) before detection.
   - Quality flags warn when the hand is cut off at the image edge or is too far from the camera.
3. **Joint angles.** Finger and thumb angles are computed from MediaPipe's metric 3D world landmarks, which are less distorted by camera perspective than image coordinates. MCP, PIP and DIP flexion for the fingers, and MCP and IP flexion for the thumb, are reported per joint.
4. **Normative ROM.** `rom_norms.py` stores the adult ROM table from Reese & Bandy (2002), AAOS (1965) and AMA (1993). The exercise target for finger flexion is the normative PIP limit multiplied by `target_fraction`. Per-joint peak angles are compared with the normative limit and saved with each session. Only hand joints can be measured by a webcam; the shoulder, elbow, wrist and lower-limb rows are kept as reference only.
5. **Scoring.** `evaluator.py` turns the signals into flexibility, smoothness (jitter and jerk), speed and range-of-motion scores, and a live status. `paint.py` handles the painting stages, guide lines, path accuracy (score and RMSE), active time and canvas coverage. `mirror.py` handles mirror-therapy repetitions, points, stars, onset latency and symmetry. `balok.py` and `koin.py` run the block and coin worlds on the server (positions, partition and piggy-bank contact, counts, blocks or coins per minute, placement accuracy, dropped objects); the phone only draws what the server sends. Counting is done from virtual contact, not from the camera, so it is not affected by fingers covering each other. Only the pinch and the pinch point are read from the hand. `grasp.py` holds the shared pinch and coordinate helpers. The blocks score is not equivalent to the Box and Block Test until a validity study is done.
6. **Reporting.** `reporting.py` saves each session to `data/`, generates recommendations, and feeds the report page.

## Outcome measures

[#outcome-measures](#outcome-measures)

Every session produces numbers that describe how the patient performed the VR task. The report page plots them over sessions (flexibility, smoothness, accuracy, jitter), exports them as CSV, and marks each session as `baik` (good) or `perlu penyesuaian` (needs adjustment) against the thresholds in `config.json` under `targets` (flexibility 80%, smoothness 80%, range of motion 85°, speed 14 cm/s). A session also needs jitter below `calibration.jitter_bad`, and path accuracy of at least 60% in the guided painting stages. Recommendations are generated for the therapist to review.

**Measures common to all activities**

| Measure | What it shows |
| --- | --- |
| Duration, repetitions, sessions | Training dose and adherence. Totals per patient can be summed from the saved sessions. |
| Flexibility (%) | Peak finger flexion against the exercise target. Not used for pass or fail in mirror therapy, blocks and coins. |
| Smoothness (%), jitter, jerk | How steady the movement is. High jitter also warns that tracking was poor (light, distance). |
| Speed (cm/s) | Wrist speed, converted from palm size. |
| Range of motion (degrees) | 90th percentile of finger range in the session. |
| Joint ROM (`rom_sendi`) | Peak angle per joint (finger MCP, PIP, DIP; thumb MCP, IP) and its percentage of the normative limit. |

**Measures specific to each activity**

| Activity | Measures |
| --- | --- |
| Painting | Path accuracy (%) and RMSE (mm) against the guide in the guided stages; active painting time and canvas coverage (%) in all stages. |
| Mirror therapy | Points and stars; repetitions completed at the chosen tempo; onset latency of the affected side (s); symmetry (%); how many times the affected side followed out of the chances it had. |
| Moving blocks | Blocks moved; blocks per minute; blocks released from height; median transport time. |
| Coins into piggy bank | Coins in against the target; coins per minute; placement accuracy (%); coins dropped; median pinch time. |

**How to read these numbers.** They describe performance in the VR tasks and how it changes in the same patient from session to session, together with the dose of practice. They do not yet show that Kinetra improves hand function, and a rise over sessions can also come from learning the game. The questions below need the planned studies, with clinical scales scored outside the app.

| Question | Measure | Status |
| --- | --- | --- |
| Does Kinetra measure joint angles accurately? | ICC, bias, limits of agreement and the share of readings within ±5° and ±10° of a goniometer in healthy volunteers (`tools/validate_goniometer.py`, protocol in `docs/validasi-goniometer.md`) | Planned; tool ready. `data/validation/contoh_dummy/` holds synthetic example data only (not a result) |
| Is it usable and comfortable? | System Usability Scale (SUS), Simulator Sickness Questionnaire (SSQ) | Planned |
| Do patients keep using it? | Sessions completed, minutes and repetitions per week; adverse events | Recorded by the app; study planned |
| Does performance improve across the program? | The per-session numbers above, first session against last | Recorded by the app |
| Does hand function improve? | Fugl-Meyer UE, ARAT, Box and Block Test, COPM, Modified Ashworth Scale (scored by the therapist) before and after | Planned, outside the app |

### Goniometer validation: example with dummy data

**These numbers are synthetic. They were generated by `tools/make_dummy_validation.py` (fixed seed) to try the analysis, and they are NOT Kinetra's accuracy. Do not quote them.** Real results will come from `data/validation/` after measuring volunteers with a goniometer.

Example run: 20 dummy subjects, 3 poses, 5 joints, 300 pairs (`python tools/validate_goniometer.py analyze --dir data/validation/contoh_dummy --dummy`).

All joints: `n=300  MAE=5.0°  RMSE=6.5°  bias=+1.3°  LoA=[-11.2, +13.7]°  ICC=0.98  r=0.98  ≤5°: 60%  ≤10°: 89%`

| Sendi | n | MAE (°) | Bias (°) | LoA bawah | LoA atas | ICC | ≤5° (%) | ≤10° (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jari_dip | 60 | 6.8 | +2.6 | -13.2 | +18.4 | 0.95 | 47 | 75 |
| jari_mcp | 60 | 4.1 | -1.3 | -11.3 | +8.7 | 0.99 | 72 | 95 |
| jari_pip | 60 | 3.4 | +1.3 | -6.3 | +9.0 | 0.99 | 77 | 100 |
| jempol_ip | 60 | 5.6 | +2.4 | -11.1 | +15.8 | 0.95 | 48 | 87 |
| jempol_mcp | 60 | 4.9 | +1.4 | -11.2 | +13.9 | 0.93 | 58 | 87 |

Difference = Kinetra minus goniometer. LoA = Bland-Altman limits of agreement (bias ± 1.96 SD). The input files are in `data/validation/contoh_dummy/`.

The block and coin scores are computed by the VR engine and are not equivalent to the Box and Block Test until they are validated.

## Installation

[#installation](#installation)

Python 3.10 to 3.12 is required. MediaPipe 0.10.21 does not support 3.13 or newer. From the repository root:

```
python -m venv .venv
```

Activate the environment:

```
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

Install the dependencies:

```
pip install -r requirements.txt
```

On Windows you can double-click `jalankan.bat` instead. On macOS or Linux run `./jalankan.sh`. In VS Code, the Run and Debug menu already has three launch configurations.

## Windows installer

[#windows-installer](#windows-installer)

For people who do not use Python: download `Kinetra-Setup.exe`, double-click, and use the **Kinetra** icon. No Python, no command line. The browser opens by itself; the phone address is printed in the black window and shown on the laptop page. Session data is stored in `%LOCALAPPDATA%\Kinetra\data`.

To build it (all tools are free), run `installer\build_windows.bat` (needs Python 3.10 to 3.12 and [Inno Setup 6](https://jrsoftware.org/isdl.php)). The installer is not code-signed, so Windows SmartScreen may show "Windows protected your PC": choose **More info > Run anyway**. The first run also asks Windows Firewall to allow the app on private networks; allow it so the phone can connect.

## Web version (no installation)

[#web-version](#web-version)

Open the site in Chrome or Edge on the laptop, press **Mulai dengan kamera**, and the app runs entirely in the browser: MediaPipe Hand Landmarker (JavaScript) tracks the hand, and the same Python scoring code (`evaluator.py`, `mirror.py`, `paint.py`, `balok.py`, `koin.py`) runs in the browser through [Pyodide](https://pyodide.org), so scores match the laptop version. The laptop page shows a link for the phone; open it on the phone, tap **Mode VR**, and put the phone in the cardboard headset. Camera video never leaves the laptop. Session reports are stored in the browser (IndexedDB and localStorage).

- Build locally: `python tools/build_web.py site`, then serve `site/` with any static server (`python -m http.server`), for example at `http://localhost:8000`.
- Publish for free: enable **Settings > Pages > Source: GitHub Actions**; `.github/workflows/pages.yml` publishes on every push to `main`.
- Needs internet on first load (Pyodide, NumPy, MediaPipe and the hand model come from public CDNs), and the laptop-to-phone link uses WebRTC through the free PeerJS signalling server (only connection setup passes through it; hand data goes directly between the devices). Networks that block WebRTC may not connect.
- The camera path with a real hand has not been verified yet: the browser pipeline was tested with Chrome's synthetic camera and with the demo hand.

## Run

[#run](#run)

```
python server.py --demo     # test without a webcam (a synthetic hand)
python server.py            # laptop webcam (add --cam 1 for another camera)
python server.py --https    # needed for the phone's gyroscope
```

| Device | Address |
| --- | --- |
| Laptop | http://localhost:8000/ |
| Phone | the `/phone` address printed by the server (same Wi-Fi as the laptop) |
| Report | http://localhost:8000/report |

If the phone cannot open the page, allow the firewall on a private network. Campus Wi-Fi often blocks device-to-device traffic; use a phone hotspot or the laptop's mobile hotspot instead.

Chrome and Safari only enable motion sensors over HTTPS. With `--https`, open the printed phone address and continue past the certificate warning (a self-signed certificate is created in `data/cert`). Without HTTPS, VR mode still works: swipe to look around.

## Using it

[#using-it](#using-it)

1. **Laptop.** Enter a patient code, choose an activity, set the flexibility target, and press **Start**.
2. **Phone.** Open `/phone`, put the phone in the holder, tap **VR mode** (tap twice to leave). Eye distance and lens correction are under the settings button.
3. **Finish.** A summary with automatic recommendations appears and the session is saved under `data/`. Open **Report** for charts, CSV export, and print or save as PDF.

For mirror therapy, pick the healthy side on the laptop before starting. Test the handedness first: raise your right hand and check that the label on the video says "Kanan" (right). If it is reversed, set `mirror.swap_handedness` to `true` in `config.json`.

## Configuration

[#configuration](#configuration)

All settings live in `config.json`.

| Section | What it controls |
| --- | --- |
| `targets` | Pass thresholds for flexibility, smoothness, range and speed |
| `rom` | Normative source (`reese_bandy_2002`, `aaos_1965`, `ama_1993`), `target_fraction`, `conservative` (use the lower bound of ranges such as 35 to 40 degrees) |
| `calibration` | Palm size, camera field of view, jitter and jerk limits, and an optional manual `target_flexion_deg` that overrides the table |
| `tracking` | MediaPipe model complexity, detection and tracking confidence, `use_world`, `enhance`, `grace_s` |
| `mirror` | Healthy side, tempo, repetitions per task, mirror line, handedness swap |
| `balok` | Optional defaults: `size` (`besar`, `sedang`, `kecil`) and `divider` (`rendah`, `sedang`, `tinggi`) |
| `koin` | Optional defaults: `size` (`besar`, `sedang`, `kecil`), `slot` (`lebar`, `sedang`, `sempit`) and `target` (coins) |

If the hand is often missed (for example a clawed or spastic hand), try lowering `tracking.det_conf` and `tracking.track_conf`.

## Calibration

[#calibration](#calibration)

All thresholds are starting values and must be calibrated before the scores are used to judge a patient. On the laptop page, use the baseline recording card: record 3 to 5 takes of each type (healthy open-close, healthy still, simulated jerky). Then run:

```
python tools/analyze_baseline.py
```

Copy the suggestions into `config.json` (jitter and jerk) and into `CLOSE_TH` and `OPEN_TH` in `tracker.py`. Angles now come from world landmarks, so the open-close thresholds may need a fresh calibration compared with earlier image-based values. Clinical targets must be confirmed by a physiotherapist.

## Repository structure

[#repository-structure](#repository-structure)

```
Kinetra-VR-telerehab/
├── server.py          # Web server and API (WebSocket, SSE fallback)
├── session.py         # Session state machine
├── tracker.py         # MediaPipe tracking, smoothing, joint angles
├── gestures.py        # Rule-based gesture recognition
├── evaluator.py       # Scoring, live feedback, activity definitions
├── paint.py           # Painting engine (stages, guide, accuracy, coverage)
├── mirror.py          # Mirror therapy engine
├── balok.py           # Moving blocks engine (partition, lift, count, rate)
├── koin.py            # Coins into piggy bank engine (slot, accuracy, rate)
├── grasp.py           # Shared pinch detection and coordinate helpers
├── rom_norms.py       # Normative ROM table and joint-angle helpers
├── reporting.py       # Saving sessions, recommendations, CSV
├── config.json        # All adjustable settings
├── static/            # Laptop page, phone page, report page, 3D scene (js/vr.js)
├── tools/             # analyze_baseline.py, validate_goniometer.py, make_dummy_validation.py, build_web.py
├── docs/              # Project handoff document
├── data/              # Sessions and raw recordings (local, not for GitHub)
└── *.glb              # 3D models (hand, easel, view)
```

## Questions or ideas?

[#questions-or-ideas](#questions-or-ideas)

Open an issue on the repository, or contact the maintainer, Jessie ([@jessienatash4](https://github.com/jessienatash4)).

## License

[#license](#license)

No license file has been added yet. Until one is chosen, all rights are reserved by the authors. Add a `LICENSE` file before sharing or reusing the code.

## References

[#references](#references)

- Zhang, F. et al. (2020). *MediaPipe Hands: On-device Real-time Hand Tracking.* arXiv:2006.10214.
- Casiez, G., Roussel, N. and Vogel, D. (2012). *1 Euro Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems.* CHI 2012.
- Reese, N. B. and Bandy, W. D. (2002). *Joint Range of Motion and Muscle Length Testing.*
- American Academy of Orthopaedic Surgeons (1965). *Joint Motion: Method of Measuring and Recording.*
- American Medical Association (1993). *Guides to the Evaluation of Permanent Impairment.*
