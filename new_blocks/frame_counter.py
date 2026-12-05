"""
Frame Counter - conta as tramas 802.11 descodificadas e estima o PDR.

Liga-se a saida de mensagens "out" do WiFi Decode MAC (as mesmas tramas que
vao para o Wireshark). A cada `interval` segundos escreve na consola:
  - quantas tramas chegaram e quantas por segundo;
  - para cada rede que envia beacons: beacons recebidos / esperados (PDR),
    calculado a partir do Beacon Interval (BI) que vem no proprio beacon;
  - PDR pelos numeros de sequencia das tramas de gestao de cada emissor.

Parametros:
  interval  : periodo das estatisticas, em segundos
  ssid      : se nao estiver vazio, so mostra o PDR dos beacons desta rede
  label     : texto livre gravado no CSV em cada linha. Ponham uma expressao
              com os parametros em teste, p.ex.
              "thr=%.2f win=%d gain=%d" % (threshold, window_size, gain)
              e cada linha fica com os valores em uso nesse momento.
  csv_file  : se nao estiver vazio, acrescenta uma linha por intervalo
  reset     : mudar este valor (p.ex. com um QT GUI Push Button) poe tudo a zero
"""

import os
import time

import numpy as np
import pmt
from gnuradio import gr

TU = 1.024e-3  # 1 Time Unit do 802.11 = 1024 us


def _pdu_bytes(msg):
    """Bytes do PSDU numa PDU (cons(metadados, u8vector/blob))."""
    v = pmt.cdr(msg) if pmt.is_pair(msg) else msg
    return bytes(pmt.u8vector_elements(v))


def _parse(data):
    """Devolve (tipo, subtipo, retry, ta, seq, ssid, bi) ou None."""
    if len(data) < 10:
        return None
    fc0, fc1 = data[0], data[1]
    ftype = (fc0 >> 2) & 0x3
    subtype = fc0 >> 4
    retry = bool(fc1 & 0x08)
    ta = data[10:16].hex(":") if len(data) >= 16 else None
    seq = int.from_bytes(data[22:24], "little") >> 4 if len(data) >= 24 else None
    ssid, bi = None, None
    if ftype == 0 and subtype in (8, 5) and len(data) >= 36:   # beacon / probe response
        bi = int.from_bytes(data[32:34], "little")
        pos = 36
        while pos + 2 <= len(data):
            eid, elen = data[pos], data[pos + 1]
            if eid == 0:
                ssid = data[pos + 2:pos + 2 + elen].decode("utf-8", "replace")
                break
            pos += 2 + elen
    return ftype, subtype, retry, ta, seq, ssid, bi


class blk(gr.basic_block):
    def __init__(self, interval=1.0, ssid="", label="", csv_file="", reset=0):
        gr.basic_block.__init__(self, name="Frame Counter", in_sig=None, out_sig=None)
        self.message_port_register_in(pmt.intern("in"))
        self.set_msg_handler(pmt.intern("in"), self._handle)
        self.message_port_register_out(pmt.intern("stats"))

        self.interval = interval
        self.ssid = ssid
        self.label = label
        self.csv_file = csv_file
        self._reset = reset
        self._clear()

    # reset como propriedade: o GRC chama o setter quando a variavel muda
    @property
    def reset(self):
        return self._reset

    @reset.setter
    def reset(self, value):
        if value != self._reset:
            self._clear()
            print("[Frame Counter] contadores a zero")
        self._reset = value

    def _clear(self):
        self.t0 = time.time()
        self._t_last = self.t0
        self.frames = 0
        self._frames_last = 0
        self.beacons = {}   # ssid -> dict(rx, bi, t_first, t_last)
        self.mgmt = {}      # ta -> dict(rx, lost, last_seq)

    # ------------------------------------------------------------------
    def _handle(self, msg):
        try:
            data = _pdu_bytes(msg)
        except Exception as e:  # tipo de mensagem inesperado
            print(f"[Frame Counter] mensagem nao reconhecida: {e}")
            return
        now = time.time()
        self.frames += 1
        info = _parse(data)
        if info:
            ftype, subtype, retry, ta, seq, ssid, bi = info
            if ftype == 0 and ta and seq is not None and not retry:
                st = self.mgmt.setdefault(ta, {"rx": 0, "lost": 0, "last": None})
                st["rx"] += 1
                if st["last"] is not None:
                    gap = (seq - st["last"]) % 4096
                    if 1 < gap < 200:          # saltos grandes = reinicio, ignorar
                        st["lost"] += gap - 1
                st["last"] = seq
            if ftype == 0 and subtype == 8 and ssid is not None and bi:
                b = self.beacons.setdefault(ssid, {"rx": 0, "bi": bi, "t_first": now})
                b["rx"] += 1
                b["bi"] = bi
                b["t_last"] = now
        if now - self._t_last >= self.interval:
            self._report(now)

    def _report(self, now):
        dt = now - self._t_last
        rate = (self.frames - self._frames_last) / dt if dt > 0 else 0.0
        self._t_last = now
        self._frames_last = self.frames
        elapsed = now - self.t0

        lines = [f"[Frame Counter] t={elapsed:6.1f}s | tramas: {self.frames} ({rate:.1f}/s)"]
        rows = []
        for name, b in sorted(self.beacons.items(), key=lambda kv: -kv[1]["rx"]):
            if self.ssid and name != self.ssid:
                continue
            period = b["bi"] * TU
            # esperados entre o primeiro e o ultimo beacon recebido desta rede
            expected = round((b["t_last"] - b["t_first"]) / period) + 1
            pdr = min(b["rx"] / expected, 1.0) if expected > 0 else 0.0
            lines.append(f"    beacons '{name}': {b['rx']} / {expected:.0f} esperados -> PDR {100*pdr:.1f}%")
            rows.append((name, b["rx"], expected, pdr))
        rx_m = sum(s["rx"] for s in self.mgmt.values())
        lost_m = sum(s["lost"] for s in self.mgmt.values())
        pdr_seq = rx_m / (rx_m + lost_m) if rx_m + lost_m else float("nan")
        lines.append(f"    gestao (numeros de sequencia): {rx_m} recebidas, {lost_m} perdidas -> PDR {100*pdr_seq:.1f}%")
        if self.label:
            lines.append(f"    [{self.label}]")
        print("\n".join(lines))

        if self.csv_file:
            new = not os.path.exists(self.csv_file)
            with open(self.csv_file, "a") as f:
                if new:
                    f.write("time_s,label,frames,frames_per_s,ssid,beacons_rx,beacons_expected,beacon_pdr,mgmt_rx,mgmt_lost,seq_pdr\n")
                if not rows:
                    rows = [("", 0, 0, float("nan"))]
                for name, rx, exp, pdr in rows:
                    f.write(f"{elapsed:.1f},\"{self.label}\",{self.frames},{rate:.2f},\"{name}\",{rx},{exp:.1f},{pdr:.4f},{rx_m},{lost_m},{pdr_seq:.4f}\n")

        d = pmt.make_dict()
        d = pmt.dict_add(d, pmt.intern("frames"), pmt.from_long(self.frames))
        d = pmt.dict_add(d, pmt.intern("frames_per_s"), pmt.from_double(rate))
        d = pmt.dict_add(d, pmt.intern("seq_pdr"), pmt.from_double(float(pdr_seq)))
        self.message_port_pub(pmt.intern("stats"), d)
