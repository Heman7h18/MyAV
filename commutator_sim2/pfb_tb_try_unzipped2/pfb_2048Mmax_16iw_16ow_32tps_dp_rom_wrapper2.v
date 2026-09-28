// ---------------------------------------------------------------------------
// Simulation-only wrapper.
//
// mem_ctrl_pfb_2048Mmax_16iw_16ow_32tps.v instantiates a module named
//   pfb_2048Mmax_16iw_16ow_32tps_dp_rom
// but the coefficient-ROM file you provided (pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v)
// declares its module as
//   pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom
// (note the extra "2x_"). Port list/order is identical, so this thin wrapper
// just renames it for elaboration -- no functional change, no data duplication
// (it's a single instantiation, not a copy of the 3 MB coefficient table).
//
// Worth double-checking in your real project: either the "_2x_" file is a
// leftover/alternate variant and the correctly-named ROM lives elsewhere in
// your source tree (in which case just drop this wrapper and use the real
// file), or this mismatch also exists in your Vivado project and would need
// the same fix (or a simple rename) there too.
// ---------------------------------------------------------------------------
module pfb_2048Mmax_16iw_16ow_32tps_dp_rom2
(
  input clk,
  input wea,
  input [24:0] dia,
  input [15:0] addra,
  input [15:0] addrb,
  output [24:0] dob
);

pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom u_rom (
  .clk(clk),
  .wea(wea),
  .dia(dia),
  .addra(addra),
  .addrb(addrb),
  .dob(dob)
);

endmodule
