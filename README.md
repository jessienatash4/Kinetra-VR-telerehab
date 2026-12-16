# Kinetra

**Train. Practice. Recover from Home.**

Can a laptop webcam and a phone coach hand rehabilitation after a stroke, at home?

Stroke survivors often have to practise hand movements every day, but they rarely get feedback between clinic visits. Kinetra watches the hand with an ordinary webcam, tells the patient how well each movement was done, turns the exercise into a small VR game on a phone, and gives the therapist a report afterwards.

It works in four steps:

1. **Track the hand.** MediaPipe Hands finds 21 points on each hand in the webcam image. Kinetra smooths them and measures finger joint angles.
2. **Judge the movement.** The laptop scores flexibility, smoothness, speed, range of motion per joint and, for painting, line accuracy, and gives live feedback ("Too stiff", "Jerky", "Good").
3. **Play.** The phone, in a cardboard holder or on its own, shows a virtual 3D hand doing one of five activities: painting, cooking, guitar, stacking blocks, or mirror therapy.
4. **Report.** Each session is saved with automatic recommendations, charts, CSV export and a printable report for the nurse or physiotherapist.

Kinetra is a training and monitoring aid. It is not a diagnostic device.

**Learn more**

- [Project handoff document](docs/Telerehabilitation_Project_Handoff.md): system overview and technical documentation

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

The current build includes five rehabilitation activities configured in `evaluator.py`.

| Activity | Exercise interaction | Rehabilitation focus | Duration | Target repetitions |
| --- | --- | --- | ---: | ---: |
| Painting a Landscape (`Melukis Pemandangan`) | Guide the virtual brush along a curved sky line. | Fine coordination of the index finger and thumb while holding a virtual brush. | 15 min | 15 |
| Safe Cooking (`Memasak Aman`) | Stabilize the fingers on the virtual cutting board before making a cutting movement. | Grip positioning and safe cutting practice in a virtual environment. | 15 min | 15 |
| Playing Guitar (`Bermain Gitar`) | Extend the fingers to press the virtual strings. | Finger extension and range of movement across the five fingers, with wrist movement. | 10 min | 15 |
| Daily Block Stacking (`Susun Balok Harian`) | Lift a block with a stable grip and place it carefully. | Controlled lifting and placement of small objects, relevant to activities such as eating and dressing. | 12 min | 15 |
| Virtual Mirror Therapy (`Terapi Cermin Virtual`) | Move the healthy hand while the avatar mirrors the movement on the affected side. Tasks alternate between opening and closing, raising and lowering the arm, touching a target, and turning a knob. | Bilateral movement practice and observation of the affected side's response to mirrored movement. | 10 min | 20 |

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
5. **Scoring.** `evaluator.py` turns the signals into flexibility, smoothness (jitter and jerk), speed and range-of-motion scores, and a live status. `mirror.py` handles mirror-therapy repetitions, points, stars, onset latency and symmetry.
6. **Reporting.** `reporting.py` saves each session to `data/`, generates recommendations, and feeds the report page.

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
Kinetra/
├── server.py          # Web server and API (WebSocket, SSE fallback)
├── session.py         # Session state machine
├── tracker.py         # MediaPipe tracking, smoothing, joint angles
├── gestures.py        # Rule-based gesture recognition
├── evaluator.py       # Scoring, live feedback, activity definitions
├── mirror.py          # Mirror therapy engine
├── rom_norms.py       # Normative ROM table and joint-angle helpers
├── reporting.py       # Saving sessions, recommendations, CSV
├── config.json        # All adjustable settings
├── static/            # Laptop page, phone page, report page, 3D scene (js/vr.js)
├── tools/             # analyze_baseline.py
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
