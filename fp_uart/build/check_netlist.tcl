# check_netlist.tcl -- the fp_uart wiring in the ROUTED X310 netlist (CONSTRAINTS.md E8).
# The xsim testbench re-creates the x300_core.v wiring by hand; this checks the real one.
#   vivado -mode batch -nojournal -nolog -source check_netlist.tcl -tclargs <post_route.dcp> <result.txt>
# Read-only: opens the checkpoint, writes nothing else. Last line of the result: NETLIST PASS / FAIL.
set dcp [lindex $argv 0]
set fo  [open [lindex $argv 1] w]
set bad 0
proc res {ok msg} {
    global fo bad
    puts $fo "  [expr {$ok ? {PASS} : {FAIL}}]  $msg"
    if {!$ok} { set bad 1 }
}
proc one {pattern suffix} {
    # the cell objects whose name matches pattern and ends with suffix (bus brackets kept literal)
    set r {}
    foreach c [get_cells -hier -quiet -filter "NAME =~ $pattern"] {
        set n [get_property NAME $c]
        if {[string equal [string range $n end-[expr {[string length $suffix] - 1}] end] $suffix]} { lappend r $c }
    }
    return $r
}
proc ends_of {cell} {
    # names of the timing endpoints in the fanout of the cell's Q pin
    set p [get_pins -quiet -of_objects $cell -filter {REF_PIN_NAME == Q}]
    if {[llength $p] == 0} { return {} }
    set e [all_fanout -quiet -flat -endpoints_only $p]
    set names {}
    foreach x $e { lappend names [get_property NAME $x] }
    return $names
}
proc reaches {cell target} {
    global fo
    set names [ends_of $cell]
    puts $fo "        ([llength $names] endpoints from [get_property NAME $cell]: [lrange $names 0 4])"
    return [expr {[lsearch -exact $names $target] >= 0}]
}
open_checkpoint $dcp

set txd  [one {*fp_uart_x300_i/u_uart/txd_reg*} {txd_reg}]
set own3 [one {*fp_uart_x300_i/own_reg*} {own_reg[3]}]
set iob  [one {*fp_gpio_atr_inst/gpio_out_iob_reg*} {gpio_out_iob_reg[3]}]
set ddr  [one {*fp_gpio_atr_inst/gpio_ddr_reg_reg*} {gpio_ddr_reg_reg[3]}]
set frm  [one {*fp_uart_x300_i/u_uart/frames_sent_reg*} {frames_sent_reg[0]}]
proc nm {l} { return [expr {[llength $l] == 1 ? [get_property NAME [lindex $l 0]] : "missing ([llength $l] matches)"}] }
res [expr {[llength $txd] == 1}]  "UART txd register present: [nm $txd]"
res [expr {[llength $own3] == 1}] "ownership register bit 3 present: [nm $own3]"
res [expr {[llength $iob] == 1}]  "front-panel IOB output register, pin 3: [nm $iob]"
res [expr {[llength $ddr] == 1}]  "front-panel direction register, pin 3: [nm $ddr]"
res [expr {[llength $frm] == 1}]  "UART frames counter bit 0 present: [nm $frm]"
if {[llength $iob] == 1} {
    res [reaches [lindex $iob 0] {FrontPanelGpio[3]}] "[nm $iob] -> port FrontPanelGpio\[3\] (DB-15 pin 5)"
}
if {[llength $txd] == 1 && [llength $iob] == 1} {
    res [reaches [lindex $txd 0] "[nm $iob]/D"] "txd -> [nm $iob]/D (the UART drives Data\[3\])"
}
if {[llength $own3] == 1 && [llength $ddr] == 1} {
    res [reaches [lindex $own3 0] "[nm $ddr]/D"] "own\[3\] -> [nm $ddr]/D (pin 3 made an output)"
    res [string equal [get_property INIT [lindex $own3 0]] {1'b1}] "own\[3\] INIT = [get_property INIT [lindex $own3 0]] (owned from configuration)"
}
foreach b {0 1 2 3} want {1 1 0 0} {
    set c [one {*fp_uart_x300_i/own_pin_reg*} "own_pin_reg\[$b\]"]
    if {[llength $c] == 1} {
        res [string equal [get_property INIT [lindex $c 0]] "1'b$want"] "own_pin\[$b\] INIT = [get_property INIT [lindex $c 0]] (default pin 3 = 0011)"
    } else {
        res 0 "own_pin\[$b\] register not found"
    }
}
set en [one {*fp_uart_x300_i/own_en_reg*} {own_en_reg}]
res [expr {[llength $en] == 1 && [string equal [get_property INIT [lindex $en 0]] {1'b1}]}] "own_en INIT = [expr {[llength $en] == 1 ? [get_property INIT [lindex $en 0]] : {missing}}]"
if {[llength $frm] == 1} {
    set ends [ends_of [lindex $frm 0]]
    set hit [lsearch -all -inline -glob $ends {*noc_block_radio_core_i0/*}]
    res [expr {[llength $hit] > 0}] "UART status reaches radio 0's readback ([llength $hit] endpoints, e.g. [lindex $hit 0])"
    set hit1 [lsearch -all -inline -glob $ends {*noc_block_radio_core_i1/*}]
    res [expr {[llength $hit1] == 0}] "UART status does not reach radio 1 ([llength $hit1] endpoints)"
}
puts $fo "NETLIST [expr {$bad ? {FAIL} : {PASS}}]"
close $fo
exit $bad
