# Credits: data and models used by the simulator web UI

## fNIRS recordings (sensor source "Real replay")
Read directly from the zips in `C:\Temp\serocoach_deps\fnirs` by `sim/fnirs_replay.py`. They are not modified, only filtered on the fly.

- **Tufts fNIRS to Mental Workload (fNIRS2MW) dataset.** CC BY 4.0.
  Huang Z., Wang L., Blaney G., Slaughter C., McKeon D., Zhou Z., Jacob R., Hughes M. C.:
  *The Tufts fNIRS Mental Workload Dataset & Benchmark for Brain-Computer Interfaces that Generalize*,
  NeurIPS 2021 Datasets and Benchmarks Track.
  https://tufts-hci-lab.github.io/code_and_datasets/fNIRS2MW.html
  Contents: 68 participants, prefrontal HbO/HbR at 5.2 Hz, n-back levels 0-3.
- **Prefrontal Cortex Asymmetry Modulation during Neurofeedback Training: fNIRS Dataset.** CC BY 4.0.
  Hiyama R., Hirata T., Sato H. (2025). Zenodo. https://doi.org/10.5281/zenodo.15022477
  Contents: HOT-2000 2-channel wearable headset at 10 Hz.
  Signals: HbT at SD 3 cm / 1 cm left and right, pulse rate, accelerometer and gyro.

The derived load, stress and asymmetry values are the simulator's own estimates. They are not the authors' results.
The load model's held-out accuracy is in `sim/fnirs_model.json` (`cv`).

## Eye tracking
- MediaPipe Tasks Vision and the `face_landmarker.task` model (Google), Apache License 2.0.
  Served locally from `/deps/vision/`.
- Iris reference diameter of 11.7 mm: the commonly used mean human horizontal visible iris diameter.
  MediaPipe Iris uses the same value.
- One-Euro filter: Casiez G., Roussel N., Vogel D., *1€ Filter*, CHI 2012.

## Test assets
- `sim/tests/assets/face_conrad.jpg`: NASA portrait of Charles Conrad (S64-31465), public domain, via Wikimedia Commons.
  It is used only to build the fake webcam video for `uitest_eyetrack.py`.
