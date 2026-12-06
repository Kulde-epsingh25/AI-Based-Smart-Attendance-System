# Passive PAD Integration Guide (Silent-Face-Anti-Spoofing ONNX)

This document explains why the project integrates a pretrained MiniFASNet model from **Silent-Face-Anti-Spoofing** (Minivision) rather than designing and training an anti-spoofing model from scratch.

---

## 1. Why Use a Pretrained Model Instead of Training from Scratch

Building an effective Presentation Attack Detection (PAD) model requires extensive resources and domain-specific data. Key practical and technical reasons why pretrained MiniFASNet ONNX is optimal for this project:

### A. Large, Diverse Training Dataset Requirements
- **Attack Diversity**: A robust PAD model must recognize multiple spoofing vectors (printed paper/glossy photos, replay attacks on LCD/OLED screens, eye-cutout masks). Collecting tens of thousands of consistent spoof samples manually is difficult.
- **Hardware & Lighting Variation**: The model must generalize across indoor, outdoor, and backlit lighting as well as different camera sensors. Public datasets (such as CASIA-SURF and OULU-NPU) provide large-scale multi-condition captures that are hard to replicate in a classroom setup.

### B. Overfitting Risk on Small Datasets
- Training deep anti-spoofing networks on small custom datasets (hundreds or a few thousand images) leads to severe overfitting, performing well in lab tests while failing under real classroom cameras and lighting.

### C. Optimized Lightweight Architecture (MiniFASNet)
- **MiniFASNet** variants (MiniFASNetV1, MiniFASNetV1SE, MiniFASNetV2) are specifically designed for low-latency CPU and edge inference.
- They incorporate **Squeeze-and-Excitation (SE) blocks** to emphasize discriminative texture/frequency channels.

### D. Fast CPU Inference via ONNX Runtime
- Converting MiniFASNet to **ONNX** and running it with **onnxruntime** (`CPUExecutionProvider`) achieves real-time latency (~30-80ms per face crop), integrating smoothly with the multi-threaded OpenCV camera runner without requiring a dedicated GPU.

---

## 2. Integration Architecture in This Project

To harden single-frame model predictions, the pipeline layers three safeguards:

1. **Median Temporal Voting**:
   Applies median filtering over the last 3-5 frames per tracked face (`PAD_VOTING_WINDOW`) to suppress transient frame noise.
2. **Calibrated Crop Margin (`PAD_MARGIN_RATIO = 2.7`)**:
   Uses a `2.7×` square face crop resize to `80×80` matching `2.7_80x80_MiniFASNetV2.onnx` (`models/pad/minifasnet.onnx`), plus fail-closed `LIVENESS_ENABLED` rejection if the model file is unavailable.
3. **Three-State Decision Policy**:
   - Classifies each detection into `LIVE` (eligible for attendance), `SPOOF` (rejected immediately), or `UNCERTAIN` (held for review / optional challenge).
   - Active challenges (blink/head movement) can be enabled selectively for `UNCERTAIN` cases without slowing down clear `LIVE` users.
3. **Full Event & Score Auditing**:
   Logs `live_score`, `print_score`, `replay_score`, `spoof_score`, and `attendance_logged` to SQLite (`recognition_events`) for post-hoc inspection and threshold tuning.
