# NemoChonk Quadro prefill A/B — TITAN RTX

- Date: 2027-01-02
- Hardware: NVIDIA TITAN RTX, 24 GiB, sm_75; Linux; CUDA 13.3.73.
- A: `main` at `dc06757bab444f94f5d673abf0b0ca6ddc8dda31`.
- B: `feature/nemochonk-quadro-prefill` at `0677fa261cb81e546e3cdc3f18687d352ced0e00`.
- Engine: NemoChonk `ncx` 0.1.101, Release build with `CMAKE_CUDA_ARCHITECTURES=75`.
- Model: NemoChonk Nano 95B-A7B GSQ-RCO IQ3_S GGUF; context 262144; GPU vision.

## Method

Used `terminal/tools/ab_engine.py` for three interleaved rounds. Each arm was restarted before measurement. Decoding was greedy with thinking off and a 256-new-token cap. The workload was three short chats and one 6,000-word prompt (6,967 tokens). Values below are medians of three runs; rates are engine-reported tokens/second.

| Case | A decode | B decode | A prompt | B prompt |
| --- | ---: | ---: | ---: | ---: |
| chat0 | 83.6 | 83.7 | 129.9 | 133.5 |
| chat1 | 85.7 | 85.8 | 69.4 | 69.4 |
| chat2 | 88.6 | 88.8 | 115.8 | 115.8 |
| long | 84.1 | 84.1 | 2269.7 | 2282.0 |

## Result

B decode medians differed by at most 0.23%. Long-prompt throughput was 0.54% higher; chat0 prompt throughput was 2.77% higher; the other prompt medians were unchanged. Three rounds are a speed smoke test, not proof of a stable improvement.

Both engine builds succeeded. The feature `ncx_ram_policy_test` passed. No model-quality or parity test was run. Quadro RTX and other backends were not tested.
