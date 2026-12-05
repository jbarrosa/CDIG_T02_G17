"""
Sync Short RT - detecao de tramas 802.11 com threshold ajustavel em tempo real.

Reimplementacao em Python (NumPy) do bloco "WiFi Sync Short" do gr-ieee802-11
(lib/sync_short.cc). Faz o mesmo que o original, mas o threshold, o
min_plateau e o min_gap podem ser mudados com o flowgraph a correr
(por exemplo com um QT GUI Range).

Entradas (iguais ao original):
  in0 (complex): amostras atrasadas de 16 (saida do Delay 16)
  in1 (complex): autocorrelacao a[n] (saida do Moving Average de window_size)
  in2 (float)  : autocorrelacao normalizada c[n] (saida do Divide)
Parametro extra:
  report (s)   : se > 0, escreve a cada `report` segundos quantas deteções fez.
                 Deteções - tramas descodificadas (Frame Counter) = falsos alarmes.
Saida:
  out (complex): amostras da trama, com o CFO grosseiro corrigido, e uma tag
                 "wifi_start" (valor = CFO grosseiro em rad/amostra) no inicio
                 de cada trama, tal como o original. Liga-se ao WiFi Sync Long.
"""

import time

import numpy as np
import pmt
from gnuradio import gr

SEARCH = 0
COPY = 1


class blk(gr.basic_block):
    def __init__(self, threshold=0.56, min_plateau=2, min_gap=480,
                 max_samples=540 * 80, samp_rate=20e6, verbose=False,
                 report=0.0):
        gr.basic_block.__init__(
            self,
            name="Sync Short RT",
            in_sig=[np.complex64, np.complex64, np.float32],
            out_sig=[np.complex64],
        )
        # Atributos com o mesmo nome dos parametros: o GRC cria callbacks,
        # por isso mudam em tempo real quando a variavel muda.
        self.threshold = threshold
        self.min_plateau = min_plateau
        self.min_gap = min_gap
        self.max_samples = max_samples
        self.samp_rate = samp_rate
        self.verbose = verbose
        self.report = report    # >0: escreve as deteções por segundo a cada `report` segundos

        self.set_tag_propagation_policy(gr.TPP_DONT)

        self._state = SEARCH
        self._plateau = 0          # amostras seguidas acima do limiar (transporte entre chamadas)
        self._copied = 0           # amostras copiadas da trama atual
        self._fo = 0.0             # CFO grosseiro (rad/amostra)
        self.detections = 0        # numero de tramas detetadas
        self._t_print = time.time()
        self._det_last = 0

    # ------------------------------------------------------------------ util
    def forecast(self, noutput_items, ninputs):
        return [noutput_items] * ninputs

    def _runs(self, cor):
        """Para cada amostra, quantas amostras seguidas (incluindo ela) estao
        acima do limiar, somando as que vinham da chamada anterior."""
        above = cor > self.threshold
        n = len(above)
        idx = np.arange(n)
        last_false = np.where(~above, idx, -1)
        last_false = np.maximum.accumulate(last_false)
        run = idx - last_false
        run = np.where(last_false < 0, run + self._plateau, run)
        run[~above] = 0
        return run

    def _new_frame(self, abs_val, out_offset, in_offset):
        self._fo = float(np.angle(abs_val)) / 16.0
        self.add_item_tag(0, out_offset,
                          pmt.string_to_symbol("wifi_start"),
                          pmt.from_double(self._fo),
                          pmt.string_to_symbol(self.name()))
        self.detections += 1
        if self.verbose:
            cfo_khz = self._fo * self.samp_rate / (2 * np.pi) / 1e3
            print(f"[Sync Short RT] trama {self.detections} na amostra {in_offset}, "
                  f"CFO grosseiro = {cfo_khz:.1f} kHz, threshold = {self.threshold:.2f}")

    def _maybe_report(self):
        if self.report and self.report > 0:
            now = time.time()
            dt = now - self._t_print
            if dt >= self.report:
                rate = (self.detections - self._det_last) / dt
                print(f"[Sync Short RT] deteções: {self.detections} ({rate:.1f}/s), threshold = {self.threshold:.2f}")
                self._t_print = now
                self._det_last = self.detections

    # ------------------------------------------------------------------ work
    def general_work(self, input_items, output_items):
        self._maybe_report()
        in0, in_abs, in_cor = input_items
        out = output_items[0]
        n = min(len(in0), len(in_abs), len(in_cor))
        if n == 0:
            return 0
        k = int(self.min_plateau) + 1

        if self._state == SEARCH:
            run = self._runs(in_cor[:n])
            hits = np.flatnonzero(run >= k)
            if hits.size:
                i = int(hits[0])
                self._state = COPY
                self._copied = 0
                self._plateau = 0
                self._new_frame(in_abs[i], self.nitems_written(0), self.nitems_read(0) + i)
                self.consume_each(i)
            else:
                self._plateau = int(min(run[-1], k))
                self.consume_each(n)
            return 0

        # COPY
        m = min(n, len(out), int(self.max_samples) - self._copied)
        if m <= 0:
            self._state = SEARCH
            return 0
        run = self._runs(in_cor[:m])
        copied_idx = self._copied + np.arange(m)
        hits = np.flatnonzero((run >= k) & (copied_idx > self.min_gap))

        if hits.size:
            j = int(hits[0])               # nova trama na amostra j
        else:
            j = m

        if j > 0:
            ph = -self._fo * (self._copied + np.arange(j))
            out[:j] = in0[:j] * np.exp(1j * ph).astype(np.complex64)

        if hits.size:
            self._copied = 0
            self._plateau = 0
            self._new_frame(in_abs[j], self.nitems_written(0) + j, self.nitems_read(0) + j)
        else:
            self._copied += j
            self._plateau = int(min(run[-1], k))
            if self._copied >= self.max_samples:
                self._state = SEARCH

        self.consume_each(j)
        return j
