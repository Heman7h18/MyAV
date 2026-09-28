import numpy as np
from gnuradio import gr

class blk(gr.sync_block):
    """
    16-Channel Energy-Based Automatic Channel Router
    Continuously monitors the RF power of all 16 channels from deinterleave.
    Routes the loudest channel that exceeds threshold_db to the output.
    Maintains lock during DMR TDMA 30ms burst gaps using hang_time_ms.
    Outputs zeros (silence) when all channels are below threshold.
    """
    def __init__(self, threshold_db=-50.0, hang_time_ms=350.0, sample_rate=25000):
        gr.sync_block.__init__(
            self,
            name="Auto Channel Router",
            in_sig=[np.complex64] * 16,
            out_sig=[np.complex64]
        )
        self.threshold_db = float(threshold_db)
        self.hang_samples_total = int(float(hang_time_ms) * float(sample_rate) / 1000.0)
        self.hang_counter = 0
        self.current_ch = -1
        self.sample_rate = sample_rate

    def set_threshold_db(self, threshold_db):
        self.threshold_db = float(threshold_db)

    def work(self, input_items, output_items):
        n = len(output_items[0])
        if n == 0:
            return 0

        powers = [float(np.mean(np.abs(input_items[i])**2)) for i in range(16)]
        best_ch = int(np.argmax(powers))
        best_p_db = 10.0 * np.log10(max(powers[best_ch], 1e-12))

        if best_p_db >= self.threshold_db:
            if best_ch != self.current_ch:
                print(f"[AUTO-ROUTER] Active Signal on Ch {best_ch} ({best_p_db:.1f} dBFS) -> Decoding Ch {best_ch}")
                self.current_ch = best_ch
            self.hang_counter = self.hang_samples_total
        else:
            if self.hang_counter > 0:
                self.hang_counter -= n
            else:
                if self.current_ch != -1:
                    print(f"[AUTO-ROUTER] Signal Dropped (< {self.threshold_db:.0f} dBFS) -> Squelched (Scanning 16 channels...)")
                    self.current_ch = -1

        if self.current_ch >= 0:
            output_items[0][:] = input_items[self.current_ch][:n]
        else:
            output_items[0][:] = 0.0

        return n
