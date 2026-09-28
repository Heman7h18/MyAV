import numpy as np
from gnuradio import gr, blocks, filter, analog
import math

class test_pfb_samples(gr.top_block):
    def __init__(self):
        gr.top_block.__init__(self, "Test PFB Samples")
        
        samp_rate = 16e6
        nchans = 16
        ip = 100e3
        ip_freq_shift = 1e6
        
        # Load user's LPF taps
        lpf_loader = filter.file_taps_loader('/home/avgarde/LPF_16e6_53', False)
        taps = lpf_loader.get_taps()
        
        # Signal source: 100 kHz
        self.src = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, ip, 1.0, 0)
        # Rotator: 1 MHz
        self.rot = blocks.rotator_cc(2.0*math.pi*ip_freq_shift/samp_rate)
        self.throttle = blocks.throttle(gr.sizeof_gr_complex, samp_rate)
        
        # PFB Channelizer
        self.pfb = filter.pfb.channelizer_ccf(nchans, taps, 1.0)
        self.pfb.set_channel_map(list(range(nchans)))
        
        # Sinks for all channels
        self.sinks = [blocks.vector_sink_c() for _ in range(nchans)]
        
        self.connect(self.src, self.rot, self.throttle, (self.pfb, 0))
        for i in range(nchans):
            self.connect((self.pfb, i), self.sinks[i])

if __name__ == "__main__":
    tb = test_pfb_samples()
    tb.start()
    import time
    time.sleep(0.5)
    tb.stop()
    tb.wait()
    
    print("Checking for NaN/inf in each channel:")
    for i in range(16):
        data = np.array(tb.sinks[i].data())
        nans = np.isnan(data).sum()
        infs = np.isinf(data).sum()
        print(f"Ch {i:2d}: length={len(data)}, NaNs={nans}, Infs={infs}, min={np.min(data)}, max={np.max(data)}")

