# IEEE 802.11a/g/p OFDM Receiver with GNU Radio and the ADALM-Pluto

Project for the Digital Communications course (FEUP). We studied, tested and extended the Wi-Fi OFDM receiver described
in *"An IEEE 802.11a/g/p OFDM Receiver for GNU Radio"* (Bloessl et al., 2013), using the current version of the
`gr-ieee802-11` module and an **ADALM-Pluto** to receive real Wi-Fi frames and show them live in **Wireshark**.

The full analysis, week by week, is in the **[Wiki](../../wiki)**.

## Requirements

- Linux (we used Linux Mint 22), GNU Radio 3.10
- [`gr-foo`](https://github.com/bastibl/gr-foo) and [`gr-ieee802-11`](https://github.com/bastibl/gr-ieee802-11)
  (branch `maint-3.10`)
- ADALM-Pluto (optional: the loopback example needs no hardware)
- Wireshark

## How to run

1. **Without hardware:** open `wifi_loopback.grc` in GNU Radio Companion and run it.
2. **With the Pluto:** connect the Pluto, open `pluto_rx.grc`, and set the frequency to your Wi-Fi channel
   (e.g. 2462 MHz for channel 11, 5240 MHz for channel 48).
3. **Live Wireshark:** before running the flowgraph, open Wireshark on a pipe:

   ```bash
   mkfifo /tmp/wifi.pcap
   wireshark -k -i /tmp/wifi.pcap &
   ```

## New blocks

Two Embedded Python Blocks, used in `pluto_rx_blocoRT.grc`:

| Block | What it does |
|---|---|
| **Sync Short RT** | Replaces WiFi Sync Short; the threshold can be changed with a slider while the flowgraph runs |
| **Frame Counter** | Counts the decoded frames and estimates the fraction received (from beacons and sequence numbers), saving it to a CSV file |

To use them, add an *Embedded Python Block* in GNU Radio Companion and paste in the code from `sync_short_rt.py` or
`frame_counter.py`.