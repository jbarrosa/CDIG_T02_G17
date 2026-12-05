# An IEEE 802.11a/g/p OFDM Receiver for GNU Radio — with the ADALM-Pluto

The goal of this project is to implement and test an IEEE 802.11a/g/p OFDM receiver with the **ADALM-Pluto** and
**GNU Radio**, following the paper *"An IEEE 802.11a/g/p OFDM Receiver for GNU Radio"* (Bloessl et al., 2013). We used
the **current version** of the `gr-ieee802-11` module (branch `maint-3.10`, GNU Radio 3.10.9.2). Throughout the wiki we
point out where the current code differs from the code described in the paper.

| Week | Topic | Paper section |
|---|---|---|
| [Week 1](#week-1--80211a-parameters-and-frame-detection) | 802.11a parameters, tags and frame detection | 2.1, 2.2 |
| [Week 2](#week-2--ofdm-sync-short) | OFDM Sync Short | 2.2 |
| [Week 3](#week-3--ofdm-sync-long-and-frequency-offset-correction) | OFDM Sync Long and frequency offset correction | 2.3 |
| [Week 4](#week-4--symbol-alignment-section-24) | Symbol alignment | 2.4 |
| [Week 5](#week-5--phase-offset-correction-section-25) | Phase offset correction | 2.5 |
| [Week 6](#week-6--ofdm-equalize-symbols-and-the-signal-field) | Equalization and the SIGNAL field | 2.6, 2.7 |
| [Week 7](#week-7--decoding-the-payload-section-28) | Decoding the payload | 2.8 |
| [Week 8](#week-8--tests-with-the-pluto-and-new-blocks) | Tests with the Pluto, new blocks | 8 |

---

# Week 1 — 802.11a parameters and frame detection

## 1. 802.11a OFDM parameters

| Parameter | Value | Notes |
|---|---|---|
| Channel bandwidth | 20 MHz | 10 MHz in 802.11p |
| Sub-carrier spacing | 312.5 kHz | 20 MHz / 64 |
| FFT/IFFT size | 64 | |
| Data sub-carriers | 48 | |
| Pilot sub-carriers | 4 | Positions −21, −7, 7 and 21 |
| Unused sub-carriers | 12 | DC (0) + 11 guard (−32…−27 and 27…31) |
| Sampling rate | 20 Msps | One sample every 50 ns |
| Useful symbol duration | 3.2 µs | 64 samples |
| Cyclic prefix (CP) | 0.8 µs | 16 samples |
| Full OFDM symbol | 4 µs | 80 samples (16 + 64) |

**Why some sub-carriers are unused, and where they are:**
- **DC (sub-carrier 0):** left empty because direct-conversion receivers, like the Pluto, have a DC offset and local
  oscillator leakage exactly at zero frequency. In our spectrum captures a thin line appears at the centre of the
  channel: that is this offset.
- **Guard bands at the edges (11 sub-carriers):** leave a margin to the neighbouring channels, so that the spectral
  mask can be met with realisable analog filters.

**Channels:** 802.11a uses the 5 GHz band and 802.11g the 2.4 GHz band, with the same OFDM physical layer. The centre
frequency of each channel is 2407 + 5·channel MHz (2.4 GHz) or 5000 + 5·channel MHz (5 GHz). In our tests we used
**channel 11 (2462 MHz)** and **channel 48 (5240 MHz)** of our router.

**Modulations and rates (20 MHz):**

| Rate | Modulation | Code rate | Data bits per symbol (N_DBPS) |
|---|---|---|---|
| 6 / 9 Mb/s | BPSK | 1/2 / 3/4 | 24 / 36 |
| 12 / 18 Mb/s | QPSK | 1/2 / 3/4 | 48 / 72 |
| 24 / 36 Mb/s | 16-QAM | 1/2 / 3/4 | 96 / 144 |
| 48 / 54 Mb/s | 64-QAM | 2/3 / 3/4 | 192 / 216 |

**Preamble (16 µs, 320 samples):**

```
|<------------ STS: 8 µs ------------>|<------------- LTS: 8 µs ------------->|<- SIGNAL ->|<- data ...
| s | s | s | s | s | s | s | s | s | s |  GI2  |      LT       |      LT       |
 10 × 16 samples (0.8 µs each)          32 sam.     64 samples      64 samples
```

- **STS (Short Training Sequence):** a 16-sample pattern repeated 10 times. It uses only 12 of the 64 sub-carriers
  (one in every four), which is why it repeats every 16 samples. It is used to **detect the frame** and estimate the
  **coarse CFO**.
- **LTS (Long Training Sequence):** a guard interval (GI2, 32 samples) and two copies of a 64-sample LT symbol, with
  the 52 sub-carriers filled with known values. It is used for **exact alignment**, the **fine CFO** and **channel
  estimation**.

## 2. Section 2.1 — Overview and tags

**Where are the tags?** A *tag* is a label attached to one specific sample of the stream, with a key and a value, that
travels with that sample through the following blocks. In the receiver, tags tell the blocks where each frame starts
and carry information about it:

| Block that creates the tag | Key | Where it is | Value |
|---|---|---|---|
| WiFi Sync Short | `wifi_start` | Sample where the frame was detected | Coarse CFO (rad/sample) |
| WiFi Sync Long | `wifi_start` | First sample of the LTS (exact start) | Total CFO (coarse + fine) |
| WiFi Frame Equalizer | several | Start of the frame | Encoding, length, SNR, CFO… |

> **Paper vs. current code:** in the paper, the tags with the encoding and the length were created by the *OFDM Decode
> Signal* block. That block no longer exists: decoding the SIGNAL field was merged into the *WiFi Frame Equalizer*.

Besides tags, the receiver uses **messages** (PDUs): once a frame is decoded it is no longer a stream but a message,
which goes to Wireshark and to the console. The paper also mentions **VOLK**, the library that speeds up operations
with SIMD instructions; we ran `volk_profile` during installation to pick the fastest version of each operation for our
processor.

**Result:** we placed a *Tag Debug* block at the output of Sync Short and another at the output of Sync Long:

![wifi_start tags from Sync Short and Sync Long](images/w1_tags.png)

*Figure 1 – `wifi_start` tags (threshold 0.68, channel 11).*

The values are in rad/sample; multiplying by f_s/2π ≈ 3.18 × 10⁶ gives CFOs between about −3 and +27 kHz. The
standard allows ±20 ppm per device, so between a transmitter and a receiver the offset can reach ±40 ppm, about
±98 kHz at 2.46 GHz (the Pluto is not an 802.11 device, so its own oscillator tolerance is a separate figure). Each
frame has its own value because it comes from a different device. Most Sync Short tags are exactly 43200 samples apart
(`MAX_SAMPLES`): each frame was copied whole. At the output of Sync Long the spacing is smaller (~34100) because the
block removes the CP of each symbol. The first two Sync Long tags (642944 → 645632) are only 2688 samples apart: a
second frame was detected while the first was still being copied, which the `MIN_GAP` mechanism allows (Week 2).

## 3. Section 2.2 — Frame detection

**Blocks that compute the autocorrelation:** `Delay` (16) → `Complex Conjugate` → `Multiply` (with the current
signal) → `Moving Average` (N_win = 48) → `Complex to Mag`:

```math
a[n] = \sum_{k=0}^{N_{win}-1} s[n-k] \cdot s^*[n-k-16]
```

**Blocks that compute the power:** `Complex to Mag^2` → `Moving Average` (N_win + 16 = 64):

```math
p[n] = \sum_{k=0}^{N_{win}+15} |s[n-k]|^2
```

The `Divide` block gives the normalised autocorrelation:

```math
c[n] = \frac{|a[n]|}{p[n]}
```

During the STS the signal repeats every 16 samples, so s[n] ≈ s[n−16] and c[n] forms a **plateau**. Outside the STS the
signal does not repeat and c[n] stays low.

> **Paper vs. current code:** in the paper the power is summed over the same window N_win, and the plateau gets close
> to 1. In the current code the power is summed over N_win + 16 samples (every sample that enters the
> autocorrelation), so the maximum of c[n] is **N_win/(N_win + 16) = 48/64 = 0.75**. This is why the default threshold
> is 0.56 and not a value close to 1.

**A plot like the paper's Figure 2:** we connected a *QT GUI Time Sink* (4000 points = 200 µs, trigger at 0.4) to the
output of `Divide`, with real frames from the router:

![c[n] with N_win = 48](images/w1_window48.png)

*Figure 2 – c[n] while receiving a real frame (N_win = 48, channel 11).*

c[n] rises at 20 µs (the trigger point), holds a plateau of ~0.73 (close to the theoretical maximum of 0.75) and drops
about 8 µs later, the duration of the STS. During the LTS and the data it stays at ~0.1–0.2.

### Effect of changing N_win

We changed `window_size` (N_win), keeping the power window at N_win + 16:

| N_win | Theoretical maximum N_win/(N_win+16) | Measured plateau | Theoretical duration of the top (145 − N_win samples) | Detected with threshold 0.56? |
|---|---|---|---|---|
| 16 | 0.50 | ~0.50 | 129 samples (6.5 µs) | **No** (below the threshold) |
| 48 | 0.75 | ~0.73 | 97 samples (4.9 µs) | Yes |
| 96 | 0.86 | ~0.85 | 49 samples (2.5 µs) | Yes |

![N_win = 16](images/w1_window16.png)
![N_win = 96](images/w1_window96.png)

*Figures 3 and 4 – c[n] with N_win = 16 (top) and N_win = 96 (bottom).*

- **Small window (16):** c[n] rises and falls quickly (flat, wide top), but the maximum is 0.5, below the 0.56
  threshold. With the default threshold, the receiver stops detecting frames. The window and the threshold cannot be
  chosen independently.
- **Large window (96):** the maximum rises to ~0.85 and c[n] is "cleaner" (averaging more products reduces the noise),
  but the rise and fall are slower and the top is narrow. The maximum is only reached while the whole window
  (N_win + 16 samples) is inside the 160 samples of the STS. For N_win > 144 the plateau disappears.
- **N_win = 48** is a compromise: a plateau that is high enough, wide and not very noisy.

### Signals that are not Wi-Fi

With the Time Sink running, events like this one appeared often:

![~80 µs event](images/w1_ble.png)

*Figure 5 – ~80 µs event with c[n] mostly between 0.4 and 0.65, with dips to ~0.33 and peaks to ~0.71 (channel 11).*

A Wi-Fi frame gives a short (~8 µs), smooth plateau; here c[n] stays high for **~80 µs**. This matches the duration of
an empty **Bluetooth Low Energy (BLE)** packet, which also uses the 2.4 GHz band. A narrowband signal barely changes in
16 samples, so s[n] ≈ s[n−16] and the autocorrelation "mistakes" it for an STS. This effect is analysed in Week 2.

---

# Week 2 — OFDM Sync Short

## What does the block do?

*WiFi Sync Short* (*OFDM Sync Short* in the paper) detects the start of each frame and lets the samples through to the
rest of the receiver. It has three inputs: the samples delayed by 16, the complex autocorrelation a[n] (port `abs`)
and c[n] (port `cor`). It works with two states:

- **SEARCH:** discards samples until c[n] stays above `threshold` for `min_plateau + 1` consecutive samples (3 by
  default). At that point it:
  - estimates the **coarse CFO** from the angle of a[n]: `d_freq_offset = arg(a[i]) / 16`;
  - adds a `wifi_start` tag with that value;
  - moves to the COPY state.
- **COPY:** copies the samples to the output, with the coarse CFO already corrected
  (`out[o] = in[o] · exp(−j · d_freq_offset · d_copied)`).
  - After `MAX_SAMPLES` = 540 × 80 = 43200 samples it returns to SEARCH (the block does not know the frame length).
  - If another plateau appears more than `MIN_GAP` = 480 samples later, it treats it as a new frame.

> **Paper vs. current code:**
> - In the paper, the block only detected the frame, and the whole CFO was computed in Sync Long. In the current code
>   the coarse part moved to Sync Short, reusing the angle of a[n] that is already computed. This is why the `abs` port
>   exists.
> - In the paper, while copying a frame the block did not look for another one, so it missed the CTS that comes right
>   after an RTS. In the current code, `MIN_GAP` allows a new frame to be detected in the middle of a copy. Our
>   Wireshark captures (Week 6) show complete RTS/CTS pairs, which confirms this improvement.

## Meaning of the thresholds

- **`threshold` (0.56):** the level of c[n] above which we assume there is a signal with a 16-sample period (an STS).
  Since the maximum is 0.75 and the noise enters the power, the plateau sits at c ≈ 0.75 · SNR/(1 + SNR). For the
  average plateau to exceed 0.56, SNR ≳ 4.7 dB is needed. This is an average: c[n] fluctuates around it, so some frames
  are still detected at a lower SNR (in the loopback of Week 7, at 3 dB, whose SNR is also defined over the whole band
  and not only the 52 occupied sub-carriers).
- **`min_plateau` (2):** requires 3 consecutive samples above the threshold, so isolated noise peaks do not trigger it.

## Effect of changing the threshold

For **30 seconds** per value, we counted the detections (`wifi_start` tags from Sync Short) and the frames decoded with
a correct CRC (`new mac frame`). Original block, N_win = 48, `min_plateau` = 2, channel 11, gain 30 dB.

| Threshold | Detections | Valid frames | Detections without a valid frame | % of detections giving a frame | Detections/s | Frames/s |
|---:|---:|---:|---:|---:|---:|---:|
| 0.30 | 8384 | 102 | 8282 | 1.2 % | 279.5 | 3.4 |
| 0.56 | 1556 | 256 | 1300 | 16.5 % | 51.9 | 8.5 |
| 0.70 | 282 | 232 | 50 | 82.3 % | 9.4 | 7.7 |
| 0.80 | 0 | 0 | 0 | — | 0 | 0 |

- **0.30:** the block triggers ~280 times per second, mostly on noise or on signals that are not Wi-Fi. Only 1.2 % of
  the detections give a frame. And **fewer** frames are received than at 0.56. A likely cause: with such a low
  threshold, noise *inside* a real frame triggers a new detection once `MIN_GAP` has passed, which places a new
  `wifi_start` tag in the middle of the frame and cuts it.
- **0.56 (default):** gives the most frames received, but 5 out of 6 detections do not give a valid frame. These are
  not all noise: they also include 802.11n frames, which are detected but cannot be decoded (Week 8), and frames
  damaged by USB overflows.
- **0.70:** detections without a valid frame drop from 1300 to 50, while the valid frames drop by only ~9 %.
- **0.80:** no detections, as the theory predicts: with N_win = 48, c[n] cannot exceed 0.75.

The threshold is a trade-off between **sensitivity** and **false alarms**. A threshold that is too low does not
increase the frames received: it reduces them. The four runs were made at different times with live traffic, so small
differences between them (such as the ~9 % at 0.70) are within the variation of the traffic itself.

## Limitations and a case where it fails

**Narrowband signals (the case we observed).** Detection only checks whether the signal repeats every 16 samples, and
any narrowband signal (a tone, or Bluetooth Low Energy) also meets that condition. With the threshold at 0.56 we saw,
in the Sync Short *Tag Debug*, groups of detections just over `MIN_GAP` apart, for example at offsets
1330798 → 1331321 → 1331802 (gaps of 523 and 481 samples), with "estimated" CFOs of 150 to 480 kHz, far above what is
possible between Wi-Fi devices. It is the same long signal (the ~80 µs events of Figure 5) triggering the block over
and over, whenever `MIN_GAP` allows it. With the threshold between 0.68 and 0.70 most of these triggers disappear (the
c[n] of BLE stays mostly below ~0.65, with occasional peaks to ~0.71), as shown by Figure 1 (0.68) and the table above
(0.70).

**Other limitations:**

| Limitation | Consequence |
|---|---|
| Low SNR | Below ~4–5 dB the average plateau does not reach 0.56 and most frames are not detected |
| Frames very close together | A frame starting less than ~`MIN_GAP` samples after another is not detected; neither is a frame with a power similar to one already being copied |
| Fixed `MAX_SAMPLES` | Frames longer than ~540 symbols are cut (with BPSK 1/2, from ~1600 bytes) and the CRC fails |
| Coarse CFO | Estimated from a single value of a[n] and only covers ±f_s/32 = ±625 kHz at 20 Msps |
| Fixed threshold | In the original block the threshold is only read at start-up; moving the slider while the flowgraph runs has no effect |

The last limitation led us to write the **Sync Short RT** block (Week 8), which lets the threshold be changed in real
time.

---

# Week 3 — OFDM Sync Long and frequency offset correction

## 1. OFDM Sync Long

OFDM Sync Long performs fine frequency offset correction and symbol alignment. For each frame tagged by Sync Short it:

1. correlates the first `sync_length` (default 320) samples with the 64-sample LT pattern (matched filter);
2. searches for two correlation peaks 64 samples apart, which give the exact frame start and the fine frequency offset;
3. outputs the two LT symbols and the data symbols without cyclic prefix (64 samples per symbol), corrected for the
   frequency offset.

## 2. Frequency offset correction

A signal with period L received with a carrier frequency offset (CFO) shows a phase rotation of ω·L between two
repetitions. The offset is therefore estimated as

  ω̂ = arg( Σ s[n] · s*[n−L] ) / L

and corrected by multiplying the samples by e^{−jω̂n}. The estimate is unambiguous only for |ω·L| < π, i.e.
|Δf| < fs / (2L). The receiver uses two stages:

| Stage | Training field | L | Range at 20 Msps | Implementation |
|---|---|---|---|---|
| Coarse | STS | 16 | ±625 kHz | `sync_short.cc`: `d_freq_offset = arg(in_abs[i]) / 16`, applied in the COPY state |
| Fine | LTS | 64 | ±156 kHz | `sync_long.cc`, `search_frame_start()`: `arg(first * conj(second)) / 64`, applied in the COPY state |

The residual phase is tracked per symbol from the pilots in the Frame Equalizer (Week 5).

> **Paper vs. current code:** in the paper the whole CFO was estimated in Sync Long, from the STS. The current code
> splits it into the two stages above (see Week 2).

**Parameters that can be varied:** the lag L (accuracy versus range), the averaging window `window_size` (noise of the
estimate), the point of the plateau at which a[n] is read, the use of one or both stages, and `sync_length`.

## 3. The delayed input

Sync Long can only locate the frame start after it has correlated all `sync_length` samples, but samples consumed in
GNU Radio cannot be read again. The block therefore also receives the same stream delayed by `sync_length` samples:
the undelayed input is used to find the peaks, and the delayed input, which still points to the start of the search
window, is used to output the frame from its first sample.

If the delay differs from `sync_length` by d samples, every FFT window is shifted by d samples. A window starting
inside the cyclic prefix (0 < d ≤ 16) adds a linear phase across the sub-carriers. The LTS-based channel estimate
removes it from the data sub-carriers, but the common phase β is computed from the raw pilots before equalization
(Week 5), and for some shifts the linear phase makes the four pilots cancel (see 4.3). A window extending into the
previous or next symbol causes inter-symbol interference. If
`sync_length` is reduced together with the delay, the second LT peak may fall outside the search window.

## 4. Experiments

### Method

- **Test bench:** `loopback_flat.grc`. The gr-ieee802-11 transmitter (`wifi_loopback.grc`) feeds a Channel Model,
  followed by the receiver chain of `wifi_rx.grc` with all parameters exposed.
- **Signal:** BPSK 1/2, 10-byte payload (38-byte MAC frame, 14 OFDM symbols), one frame every 300 ms, SNR 15 dB
  (loopback default).
- **Runs:** each run lasted 30 s (95–98 frames).
  - Frames sent = last MAC sequence number + 1.
  - Frames decoded = frames that passed the CRC (`new mac frame` lines from Parse MAC).
- **Automation:** CFO, delay offset and `sync_length` were set as GRC Parameter blocks and swept with
  `week3_sweep.py`; raw data is in `week3_results.csv` and the logs in `logs/`.
- **Reference:** all other parameters at their defaults (CFO 0, delay = `sync_length` = 320) gave 95/95 frames decoded.

### 4.1 CFO range

| CFO (kHz) | −800 | −650 | −600 | −400 | −200 | 0 | 200 | 400 | 600 | 650 | 800 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Decoded (%) | 0 | 0 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 0 | 0 |

All frames are decoded up to ±600 kHz and none from ±650 kHz. The measured limit lies between these two points,
consistent with the theoretical range of the coarse estimator, fs/32 = ±625 kHz. Beyond it the phase of the
autocorrelation wraps and the estimated offset is wrong by 2π/16 rad per sample.

### 4.2 CFO estimation accuracy

Coarse estimate read from the `wifi_start` tag of Sync Short (Tag Debug), converted with f = value · fs / 2π and
averaged over all frames of the run.

| Applied CFO (kHz) | Estimated CFO (kHz) | Error (kHz) | Frames (tags) |
|---|---|---|---|
| 0 | −0.1 | −0.1 | 96 |
| 100 | 99.2 | −0.8 | 96 |
| 300 | 300.1 | +0.1 | 96 |
| 600 | 599.6 | −0.4 | 95 |

The mean error of the coarse estimate is below 1 kHz over the whole range, i.e. below 0.3% of the sub-carrier spacing
(312.5 kHz). The remaining error is far inside the ±156 kHz range of the fine (LTS) stage, which removes it. About one
tag was produced per frame, so there were practically no false detections. Only the mean was evaluated; the per-frame spread of the
estimate was not measured.

### 4.3 Delay different from `sync_length`

`sync_length` = 320, delay = 320 + d.

| d (samples) | −32 | −16 | −4 | 0 | 4 | 8 | 12 | 16 | 20 | 32 |
|---|---|---|---|---|---|---|---|---|---|---|
| Decoded (%) | 0 | 0 | 100 | 100 | 100 | 0 | 100 | 0 | 56 | 37 |

- **Small offsets** (−4, 0, 4 and 12) do not affect decoding, and d = −32, which moves the FFT window into the
  following symbol, causes total loss.
- **d = 20 and 32.** These move the window 4 and 16 samples into the previous symbol, yet still decode 56% and 37% of
  the frames.
- **d = 8, 16 and −16: the pilots cancel.** d = 8 and 16 lie within the cyclic prefix, but fail completely; the same
  result was obtained in an independent simulation with different frames and noise. The run at d = 8 was repeated with
  logging enabled in the Frame Equalizer, which reports every SIGNAL field it decodes (Decode MAC only logs frames that
  already passed the CRC). The SIGNAL field was decoded in 44 of 98 frames, but no payload passed the CRC, against 99
  SIGNAL fields and 98 payloads at d = 4.

  The cause is the common phase β (Week 5). A shift of d samples gives sub-carrier k the phase 2πkd/64, and β is
  computed from the sum of the four pilots (k = ±7, ±21) **before** equalization. With the pilot polarity removed, the
  sum is proportional to cos(7θ) + cos(21θ), with θ = 2πd/64, which is exactly zero at d = ±8 and ±16. β is then set
  only by the noise, and every symbol gets a random rotation:

  | Shift d | 0 | ±4 | ±8 | 12 | ±16 |
  |---|---|---|---|---|---|
  | Normalised pilot sum | 1.00 | 0.65 | 0 | 0.27 | 0 |
  | Decoded (%) | 100 | 100 | 0 | 100 | 0 |

  A random rotation still leaves the single BPSK SIGNAL symbol correct about half of the time (44 of 98), but no
  payload survives a random rotation on every symbol. Because the mechanism is deterministic, it also repeated in the
  independent simulation. The same effect explains the Stream to Vector results of Week 4.

### 4.4 `sync_length` (delay = `sync_length`)

| sync_length | 160 | 200 | 220 | 240 | 320 | 480 |
|---|---|---|---|---|---|---|
| Decoded (%) | 54 | 0 | 0 | 100 | 100 | 100 |

- **Geometry of the search window.** Sync Short triggers about 23 samples after the start of the STS, and the second
  LT copy starts 256 samples after the frame start, i.e. about 233 samples after the tag. The search window must
  contain this peak, so 200 and 220 fail and 240 (the paper's value) or more decode all frames.
- **sync_length = 160.** It still decodes 54% of the frames, although on average neither LT peak fits in the window
  (the ~23 samples between the frame start and the tag is an average, and varies from frame to frame).
- **Larger values.** They only increase latency.

---

# Week 4 — Symbol alignment (Section 2.4)

### How is symbol alignment done?

Each OFDM symbol has 80 samples: 16 of CP and 64 of data. The goal is to know exactly where each symbol starts, so the
CP can be removed and the FFT gets blocks of 64 samples. This is done in **OFDM Sync Long** using the LTS, which has a
32-sample GI2 followed by two copies of the 64-sample LT pattern.

1. The first N_preamble samples after the Sync Short tag are correlated with the LT pattern (matched filter).
2. The output has two narrow peaks, one at the start of each LT copy, 64 samples apart.
3. The largest peaks are chosen (eq. 6) and the start of the first data symbol is computed (eq. 7).
4. From there, the block outputs only the 64 samples without CP for each symbol. The first sample carries a tag.

> **Paper vs. current code:** the current block looks for two peaks 64 samples apart and uses the **first** one, so
> that it also outputs the two LTs for channel estimation (Week 6). The result is the same, because
> min + 128 = max + 64.

### Why is matched filtering used for alignment but not for detection?

- **Cost:** detection runs on every sample, continuously.
  - Autocorrelation costs about 1 multiplication per sample.
  - A matched filter costs 16 to 64 multiplications per sample.
  - In alignment, the filter only runs over a few hundred samples per frame, so the cost is acceptable.
- **CFO:** autocorrelation compares the signal with itself, so the CFO only changes its phase. A matched filter
  compares with the ideal pattern, and with CFO the peak degrades. In Sync Long the coarse CFO has already been
  corrected.
- **Precision:** autocorrelation gives a wide plateau, good for saying "there is a frame". A matched filter gives
  one-sample peaks, needed for exact alignment.

### Code that implements equation 6

Equation 6: N_P = argmax3_n | Σ_{k=0}^{63} s[n+k] · LT*[k] |

In `sync_long.cc` (simplified excerpts):

```cpp
// matched filter with the 64 LT coefficients
d_fir(gr::filter::kernel::fir_filter_ccc(LONG))

// SYNC state: correlation of the first SYNC_LENGTH samples
d_fir.filterN(d_correlation, in, std::min(SYNC_LENGTH, std::max(ninput - 63, 0)));
d_cor.push_back(std::pair<gr_complex, int>(d_correlation[i], d_offset));

// search_frame_start(): argmax, sorting by |correlation|
d_cor.sort(compare_abs);
// looks among the 4 largest for a pair with diff == 64
d_frame_start = min(get<1>(vec[i]), get<1>(vec[k]));
```

### Why is 64 added in expression 7?

The matched-filter peak appears at the **start** of each LT copy. The last peak, max(N_P), therefore marks the start of
the second copy. That copy has 64 samples, so the LTS ends 64 samples later, which is where the next symbol starts:

  n_P = max(N_P) + 64

### What does the Stream to Vector block do?

It groups every 64 consecutive samples into a **vector of 64 complex values**, i.e. one OFDM symbol per item. This way:

- the **FFT (64)** block, which works on vectors of 64, receives a whole symbol at a time;
- the following blocks work symbol by symbol.

Stream to Vector always groups in 64s and does not know where symbols start. So Sync Long must always produce a
multiple of 64 samples per frame. When the next frame arrives, it pads the last vector with zeros; without this, a
symbol would be split across two vectors.

## Experiments

### Method

- **Test bench:** `loopback_flat.py` (gr-ieee802-11 transmitter → Channel Model → receiver chain of `wifi_rx.grc`),
  run without GUI on GNU Radio 3.10.9. BPSK 1/2, 10-byte payload, one frame every 300 ms, SNR 15 dB.
- **Runs:** 30 s per run, 98 frames sent (MAC sequence numbers 0–97); a frame counts as decoded if it passes the CRC.
- **Stream to Vector test:** a Delay of k samples was inserted between Sync Long and Stream to Vector (`run_case.py`
  `--s2v-delay`).
- **Matched filter test:** the output of Sync Short for one frame (20 dB SNR, 30 kHz CFO) was filtered with a FIR
  matched filter whose taps are the conjugated, time-reversed 64-sample LT pattern.

### 1. Matched filter and equations 6–7

![Matched filter](images/week4_matched_filter.png)

*Figure 6 – Output of the LT matched filter for one frame, starting at the Sync Short tag.*

| Quantity | Value (samples after the Sync Short tag) |
|---|---|
| Three largest peaks, N_P | 105, 169, 233 |
| Spacing between peaks | 64, 64 |
| n_P = max(N_P) + 64 | 297 |
| Start of the frame (STS) | −23 (the tag is set 23 samples after the frame starts) |

- **The peaks.** The two largest peaks (169 and 233) mark the start of the two LT copies. The third, about half as
  high (105), comes from the 32-sample GI2, which is the second half of the LT pattern and therefore matches half of
  the filter.
- **Equation 7.** n_P lies exactly 320 samples (the preamble length) after the start of the frame, i.e. at the first
  sample of the SIGNAL symbol.
- **Whole received stream.** Applying the same procedure to it gives n_P 3 samples before the true SIGNAL start of
  the transmitted signal, well inside the 16-sample cyclic prefix.

### 2. Stream to Vector alignment

Each 64-sample vector must contain exactly one OFDM symbol (the cyclic prefix has already been removed by Sync Long).

| Delay k before Stream to Vector (samples) | 0 | 1 | 2 | 8 | 32 | 64 |
|---|---|---|---|---|---|---|
| Decoded (%) | 100 | 34 | 44 | 0 | 0 | 100 |

![FFT of the LTS, aligned and shifted](images/week4_stream_to_vector.png)

*Figure 7 – Channel estimate from the LTS (left) and its phase per sub-carrier (right), with the vectors aligned and shifted by one sample.*

- **k = 64.** It shifts the stream by exactly one vector, so symbol and vector boundaries still coincide and all
  frames decode: Stream to Vector only needs the alignment modulo 64.
- **0 < k < 64.** A shift adds a linear phase across the sub-carriers. The measured slope for a 1-sample shift is
  0.0982 rad per sub-carrier, equal to the theoretical 2π/64. The LTS-based channel estimate removes this phase from
  the data sub-carriers, because the LTS vectors are shifted in the same way. But, as in Week 3, the common phase β is
  computed from the raw pilots, whose sum shrinks with the shift: its normalised magnitude is 0.15 at k = 1, 0.18 at
  k = 2 and 0 at k = 8. With a small pilot sum, β is dominated by noise. This matches the results, including the
  increase from 34 % (k = 1) to 44 % (k = 2). The k samples of the neighbouring symbol also add interference, but at
  1 sample it is about 18 dB below the signal, too little on its own to break BPSK 1/2 at 15 dB (Week 7).
- **Effect of k.** At 15 dB SNR, 1–2 samples still let 34–44% of the frames through; at 8 samples, where the pilot sum
  is zero, no frame is decoded.

**Channel estimate check (aligned case):** the magnitude of the estimated channel varies by 6% (std/mean) across
sub-carriers, and the estimates from the two LT copies have a correlation of 0.992, as expected for a flat channel.

---

# Week 5 — Phase offset correction (Section 2.5)

This week we studied the phase correction done in the Frame Equalizer block (OFDM Equalize Symbols in the paper), read
the code that implements it, and identified which values are changed.

### Why do you need to correct the phase?

After the FFT, each sub-carrier holds one constellation point, and in BPSK and QPSK the information is in the phase of
that point. We identified two causes of phase rotation:

- **Timing error / sampling clock:** the sender's and receiver's clocks are not identical and symbol alignment is not
  perfect. A time offset τ appears after the FFT as a phase e^(−j2πkτ/64) on sub-carrier k, linear in frequency, which
  grows from symbol to symbol as the clocks drift.
- **Residual CFO:** what is left over from the Sync Short and Sync Long corrections rotates every sub-carrier by the
  same angle, which also grows with each symbol.

Without correction, the constellation keeps rotating over the frame until points cross the decision boundary. That is
why the correction is done on every symbol and not only on the preamble.

The correction uses the 4 pilot sub-carriers (−21, −7, +7, +21; indices 11, 25, 39, 53 after fftshift), which carry
known BPSK values, (1, 1, 1, −1), multiplied by a polarity that changes from symbol to symbol (a 127-value sequence).
The block therefore needs the symbol index within the frame, which it gets from the `wifi_start` tag set by Sync Long.

### Code that estimates the phase offset

We found the estimation in `lib/frame_equalizer_impl.cc`, in `general_work()`:

- **Start of frame:** on the `wifi_start` tag, the block sets `d_current_symbol = 0` and computes `d_epsilon0` from
  the CFO carried by the tag.
- **Pilot polarity** for the current symbol (symbols 0 and 1 are the two LTs):

  ```cpp
  gr_complex p = equalizer::base::POLARITY[(d_current_symbol - 2) % 127];
  ```

- **Common phase β:** sum of the 4 pilots with the polarity removed.

  ```cpp
  beta = arg((current_symbol[11] * p) + (current_symbol[39] * p) +
             (current_symbol[25] * p) + (current_symbol[53] * -p));
  ```

- **Drift (`er`):** phase difference between this symbol's pilots and the previous symbol's (`d_prev_pilots`),
  converted into clock error and filtered with `alpha = 0.1`.

  ```cpp
  double er = arg((conj(d_prev_pilots[0]) * current_symbol[11] * p) + ... );
  er *= d_bw / (2 * M_PI * d_freq * 80);
  d_er = (1 - alpha) * d_er + alpha * er;
  ```

> **Paper vs. current code:** the paper describes a linear regression over the phase of the 4 pilots (slope = timing
> error, intercept = common phase). The current code separates the two parts: the common phase comes from β and the
> slope comes from a model, because the same oscillator generates the carrier and the sampling clock, so
> ε = Δf / f_carrier is already known from the CFO. This is also why the block needs the carrier frequency
> (`d_freq`), and why a wrong `frequency` in the loopback example broke the constellation (see Week 8, *Problems*).

### Which values are changed?

The values changed are the 64 complex values of the current symbol in the frequency domain (the FFT output). Each is
multiplied by a complex number of magnitude 1, so only the phase changes:

1. **Sampling clock correction:** a phase ramp linear in the sub-carrier (i − 32), which grows with the symbol index.

   ```cpp
   current_symbol[i] *= exp(gr_complex(0, 2 * M_PI * d_current_symbol * 80 *
                                          (d_epsilon0 + d_er) * (i - 32) / 64));
   ```

2. **Common phase correction:** the same rotation −β on every sub-carrier.

   ```cpp
   current_symbol[i] *= exp(gr_complex(0, -beta));
   ```

The magnitude is not changed here; it is corrected by the channel estimation (Week 6).

## Experiments

### Method

- **Test bench:** `loopback_flat.py` (gr-ieee802-11 transmitter → Channel Model → receiver), run without GUI on GNU
  Radio 3.10.9. BPSK 1/2, SNR 15 dB, one frame every 300 ms, 30 s per run (98 frames sent).
- **Payload:** 1500 bytes (511 OFDM symbols), so that phase errors accumulate over a long frame.
- **Clock offset:** set with the Channel Model's timing offset, ε = 1 + ppm · 10⁻⁶.
- **Carrier offset:** where stated, a CFO was added as well.
- **Counting:** a frame counts as decoded if it passes the CRC. The Frame Equalizer's log was enabled to count the
  SIGNAL fields decoded, which shows whether a frame fails at the SIGNAL field or in the payload.
- **Code variants:** the receiver was rebuilt (1) without the common phase correction (`exp(-j·beta)` line commented
  out) and (2) without the sampling clock correction (`(d_epsilon0 + d_er)` line commented out). It was then restored
  and the reference rerun: 98/98.

### 1. Clock offset only (no CFO)

| Clock offset (ppm) | −40 | −20 | −10 | 0 | 10 | 15 | 20 | 40 | 80 | 100 |
|---|---|---|---|---|---|---|---|---|---|---|
| Decoded (%) | 0 | 0 | 100 | 100 | 100 | 48 | 0 | 0 | 0 | 0 |

- **SIGNAL field versus payload.** At 20 ppm the SIGNAL field was decoded in every frame (99/99) but no payload
  passed the CRC. With a 10-byte payload, 20 ppm decodes 100%. The loss is therefore caused by the timing error that
  accumulates over the long frame, not by the preamble.
- **Accumulated drift.** A clock offset of ε shifts the sampling instant by ε · 80 samples per symbol. Over 511
  symbols this reaches 0.41 samples at 10 ppm, 0.61 at 15 ppm and 0.82 at 20 ppm.
- **Phase on the outermost data sub-carrier (k = 26).** The resulting phase error at the end of the frame is
  2π · 26 · Δ / 64: 1.05 rad at 10 ppm, 1.57 rad (π/2) at 15 ppm and 2.09 rad at 20 ppm. BPSK decisions fail beyond
  π/2, which agrees with the trend measured (100% at 10 ppm, 48% at 15 ppm and 0% at 20 ppm). At 15 ppm only the last
  symbols of the outermost sub-carriers reach π/2, so the noise also contributes to the 48%.
- **What the correction did here.** The pilot-based drift estimate (`d_er`, smoothed with α = 0.1) did not remove
  this error. `er` measures the common phase change of the pilots between symbols, but a pure clock drift gives a phase
  that is odd in k, which cancels in the symmetric pilot sum (the same cancellation as in Week 3, 4.3).

### 2. Clock offset with the matching CFO (one oscillator)

In a real radio the same oscillator sets both the carrier and the sampling clock, and the Frame Equalizer uses this:
it predicts the clock drift from the measured CFO (`d_epsilon0`). To reproduce this, the CFO was set together with
the clock offset.

| Clock offset (ppm) | −40 | −20 | 20 | 40 | 80 |
|---|---|---|---|---|---|
| CFO = −ppm · 10⁻⁶ · 5.18 GHz (kHz) | +207 | +104 | −104 | −207 | −414 |
| Decoded (%) | 100 | 100 | 100 | 100 | 100 |

- **With the matching CFO, every frame decodes up to 80 ppm**, four times the ±20 ppm allowed by the standard.
- **With the CFO of opposite sign** (+104 and +207 kHz for 20 and 40 ppm), no frame decoded. The prediction only
  helps when the sign relation between the carrier and clock offsets is the one the receiver assumes. The clock
  correction therefore relies on the CFO-based model.

### 3. Effect of each correction

| Receiver | 0 ppm | 10 ppm | 40 ppm with matching CFO |
|---|---|---|---|
| Normal | 100 | 100 | 100 |
| Without common phase correction (β) | 8 | 6 | 7 |
| Without sampling clock correction | 100 | 100 | 0 |

(decoded %, 1500-byte frames)

- **Without the common phase correction (β)**, decoding drops below 10% even without any clock offset. The SIGNAL
  field is still decoded in every frame, so the payload is what fails: the small residual CFO left after Sync
  Short/Sync Long rotates the constellation symbol after symbol, and over 511 symbols the rotation becomes large
  enough to cause errors.
- **Without the sampling clock correction**, the results at 0 and 10 ppm do not change: with no CFO, ε₀ = 0, so this
  correction was doing nothing there. With 40 ppm and the matching CFO, every frame is lost, against 100% with the
  correction.
- **Conclusion.** Both corrections are needed for long frames, for different reasons: β removes the residual carrier
  offset, and the clock term removes the linear phase that grows across sub-carriers and symbols.

---

# Week 6 — OFDM Equalize Symbols and the SIGNAL field

## What does the block do?

*OFDM Equalize Symbols* (**WiFi Frame Equalizer** in the current code) is the first block that works in the frequency
domain, after the FFT. For each symbol it:

1. **Corrects the phase** with the 4 pilots (Week 5).
2. **Estimates the channel** with the two LT symbols of the preamble: since it knows the value sent on each
   sub-carrier, it compares it with the value received and obtains the channel response (amplitude and phase).
3. **Equalizes** the data symbols, dividing each sub-carrier by the channel estimate.
4. **Removes the DC, guard and pilot sub-carriers**, and passes on only the 48 data sub-carriers.

## Why was it limited to BPSK and QPSK?

In the paper, the block did not measure the channel amplitude: it assumed a *sinc* shape for the amplitude of the
sub-carriers, and the authors noted that this shape depended on the transmitter. For BPSK and QPSK an amplitude error
does not change the decision, because the information is only in the phase. In 16-QAM and 64-QAM the amplitude also
separates the points, so the equalization has to be exact.

> **Paper vs. current code:** the current code estimates the channel with the LTS, offers four algorithms (**LS, LMS,
> Linear Comb and STA**) and supports 16-QAM and 64-QAM. Our measurements below confirm this, both in the loopback and
> with real frames.

![QPSK, SNR 20 dB](images/w6_qpsk_20db.png)
![16-QAM, SNR 20 dB](images/w6_16qam_20db.png)

*Figures 8 and 9 – QPSK 1/2 and 16-QAM in the loopback (`wifi_loopback.grc`), SNR = 20 dB.*

![64-QAM, SNR 20 dB](images/w6_64qam_20db.png)
![64-QAM, SNR 30 dB](images/w6_64qam_30db.png)

*Figures 10 and 11 – 64-QAM 2/3 in the loopback, with SNR = 20 dB and 30 dB.*

At 20 dB, the 16 points of 16-QAM are well separated, but the 64 points of 64-QAM blur together: modulations with more
points need more SNR. At 30 dB the 8 × 8 grid of 64-QAM is clear.

**With real frames from the router** (channel 11), the equalizer also decodes 16-QAM:

![Real 16-QAM constellation](images/w8_receiver.png)

*Figure 12 – 16-QAM constellation from real frames (Block ACK at 24 Mb/s), received with the Pluto. MAC addresses
hidden.*

## Comparison of the equalization algorithms

In the loopback (`wifi_loopback.grc`, 10 MHz bandwidth, carrier 5.89 GHz), with 16-QAM 1/2, 500-byte frames, epsilon = 20 ppm (the maximum allowed by the standard) and
one frame every 100 ms (**300 frames sent in 30 s**), we counted the frames received with each algorithm:

| SNR | LS | LMS | Linear Comb | STA |
|---|---|---|---|---|
| 16 dB | — | 226 (75 %) | — | — |
| **15 dB** | **279 (93 %)** | **86 (29 %)** | **286 (95 %)** | **288 (96 %)** |
| 14 dB | — | 8 (3 %) | — | — |
| 12 dB | — | 0 (0 %) | — | — |

- **LMS is clearly the worst:** at 15 dB it loses ~70 % of the frames, while the other three lose only 4–7 %. LMS
  updates the channel estimate along the frame based on its own decisions; with noise, a wrong decision spoils the
  estimate and the error propagates. With 1500-byte frames, LMS received no frame at 15 dB.
- **LS, Linear Comb and STA** give very similar results (93–96 %, one run each). For LMS at 15 dB we show the mean
  of two runs (85 and 87).
- **The jump from "almost everything" to "nothing" is very sharp** (for LMS, from 75 % to 3 % in 2 dB): with the
  convolutional code, above a certain SNR the Viterbi decoder corrects almost every error, and below it a single wrong
  bit makes the CRC fail.

## What other functions does the block have?

- **Decodes the SIGNAL field** (in the paper this was a separate block, *OFDM Decode Signal*).
- **Checks** that the RATE is valid and the parity is correct; otherwise, it drops the frame.
- **Computes the number of symbols** from the RATE and LENGTH, and ignores whatever comes after. Sync Short and Sync
  Long do not know the frame length and "copy too much"; this is where the frame is cut at the right place.
- **Adds tags** with the length, encoding, SNR and CFO for the next block.
- **Makes the decision** on each sub-carrier according to the modulation (Week 7).

## Section 2.7 — Frame format and the SIGNAL field

### How is a frame delimited?

Of the framing methods seen in Computer Networks (character count, flags with byte or bit stuffing, coding
violations, preamble), 802.11 OFDM combines three: the **preamble** (STS + LTS) marks the start, the **LENGTH** field
of SIGNAL says how many bytes follow (count), and the **FCS** (CRC-32) at the end of the MAC frame confirms that it
arrived without errors.

**Physical-layer frame (PPDU):**

| Preamble | SIGNAL | SERVICE | PSDU (MAC frame) | Tail | Pad |
|---|---|---|---|---|---|
| 16 µs | 1 symbol | 16 bits | variable | 6 bits | up to the end of the last symbol |

**802.11 MAC frame (the PSDU):**

| Frame Control | Duration/ID | Address 1 | Address 2 | Address 3 | Sequence Control | (Address 4) | Body | FCS |
|---|---|---|---|---|---|---|---|---|
| 2 B | 2 B | 6 B | 6 B | 6 B | 2 B | 6 B | variable | 4 B |

SIGNAL is always sent in BPSK 1/2 (the most robust option) and without scrambling, so any receiver can read it.
SERVICE and the MAC frame go in the DATA field, with the modulation given by SIGNAL and with scrambling (Week 7). The
bits of each field are sent least significant first.

### What is the SIGNAL field? What information does it carry?

It is the first OFDM symbol after the preamble, with 24 bits:

| RATE | Reserved | LENGTH | Parity | Tail |
|---|---|---|---|---|
| 4 bits | 1 bit | 12 bits | 1 bit | 6 zero bits |

- **RATE:** the modulation and code rate of the rest of the frame.
- **LENGTH:** the number of bytes of the PSDU (including the FCS).
- **Parity:** even parity over the first 17 bits.

### Why is it needed?

Without it, the receiver would not know how to demodulate and decode the payload, nor where the frame ends. The number
of data symbols is:

```math
N_{sym} = \left\lceil \frac{16 + 8 \cdot LENGTH + 6}{N_{DBPS}} \right\rceil
```

(16 SERVICE bits, 6 tail bits, and N_DBPS from the Week 1 table.)

### How is it encoded?

1. **Rate-1/2 convolutional code** (constraint length 7): the 24 bits become 48. The 6 zero tail bits bring the
   encoder back to state zero.
2. **Interleaving** of the 48 bits.
3. **BPSK** on the 48 data sub-carriers, in a single OFDM symbol. There is no scrambling.

### Results with real frames

For each frame, the console shows the content of SIGNAL (`decode_mac :info: encoding – length – symbols`) and then the
decoded MAC frame (`new mac frame`):

![Printer beacons, channel 11](images/w6_signal_canal11.png)
![Router beacons, channel 48](images/w6_signal_canal48.png)

*Figures 13 and 14 – Console with beacons from a printer (Wi-Fi Direct, channel 11) and from the router (network
`NOS-F9AE-5`, channel 48). MAC addresses hidden.*

| Frame | encoding | Modulation | N_DBPS | LENGTH | ⌈(16 + 8·LENGTH + 6)/N_DBPS⌉ | symbols | MAC frame |
|---|---|---|---|---|---|---|---|
| Printer beacon | 0 | BPSK 1/2 | 24 | 420 | 141 | 141 ✓ | 416 B |
| Router beacon | 0 | BPSK 1/2 | 24 | 310 | 105 | 105 ✓ | 306 B |
| Short frame | 0 | BPSK 1/2 | 24 | 23 | 9 | 9 ✓ | 19 B |
| Block ACK | 4 | 16-QAM 1/2 | 96 | 32 | 3 | 3 ✓ | 28 B |
| Short control frame | 4 | 16-QAM 1/2 | 96 | 20 | 2 | 2 ✓ | 16 B |

- In every frame, the number of symbols matches the value computed from the RATE and LENGTH of SIGNAL.
- The MAC frame always has **LENGTH − 4 bytes**: the FCS (CRC-32) is checked and removed by *Decode MAC* (Week 7).
- Frames shorter than 20 bytes are decoded with a correct CRC, but *Parse MAC* does not interpret them
  (`frame too short to parse`).

### Rates seen in Wireshark

![Wireshark with the Data rate column](images/w6_wireshark.png)

*Figure 15 – Wireshark in real time during a WhatsApp call (channel 11), with the Data rate column.*

- Only two rates appear: **6 Mb/s (BPSK 1/2)** and **24 Mb/s (16-QAM 1/2)**. These are mandatory 802.11a/g rates, used
  for the frames every device must understand: beacons, RTS/CTS and acknowledgements.
- The exchange **RTS → CTS → (data) → Block Ack** between the phones/laptops and the router is visible. The data frames
  of the call are sent in 802.11n and are not decoded by this receiver (see Week 8); only the acknowledgements, in
  802.11a/g format, appear.
- **Each control response uses the same rate as the frame it answers:** an RTS at 6 Mb/s gets a CTS at 6 Mb/s, and an
  RTS at 24 Mb/s gets a CTS at 24 Mb/s.
- Wireshark shows 45 bytes for the Block Acks because it includes the 17-byte *Radiotap* header added by the
  *Wireshark Connector*: 45 − 17 = 28 bytes, the same value as in the console.

---

# Week 7 — Decoding the payload (Section 2.8)

This week we analysed the OFDM Decode MAC block: the abstract blocks it is made of, demodulation, de-interleaving and
descrambling, and located the code for each.

### Which abstract receiver blocks are within OFDM Decode MAC?

In `lib/decode_mac.cc`, the `decode()` function runs, in this order:

1. **Demodulation:** constellation points → bits. In the current code the decision is already made in the Frame
   Equalizer; here the bits are only unpacked.
2. **Deinterleaving:** `deinterleave()`.
3. **De-puncturing and convolutional (Viterbi) decoding:** `d_decoder.decode()` (in the paper it was the IT++
   library).
4. **Descrambling:** `descramble()`.
5. **CRC-32 check** (FCS) with `boost::crc_32_type`. The constant 558161692 is the CRC-32 residue of a correct frame.
6. **Output:** the PSDU in a GNU Radio message (PDU) on the `out` port.

**Convolutional code and puncturing.** The code has rate 1/2, constraint length K = 7 and generators 133 and 171
(octal): each input bit gives 2 output bits. For rates 2/3 and 3/4 the transmitter deletes some bits following a fixed
pattern, and the receiver puts them back as "unknown" before the decoder. This is why 16-QAM 1/2 and 16-QAM 3/4 have
the same constellation but protect the data differently. The Viterbi decoder looks for the most likely bit sequence
on the 64-state trellis; the 6 zero tail bits end the frame in state zero.

### How many constellation symbols are demodulated at once? Why?

Each input item has 48 values, the 48 data sub-carriers of one OFDM symbol. The unit is one symbol because the
interleaver works on the coded bits of exactly one symbol: N_CBPS = 48 × bits per sub-carrier (48, 96, 192 or 288).

The block then collects the `n_sym` symbols of the frame (`d_rx_symbols`) and decodes the whole frame at once, because
the Viterbi decoder and the descrambler run across symbol boundaries.

### Can this be changed? What is the impact?

The value 48 is set by the standard. With vectors of another size, they would no longer line up with the interleaver
blocks, the bits would be reordered wrongly and the frame would be lost.

What can change is when decoding happens: decoding symbol by symbol (a streaming Viterbi) reduces latency and memory,
at the cost of more complex code, with the same final result.

### The process of digital demodulation

- **Input:** one equalized complex point.
- **Output:** N_BPSC bits (1 in BPSK, 2 in QPSK, 4 in 16-QAM, 6 in 64-QAM).
- **Conversion:** the nearest constellation point is chosen, using decision regions, and that point's bits are returned
  (Gray coding). In `constellations_impl.cc`:

  ```cpp
  // BPSK
  return (real(*sample) > 0);
  // QPSK
  return 2 * (imag(*sample) > 0) + (real(*sample) > 0);
  // 16-QAM: signs + |Re| < 2·level and |Im| < 2·level, with level = sqrt(0.1)
  ```

In `decode()` the bits are separated with `d_rx_bits[i * n_bpsc + k] = !!(d_rx_symbols[i] & (1 << k))`.

> **Paper vs. current code:** the paper's version produced soft bits (real values giving the confidence of each bit)
> instead of hard decisions, and used the Viterbi decoder of IT++. With soft bits the Viterbi decoder typically has
> about 2 dB more margin.

## De-interleaving

### What is it?

The transmitter shuffles the coded bits of each symbol in two permutations:

1. adjacent coded bits go to sub-carriers far apart, so that a fading sub-carrier does not wipe out several bits in a
   row;
2. adjacent bits alternate between more and less reliable positions of the constellation (only has an effect in 16-QAM
   and 64-QAM).

So a deep fade gives isolated, spread-out errors, which the convolutional code can correct, instead of a burst of
errors. The receiver applies the inverse permutation.

### Code

In `decode_mac.cc`, `deinterleave()` computes the two index tables and undoes the permutation symbol by symbol:

```cpp
int s = std::max(d_ofdm.n_bpsc / 2, 1);
for (int j = 0; j < n_cbps; j++)
    first[j] = s * (j / s) + ((j + int(floor(16.0 * j / n_cbps))) % s);
for (int i = 0; i < n_cbps; i++)
    second[i] = 16 * i - (n_cbps - 1) * int(floor(16.0 * i / n_cbps));

for (int i = 0; i < d_frame.n_sym; i++)
    for (int k = 0; k < n_cbps; k++)
        d_deinterleaved_bits[i * n_cbps + second[first[k]]] = d_rx_bits[i * n_cbps + k];
```

For the SIGNAL field (BPSK, 48 bits) the Frame Equalizer uses a fixed table, `interleaver_pattern = {0, 3, 6, ...}`:
the transmitter writes the 48 bits row by row into 3 rows of 16 and reads them out column by column, and the table
undoes that.

## Descrambling

### What is scrambling/descrambling and why is it used?

The transmitter XORs the data with a pseudo-random sequence generated by a 7-bit shift register, polynomial
x^7 + x^4 + 1 (period 127). The receiver XORs with the same sequence and recovers the data.

It avoids long runs of 0s or 1s, which would give spectral lines, power peaks (high PAPR) and few transitions.

### How is descrambling done without knowing the initial state?

The first 7 bits of the SERVICE field are always 0 before scrambling. Since 0 XOR s = s, the first 7 received bits are
the scrambler output itself, and give the state directly.

- **Fields used:** SERVICE, the first 16 bits of the DATA part (7 initialisation bits set to zero + 9 reserved). The 6
  tail bits are set to zero after scrambling, so the Viterbi decoder ends in state 0.
- **Implementation:** in the paper the 7 bits are converted into the state with a 128-entry table; the current code
  reads them directly:

  ```cpp
  for (int i = 0; i < 7; i++)
      if (decoded_bits[i]) state |= 1 << (6 - i);

  for (int i = 7; i < d_frame.psdu_size * 8 + 16; i++) {
      feedback = ((!!(state & 64))) ^ (!!(state & 8));   // x^7 + x^4 + 1
      bit = feedback ^ (decoded_bits[i] & 0x1);
      out_bytes[i / 8] |= bit << (i % 8);
      state = ((state << 1) & 0x7e) | feedback;
  }
  ```

## Experiments

### Method

- **Test bench:** `loopback_flat.py` (gr-ieee802-11 transmitter → Channel Model → receiver), run without GUI on GNU
  Radio 3.10.9. 100-byte payload, one frame every 300 ms, 30 s per run (98 frames sent).
- **SNR:** the loopback's `snr` setting (signal scaled relative to unit-power noise).
- **Counting:** a frame counts as decoded if it passes the CRC. The Frame Equalizer's log was enabled to count the
  SIGNAL fields decoded (always BPSK 1/2), to separate SIGNAL-field failures from payload failures.
- **Scrambler test:** the receiver was rebuilt with one line added after `out_bytes[0] = state;` in `descramble()`,
  printing the state recovered from the SERVICE field. It was then restored.

### 1. Frames decoded versus modulation and SNR

| Modulation | 0 dB | 3 dB | 6 dB | 9 dB | 12 dB | 15 dB | 20 dB | 25 dB |
|---|---|---|---|---|---|---|---|---|
| BPSK 1/2 | 0 | 34 | 100 | 100 | 100 | 100 | 100 | 100 |
| QPSK 3/4 | 0 | 0 | 1 | 85 | 100 | 100 | 100 | 100 |
| 16-QAM 1/2 | 0 | 0 | 0 | 0 | 74 | 99 | 100 | 100 |
| 64-QAM 3/4 | 0 | 0 | 0 | 0 | 0 | 0 | 45 | 100 |

(decoded %, 98 frames per cell)

SIGNAL fields decoded, the same for every modulation:

| SNR | 0 dB | 3 dB | ≥ 6 dB |
|---|---|---|---|
| SIGNAL fields decoded | 0 | 37–49 of 98 | 99 of 99 |

- **Threshold per modulation.** Each modulation has a threshold of a few dB: BPSK 1/2 decodes all frames from 6 dB,
  QPSK 3/4 from 12 dB, 16-QAM 1/2 from about 15 dB and 64-QAM 3/4 at 25 dB. Each step up packs more bits per symbol
  (1, 2, 4 and 6 bits per sub-carrier), so the constellation points get closer together and more SNR is needed. A
  weaker code (3/4 against 1/2) needs more SNR as well.
- **The SIGNAL field is never the bottleneck.** It is always BPSK 1/2 and was decoded in every frame from 6 dB.
  Between 6 and 20 dB, the frames of the higher modulations therefore fail only in the payload, after the receiver
  has already learned the modulation and length.
- **Sharp transitions** (for example QPSK 3/4: 1% at 6 dB, 85% at 9 dB, 100% at 12 dB) are typical of convolutional
  codes: once the error rate at the input of the Viterbi decoder is low enough, almost all errors are corrected.

### 2. Scrambler initial state

The transmitter (`mapper_impl.cc`) scrambles frame n with seed n = 1, 2, 3, … (wrapping after 127). The receiver
reads the first 7 descrambled SERVICE bits, which are the scrambler output for an all-zero input, and builds the
register state from them. For each seed, the expected receiver state was computed by running the scrambler
(x⁷ + x⁴ + 1) for 7 steps.

| Frame (seed) | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Expected state | 9 | 19 | 26 | 38 | 47 | 53 | 60 | 76 | 69 | 95 |
| State recovered by the receiver | 9 | 19 | 26 | 38 | 47 | 53 | 60 | 76 | 69 | 95 |

All 98 recovered states matched the expected sequence, in order. Over the 127 possible seeds the expected states are
all different, so the SERVICE field identifies the seed uniquely. This confirms that the receiver needs no prior
knowledge of the scrambler state.

---

# Week 8 — Tests with the Pluto and new blocks

## Setup

- **System:** Linux Mint 22 (dual boot), GNU Radio 3.10.9.2, `gr-foo` and `gr-ieee802-11` (branch `maint-3.10`),
  built from source. We checked the installation with `wifi_loopback.grc` (no hardware).
- **Radio:** ADALM-Pluto Rev.C. Its chip is officially the AD9363 (325 MHz–3.8 GHz), but ours is configured as an
  **AD9364** (through the firmware setting `fw_setenv`), which tunes up to **6 GHz**. This let us test both 2.4 GHz
  (802.11g) and 5 GHz (802.11a).
- **Flowgraph (`pluto_rx.grc`):** we started from `wifi_rx.grc` and replaced the USRP source with a `PlutoSDR Source`
  (20 Msps, 262144-sample buffer, manual gain in dB). We opened the hierarchical block so that every block is visible
  and added sliders for `window_size`, `threshold` and `gain`.

![Complete flowgraph](images/w8_flowgraph.png)

*Figure 16 – Receiver flowgraph with the Pluto (original blocks).*

## Test with a real access point (interoperability)

We received and decoded real frames on **channel 11 (2462 MHz)** and **channel 48 (5240 MHz)**, and saw them in
**Wireshark in real time**. For this, the *File Sink* writes to a pipe created with `mkfifo /tmp/wifi.pcap`, which
Wireshark reads with `wireshark -k -i /tmp/wifi.pcap` (Wireshark has to be opened before the flowgraph).

**What we could see:**
- **Management frames:** beacons and probe responses (from the router and from a printer with Wi-Fi Direct), in
  BPSK 1/2.
- **Control frames:** RTS, CTS and Block ACK, at 6 and 24 Mb/s (Figure 15).
- **Some data frames:** `QoS Null` and broadcast frames, which use the basic rates.

**What we could not see, and why:**
- **802.11n/ac data:** 802.11n frames start with the legacy preamble, so the receiver detects them and reads the
  legacy SIGNAL. But then comes the HT part (another header, 52 data sub-carriers, possibly 40 MHz and several MIMO
  streams), which this receiver does not implement: the CRC fails and the frame is dropped. During a WhatsApp call we
  only saw the **acknowledgements** (Block ACK) and the RTS/CTS requests, which indirectly show the data traffic.
- **802.11b (DSSS):** it is not OFDM, so it is not decoded. Our router and the printer send their beacons in OFDM, so
  they were not affected.
- **Bluetooth:** it is not Wi-Fi, but at 2.4 GHz it causes false alarms in the detection (Week 2). There is no
  Bluetooth on channel 48 (5 GHz).

> In the paper, the authors missed most CTS frames because the detector was "stuck" on the preceding RTS. In the
> current code, and in our tests, RTS/CTS pairs appear complete.

## Hardware limitation: USB overflows

During reception, the console shows many **"O"** (overflows): the PC cannot read the samples in time and a whole block
is lost. The cause is the USB 2.0 throughput of the Pluto:

- each complex sample has I and Q with 16 bits each, i.e. 4 bytes;
- at 20 Msps this is **80 MB/s**, more than USB 2.0 manages in practice (< 40 MB/s).

Lowering the rate also lowers the CPU load by the same factor, so this test alone does not separate the USB from the
CPU; a PlutoSDR Source connected only to a Null Sink at 20 Msps would isolate the USB.

| Sampling rate | USB throughput | Overflows |
|---|---|---|
| 20 Msps | 80 MB/s | Many |
| 5 Msps | 20 MB/s | None |

Changing only the *RF Bandwidth* does not help: it is the analog filter, and the number of samples sent stays the
same. We also tried the direct USB connection (`usb:…`) instead of the network connection (`ip:192.168.2.1`), with no
difference.

Since access points always use 20 MHz channels, we cannot lower the rate to receive real frames. The receiver still
works, because it decodes the frames that fall entirely between two overflows, but **long frames are lost more
often**, since a single lost sample is enough to break a frame.

## New blocks

We wrote two blocks in Python (*Embedded Python Blocks*):

![Flowgraph with the new blocks](images/w8_novos_blocos.png)

*Figure 17 – Flowgraph with Sync Short RT (in place of WiFi Sync Short, disabled) and Frame Counter.*

### Sync Short RT

A reimplementation of *WiFi Sync Short* in Python (NumPy), with the same states, the same `MIN_GAP`, the same
`MAX_SAMPLES`, the same coarse CFO estimate and the same `wifi_start` tag. The difference is that **the threshold,
`min_plateau` and `min_gap` can be changed while the flowgraph runs**, which the original block does not allow.

- **Validation:** with simulated signals it gave exactly the same detections, tags and samples as the original block.
  In simulation, on its own, it processed ~30 Msps, more than the receiver's 20 Msps.
- **`report` parameter:** prints to the console, every second, the detections per second and the threshold in use,
  for example `[Sync Short RT] detections: 183 (0.0/s), threshold = 0.80`. Comparing this with the frames received
  shows how many detections do not give a valid frame.
- **Test:** with the receiver running, raising the threshold to 0.80 made the detections drop to 0/s, as predicted
  (the maximum of c[n] is 0.75), and back at 0.56 the frames returned.

### Frame Counter

It takes the decoded frames (the same output that goes to Wireshark) and, every second, computes the fraction of
frames received (PDR) in two independent ways:
- **From the beacons of one network:** beacons arrive at a fixed rate, given in the beacon itself (usually 102.4 ms),
  so we know how many should have arrived: `beacon_pdr = received / expected`.
- **From the sequence numbers:** the gaps in the numbering of the management frames of each transmitter are the lost
  frames.

It writes one line per second to a CSV file, with a label holding the parameters in use (threshold, N_win and gain),
and has a button to reset the counters.

![Frame Counter CSV](images/w8_frame_counter_csv.png)

*Figure 18 – Frame Counter CSV (beacons of the `NOS-F9AE-5` network, channel 48, threshold 0.56, N_win 48, gain
30 dB).*

The two methods agree: **beacon_pdr ≈ 0.26–0.32** and **seq_pdr ≈ 0.28–0.40**, both still slowly falling over the
window shown. We received about 30 % of the router's
beacons (105 symbols each). The main cause is the USB overflows: a single lost sample is enough for the frame to fail.

## Problems and solutions

| Problem | Cause | Solution |
|---|---|---|
| GNU Radio Companion generated an empty flowgraph (`untitled.py`) | `gr-ieee802-11` had not been cloned yet | Clone and build the module before generating `wifi_phy_hier.grc` |
| `RuntimeError: Unable to create context` | A tab character (`\t`) pasted at the end of the Pluto URI | Type the URI by hand |
| `invalid for type 'int'` errors in PlutoSDR Source | Frequencies written as `5.24e9` (a float in Python) | Write the numbers in full or use `int(...)` |
| Ring-shaped constellation in the loopback with epsilon ≠ 0 | The `wifi_loopback.grc` example had `frequency` = 5.9 **MHz** instead of 5.89 **GHz**. The equalizer uses this frequency to convert the measured CFO into the sampling clock offset (Week 5), and the conversion came out ~1000 times too large | Set it to `5.89e9`: the constellation returned to normal over the whole ±20 ppm range |
| `wifi_rx` gain on a 0–1 scale | The example was made for the USRP (normalised gain) | Change the slider to dB (0–70) |
| Flowgraph hangs at start-up and has to be stopped (`return code -15`, i.e. killed with SIGTERM) | The *File Sink* opens a pipe, which blocks until a reader appears | Open Wireshark first, or disable the *File Sink* |
| The threshold slider did nothing | The original WiFi Sync Short only reads the threshold at start-up | New block, Sync Short RT |
| Overflows at 20 Msps | USB 2.0 throughput of the Pluto | Hardware limitation (explained above) |

## Summary of the differences between the paper and the current code

| Part | Paper (2013) | Current code (`maint-3.10`) |
|---|---|---|
| Maximum of c[n] | ~1 (power over N_win) | 0.75 (power over N_win + 16) |
| CFO | Only in Sync Long, from the STS | Coarse in Sync Short (STS) + fine in Sync Long (LTS) |
| Consecutive frames | The detector missed the CTS after the RTS | `MIN_GAP` allows a new frame to be detected during a copy |
| Alignment | 3 largest peaks; start = last peak + 64 | Pair of peaks 64 apart; starts at the first, so the LTS is also sent to the equalizer |
| Phase tracking | Linear regression over the 4 pilots | Common phase β from the pilots + clock drift predicted from the CFO |
| Equalization | Assumed *sinc* shape → BPSK/QPSK only | Channel estimated with the LTS (LS, LMS, Comb, STA) → up to 64-QAM |
| SIGNAL field | *OFDM Decode Signal* block | Merged into the *WiFi Frame Equalizer* |
| Demodulation / Viterbi | Soft bits / IT++ | Hard decisions in the equalizer / own implementation |
| Descrambler state | 128-entry lookup table | Read directly from the first 7 SERVICE bits |
| Platform | GNU Radio 3.6, USRP N210 | GNU Radio 3.10, any SDR (here the Pluto) |