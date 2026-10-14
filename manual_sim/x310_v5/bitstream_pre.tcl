# write_bitstream tcl.pre -- the three properties build_x300.tcl / impl_incr.tcl set before write_bitstream
set_property BITSTREAM.STARTUP.MATCH_CYCLE  NoWait  [get_designs *]
set_property BITSTREAM.GENERAL.COMPRESS     False   [get_designs *]
set_property BITSTREAM.CONFIG.CONFIGRATE    6       [get_designs *]
