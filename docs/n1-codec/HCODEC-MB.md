# N1 macroblock control, static recoding and text quality

[IDR budget forecasting and the P1 QP transition](HCODEC-LOOK.md)

[中文](HCODEC-MB.zh-CN.md) · [Previous rate study](HCODEC-RATE.md) · [Reproduction and patches](hcodec-mb/README.md) · [Full summary](hcodec-mb/summary.json)

**B averaged 2.772 Mbps and 59.78 fps presented, with no detected stripe.** Versus A, elementary stream rate fell 35.4% and text contrast retention rose from 77.72% to 81.72%. Relative to X2 in the same session, budget feedback saved 23.4% at a cost in quality and post-refresh timing. A hard per-second limit and zero drops remain unmet. Experimental branch only, no deployment.

![N1 synthetic desktop hardware comparison](hcodec-mb/mb.svg)

## Why the table matters

The existing avc_k_frame() fills the entire 2,048-byte table with one QP byte. At QP 50 a two-byte weight therefore reads 0x3232. convert_request() also reads region dimensions, the long threshold and initial tier from zeroed request fields, replacing initialization defaults. Compare the [Khadas GX implementation](https://github.com/khadas/libencoder/blob/bfee62dad4f7ebb6d1705df8522da871dcad861e/h264/bjunion_enc/enc/gx_enc_fast/gxvenclib_fast.cpp#L585-L671). Each 128-byte tier starts with 96 bytes of I4, I16 and inter quantizers, followed by prediction weights, zero thresholds and two markers. Region budgets begin at 0x800 after 16 tiers.

The candidate enables the new layout only on selected 1920×1080 three-plane P pictures with both ME values at 320. Existing lane conversion and DMA synchronization remain in place, with 0xa00 bytes converted. Regions of 8×8 macroblocks divide the 120×68 grid into 15×9 regions with a half-height last row. Request words 44–47 carry 8, 8, 4 and 8. GXL uses V3/V4 controls. V5 is gated to TXL or newer. We checked the existing firmware digest and output without modifying firmware.

## Variables and comparisons

Sessions were A/T, S/Q, R/J, I/X and X2/B. Use the parent controls below. Most comparisons span sessions, with only one roughly minute-long run per setting. Scheduling and environmental variation can affect differences.

- **A → T** initializes the complete CBR layout with all three quantizers equal to the requested QP. This measures the combined initialization, including costs, thresholds, markers and geometry. It does not isolate individual fields.
- **A → S** raises only V4 force-Skip SAD from 0 to 1,024 under the original layout. **R → J** applies the same change to text budgets.
- **T → Q** activates 16 QP tiers with uniform region budgets. Start at tier 8. Add the tier index minus 8 to the requested QP, limit the decrease to three and clamp to 10–50.
- **Q → R** changes only the budget map. Uniform 157 becomes 315 for 40 full regions containing text edges and 78 for the other 80. The partial row stays at 157. Both total and area-weighted budget remain constant. This fixed fixture map cannot track real windows. Budgets are firmware inputs. Check effective QP in the decoded output.
- **T → I and R → X** reduce inter cost from 0x520 to 0x180 inside the fixed and text tables respectively, keeping the zero threshold 16 above it. The previous experiment wrote registers. These two arms use a second build without the extra V4 force-Skip change.

- **X2 → B** repeats X on the third build and toggles only actual-byte feedback. The external target remains 3 Mbps. At 60 fps reserve 4% of 6,250 bytes, allowing 6,000 per frame. Add all actual bytes including IDR headers and subtract this allowance, clamping debt to 0–192,000 bytes. Subtract 1/32 of current debt from 6,000 for each P target with a 3,000-byte floor. The eight-P update, IDR protection and default V4 setting remain unchanged.

## Live playback

| Arm | H.264 Mbps | RX Mbps | Encode fps | View fps | P50 ms | P95 ms | Input loss |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 4.289 | 4.369 | 59.76 | 59.21 | 113.90 | 124.48 | 0.43% |
| T | 3.714 | 3.706 | 59.72 | 59.54 | 104.95 | 120.97 | 0.50% |
| S | 4.297 | 4.317 | 59.81 | 59.73 | 95.39 | 105.24 | 0.35% |
| Q | 3.717 | 3.710 | 59.87 | 59.79 | 97.90 | 112.91 | 0.24% |
| R | 3.667 | 3.685 | 59.76 | 59.72 | 101.00 | 113.92 | 0.42% |
| J | 3.674 | 3.674 | 59.83 | 59.74 | 96.82 | 110.35 | 0.31% |
| I | 3.819 | 3.814 | 59.27 | 59.06 | 97.93 | 112.93 | 1.25% |
| X | 3.602 | 3.616 | 59.89 | 59.81 | 104.44 | 115.87 | 0.21% |
| X2 | 3.619 | 3.601 | 59.86 | 59.74 | 96.46 | 106.69 | 0.26% |
| B | 2.772 | 2.734 | 59.88 | 59.78 | 97.18 | 109.16 | 0.23% |

Phicomm N1, S905D / GXL, ARM64 Linux 6.18.65-ophub. The [same 12 dense desktop images](hcodec-tail320/scene.bin.gz) loop at 1080p60. MJPEG 4:2:2 → mode 3 VDEC and two CPU workers with original luma and three shared slots → DMA-BUF → HCODEC → WebRTC → Windows Chrome. P1 and later P use step-2 ME 320, P QP cap 50, vmalloc CAPTURE, eight-frame RTP queue and 1,150-byte payload limit. Previous debt actions are off. GOP 240 with forced refresh every 90 encoded frames from 720 to 3600, periodic cap 34, forced cap 32 and protection floor 40.

RTP timestamps match synthetic source time to clock-aligned expected display excluding designated quality samples. HDMI capture and display scanout are outside this measurement. RX uses Chrome inbound video byte deltas over a different window. Input loss covers drops before encoding.

## Static recoding

| Arm | Static Skip | Static intra | Text Skip | Text QP | Priority QP | Other full QP | Switch B | Same B | QP<10 | QP>50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 68.61% | 29.70% | 93.81% | 50.00 | 50.00 | 50.00 | 8054 | 6594 | 2 | 0 |
| T | 72.88% | 25.55% | 96.62% | 49.15 | 49.15 | 49.15 | 6685 | 5132 | 0 | 0 |
| S | 68.66% | 29.72% | 93.99% | 49.99 | 49.99 | 49.99 | 7996 | 6390 | 7 | 0 |
| Q | 72.68% | 25.64% | 97.04% | 48.90 | 48.97 | 49.22 | 6704 | 5350 | 0 | 0 |
| R | 73.56% | 24.84% | 97.15% | 48.39 | 48.31 | 48.62 | 6583 | 5255 | 0 | 0 |
| J | 73.65% | 24.77% | 97.05% | 48.48 | 48.44 | 48.72 | 6555 | 5119 | 1 | 0 |
| I | 97.14% | 0.03% | 96.52% | 36.28 | 36.26 | 36.27 | 5982 | 6220 | 51 | 0 |
| X | 96.36% | 0.03% | 95.48% | 38.29 | 37.73 | 38.53 | 6267 | 6150 | 57 | 0 |
| X2 | 96.59% | 0.03% | 95.94% | 38.52 | 37.96 | 38.75 | 6194 | 6178 | 39 | 0 |
| B | 97.11% | 0.22% | 97.27% | 46.18 | 45.97 | 45.88 | 4298 | 4269 | 8 | 0 |

FFmpeg reports types and quantizers for 1,424 P pictures in frames 720–2159 per arm. All reference luma pixels match across 12 JPEGs in 7,491 complete macroblocks. Of these, 363 contain measured glyph edges. Static input luma does not imply identical decoder output or reconstructed references. Intra share measures recoding frequency, not bytes. Switch and Same are mean frame bytes from P2 onward grouped by whether the CPU/VDEC origin changed since the preceding picture. Scene phase and scheduling are potential confounders. The final columns count decoded block QPs separately from frame requests.

## Budget and quantization

| Arm | IDR Mbps | P Mbps | Actual B/P | Available B/P | Requested QP | At cap / P | Table writes | Seconds over / total | 1 s P95 Mbps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0.621 | 3.668 | 7748 | 5026 | 48.45 | 3219/3883 | 0 | 64/65 | 4.90 |
| T | 0.617 | 3.096 | 6545 | 5036 | 47.71 | 2755/3747 | 3747 | 46/63 | 4.37 |
| S | 0.627 | 3.670 | 7748 | 5010 | 48.70 | 2972/3692 | 0 | 58/62 | 4.93 |
| Q | 0.616 | 3.102 | 6539 | 5027 | 47.19 | 2853/3757 | 3757 | 48/63 | 4.38 |
| R | 0.616 | 3.051 | 6444 | 5035 | 47.17 | 2673/3753 | 3753 | 43/63 | 4.32 |
| J | 0.615 | 3.059 | 6453 | 5032 | 47.34 | 2766/3766 | 3766 | 42/63 | 4.35 |
| I | 0.623 | 3.196 | 6808 | 5063 | 35.80 | 0/3679 | 3679 | 41/62 | 4.93 |
| X | 0.617 | 2.985 | 6292 | 5022 | 34.55 | 0/3754 | 3754 | 37/63 | 4.32 |
| X2 | 0.631 | 2.989 | 6304 | 4997 | 34.48 | 0/3820 | 3820 | 38/64 | 4.28 |
| B | 0.631 | 2.141 | 4514 | 4995 | 44.98 | 1008/3822 | 3822 | 37/64 | 3.40 |

Subtract actual IDR bytes from the 3 Mbps allowance and divide by encoded P count. One-second bins start at first PTS and exclude the final incomplete second.

## Quality and deadlines

| Arm | PSNR dB | Min dB | SSIM | Text contrast | Stripe / total | P1 P95 ms | P P95 ms | Late P / P |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 25.823 | 25.43 | 0.94937 | 77.719% | 0/3921 | 16.79 | 16.51 | 143/3883 |
| T | 25.999 | 25.06 | 0.94997 | 78.558% | 0/3784 | 16.21 | 16.53 | 142/3747 |
| S | 25.771 | 25.22 | 0.94884 | 77.790% | 0/3729 | 17.58 | 16.62 | 160/3692 |
| Q | 26.137 | 25.44 | 0.95054 | 78.752% | 0/3794 | 17.51 | 16.54 | 144/3757 |
| R | 26.245 | 25.35 | 0.95145 | 78.991% | 0/3790 | 16.33 | 16.51 | 130/3753 |
| J | 26.111 | 25.20 | 0.95058 | 78.681% | 0/3803 | 16.74 | 16.59 | 159/3766 |
| I | 31.500 | 28.56 | 0.97251 | 92.149% | 0/3716 | 16.80 | 16.46 | 157/3679 |
| X | 29.701 | 27.98 | 0.96203 | 88.264% | 0/3791 | 17.40 | 16.27 | 91/3754 |
| X2 | 29.571 | 27.74 | 0.96133 | 87.991% | 0/3858 | 16.64 | 16.30 | 98/3820 |
| B | 27.284 | 25.63 | 0.94848 | 81.724% | 0/3860 | 19.10 | 16.47 | 122/3822 |

Two WebCodecs preferences cross-check 1,440 consecutive pictures per arm. Quality covers 16 P1–P60 windows, 960 pictures with 130,560 luma samples each. Signed contrast retention across 6,302 static glyph gradients approximates sharpness. A separate full-stream test flags row-zero peaks over 200 on this dark margin. Late means a complete encode call longer than 1/60 second.

## Resources and stability

| Arm | Process CPU | RSS MiB | Min free CMA MiB | Timing samples | Sync half RTT ms | Freezes | Lost packets | Queue drops | Skip setups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 126.1% | 59.2 | 4.379 | 58 | 6.90 | 1 | 0 | 0 | 0 |
| T | 125.5% | 59.4 | 4.312 | 58 | 6.00 | 0 | 0 | 0 | 0 |
| S | 126.3% | 60.1 | 4.730 | 59 | 5.25 | 0 | 0 | 0 | 3692 |
| Q | 125.9% | 58.7 | 4.730 | 59 | 5.20 | 0 | 0 | 0 | 0 |
| R | 125.9% | 59.1 | 4.824 | 58 | 6.10 | 0 | 0 | 0 | 0 |
| J | 125.4% | 58.9 | 2.680 | 59 | 5.05 | 0 | 0 | 0 | 3766 |
| I | 128.2% | 58.8 | 0.582 | 58 | 6.25 | 0 | 0 | 0 | 0 |
| X | 127.5% | 58.6 | 1.156 | 58 | 6.15 | 0 | 0 | 0 | 0 |
| X2 | 127.2% | 59.3 | 1.855 | 59 | 5.15 | 0 | 0 | 0 | 0 |
| B | 124.2% | 58.2 | 1.629 | 59 | 5.35 | 0 | 0 | 0 | 0 |

CPU combines replay and engine, 100% per core. CMA is system-wide. The CPU pool stays at 9,192 KiB. Skip setups count frames programmed with the parameter. The macroblock table gives actual skip rates. One 331 ms browser freeze affected A, so latency differences cannot be attributed directly to driver changes.

## Interpretation and limits

1. A → T reduced static intra share from 29.70% to 25.55%. S was close to A. V4 alone cannot explain the gain. T → I changed inter cost in the firmware table, reducing static intra to 0.03% with 92.15% text contrast. The switch versus same-origin gap fell from about 1,460 bytes in A to 117 in X. The measurements support a role for mode costs in recoding. They do not trace internal firmware decisions.
2. Q → R lowered mean priority-region QP from 48.97 to 48.31 and slightly improved glyph contrast. The effect was mixed. I was sharper than X, and priority-region mean QP slightly exceeded other regions in B. This fixture map does not detect text on arbitrary desktops. It cannot explain all gains in B.
3. IDRs used roughly 0.631 Mbps in both X2 and B. P pictures fell from 2.989 to 2.141 Mbps. Of 64 complete seconds in B, all 37 containing IDRs exceeded 3 Mbps, averaging 3.253 with a peak of 3.884. All 27 without IDRs stayed under, averaging 2.056 and peaking at 2.797. A hard limit warrants testing anticipatory IDR budgeting and packet pacing while tracking extra queue delay.
4. Versus X2, B lost 6.27 percentage points of text retention and 2.29 dB PSNR. P1 encode P95 rose from 16.64 to 19.10 ms. Playback P95 moved from 106.69 to 109.16 ms. Both arms have 59 timing samples with median synchronization half-RTT above 5 ms, so this small difference is inconclusive. Against A, B improved PSNR and text scores with slightly lower SSIM. Eight reported block QPs in B fell below 10 and none exceeded 50. The low outliers remain unexplained.
5. Across 38,046 frames in ten arms there were no stripes, encoding errors, retries, kernel warnings, CMA allocation failures, send queue drops or browser packet losses. Peak temperature was 58°C. Short trials cannot establish long-term stability. Stock meson_vdec was restored after every pair. Candidates, probes and temporary device files were removed. No live capture was read. Capture stayed MJPEG 1080p30. OneKVM 0.2.9 was healthy with unchanged start time and zero restarts. Running kernel, DTB and system services were unchanged.
