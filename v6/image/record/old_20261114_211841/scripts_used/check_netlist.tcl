# check_netlist.tcl -- the fp_uart wiring in the ROUTED X310 netlist (CONSTRAINTS.md E8).
# The xsim testbench re-creates the x300_core.v wiring by hand; this checks the real one:
#  * Data[1] (DB-15 pin 3): its output register is fed by the UART's txd register and nothing else,
#    it reaches the port, and the pad is a constant OUTPUT (tristate control traced to a constant,
#    polarity evaluated -- a constant input fails);
#  * Data[0], Data[2..11]: output and direction come from radio 0's stock fp_gpio_atr (db_fe 0)
#    and from nothing in fp_uart or another db_fe core;
#  * the UART status reaches radio 0's readback, not radio 1's.
#   vivado -mode batch -nojournal -nolog -source check_netlist.tcl -tclargs <post_route.dcp> <result.txt>
# Read-only: opens the checkpoint, writes nothing else. Last line of the result: NETLIST PASS / FAIL.
set dcp [lindex $argv 0]
set fo  [open [lindex $argv 1] w]
set bad 0
set STOCK  {*genblk4\[0\].db_fe_core_i/db_control_i/fp_gpio_atr/*}
set OTHERS {*genblk4\[[123]\].db_fe_core_i/*}
proc res {ok msg} {
    global fo bad
    puts $fo "  [expr {$ok ? {PASS} : {FAIL}}]  $msg"
    if {!$ok} { set bad 1 }
}
proc note {msg} { global fo; puts $fo "        $msg" }
proc one {pattern suffix} {
    # the cell objects whose name matches pattern and ends with suffix (bus brackets kept literal)
    set r {}
    foreach c [get_cells -hier -quiet -filter "NAME =~ $pattern"] {
        set n [get_property NAME $c]
        if {[string equal [string range $n end-[expr {[string length $suffix] - 1}] end] $suffix]} { lappend r $c }
    }
    return $r
}
proc names {objs} { set n {}; foreach x $objs { lappend n [get_property NAME $x] }; return $n }
proc nm {l} { return [expr {[llength $l] == 1 ? [get_property NAME [lindex $l 0]] : "missing ([llength $l] matches)"}] }
proc pin_of {cell p} { return [get_pins -quiet -of_objects $cell -filter "REF_PIN_NAME == $p"] }
proc ends_of {cell} { return [names [all_fanout -quiet -flat -endpoints_only [pin_of $cell Q]]] }
proc starts_of {pin} { return [names [all_fanin -quiet -flat -startpoints_only $pin]] }
# constant on a pin: 0 / 1, or "" if the pin is driven by logic
proc const_of {pin} {
    set n [get_nets -quiet -of_objects $pin]
    if {![llength $n]} { return "" }
    set ty [get_property TYPE $n]
    if {$ty eq "GROUND"} { return 0 }
    if {$ty eq "POWER"}  { return 1 }
    set d [get_cells -quiet -of_objects [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == OUT}]]
    if {[llength $d] == 1} {
        if {[get_property REF_NAME $d] eq "GND"} { return 0 }
        if {[get_property REF_NAME $d] eq "VCC"} { return 1 }
    }
    return ""
}
proc drv_cell {pin} {
    set n [get_nets -quiet -of_objects $pin]
    if {![llength $n]} { return {} }
    return [get_cells -quiet -of_objects [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == OUT}]]
}
# the pad of FrontPanelGpio[k]: OUT (constant output), IN (constant input), VAR (logic) or UNKNOWN
proc pad_dir {k} {
    set port [get_ports -quiet "FrontPanelGpio\[$k\]"]
    set bufs [get_cells -quiet -of_objects [get_nets -quiet -of_objects $port]]
    set t {}
    foreach b $bufs { set tp [pin_of $b T]; if {[llength $tp]} { set t $tp } }
    if {![llength $t]} {
        foreach b $bufs { if {[string match OBUF* [get_property REF_NAME $b]]} { return "OUT (output buffer [get_property REF_NAME $b], no tristate)" } }
        return "UNKNOWN (no tristate pin, buffers: [names $bufs])"
    }
    # walk back from T: inverters (LUT1 INIT 1), buffers (LUT1 INIT 2), then a register or a constant
    set inv 0; set p $t; set path {}
    for {set i 0} {$i < 4} {incr i} {
        set c [const_of $p]
        if {$c ne ""} { set v [expr {$c ^ $inv}]; return [expr {$v ? "IN (T = 1 through [join $path {<-}])" : "OUT (T = 0 through [join $path {<-}])"}] }
        set d [drv_cell $p]
        if {[llength $d] != 1} { return "UNKNOWN (T driver [names $d])" }
        set rn [get_property REF_NAME $d]; lappend path "$rn [get_property NAME $d]"
        if {$rn eq "LUT1"} {
            set init [get_property INIT $d]
            if {$init eq "2'h1" || $init eq "2'b01"} { set inv [expr {$inv ^ 1}] } elseif {!($init eq "2'h2" || $init eq "2'b10")} { return "UNKNOWN (LUT1 INIT $init)" }
            set p [pin_of $d I0]
        } elseif {[string match FD* $rn]} {
            if {[get_property -quiet IS_D_INVERTED $d] eq "1"} { set inv [expr {$inv ^ 1}] }
            set c [const_of [pin_of $d D]]
            if {$c eq ""} { return "VAR (direction register [get_property NAME $d] fed by logic)" }
            set v [expr {$c ^ $inv}]
            return [expr {$v ? "IN (register D = $c through [join $path {<-}])" : "OUT (register D = $c through [join $path {<-}])"}]
        } else {
            return "VAR ([join $path {<-}])"
        }
    }
    return "UNKNOWN (path too deep: [join $path {<-}])"
}
proc any_match {lst pat} { foreach x $lst { if {[string match $pat $x]} { return 1 } }; return 0 }
open_checkpoint $dcp

# ---------------------------------------------------------------- Data[1] = DB-15 pin 3 = UART
set txd [one {*fp_uart_x300_i/u_uart/txd_reg*} {txd_reg}]
set frm [one {*fp_uart_x300_i/u_uart/frames_sent_reg*} {frames_sent_reg[0]}]
set iob1 [one {*fp_gpio_atr_inst/gpio_out_iob_reg*} {gpio_out_iob_reg[1]}]
res [expr {[llength $txd] == 1}]  "UART txd register present: [nm $txd]"
res [expr {[llength $frm] == 1}]  "UART frames counter bit 0 present: [nm $frm]"
res [expr {[llength $iob1] == 1}] "front-panel IOB output register, Data\[1\]: [nm $iob1]"
if {[llength $iob1] == 1} {
    set e [ends_of [lindex $iob1 0]]
    note "([llength $e] endpoints from [nm $iob1]: [lrange $e 0 3])"
    res [expr {[lsearch -exact $e {FrontPanelGpio[1]}] >= 0}] "[nm $iob1] -> port FrontPanelGpio\[1\] (DB-15 pin 3)"
    set s [starts_of [pin_of [lindex $iob1 0] D]]
    note "(sources of [nm $iob1]/D: $s)"
    if {[llength $txd] == 1} {
        res [expr {[llength $s] == 1 && [lindex $s 0] eq "[nm $txd]/C"}] "Data\[1\] output is the UART's txd and nothing else"
    }
}
set d1 [pad_dir 1]
note "(Data\[1\] pad: $d1)"
res [string match "OUT*" $d1] "Data\[1\] (DB-15 pin 3) is a constant output"

# ---------------------------------------------------------------- the other 11 pins = stock
foreach k {0 2 3 4 5 6 7 8 9 10 11} {
    set iob [one {*fp_gpio_atr_inst/gpio_out_iob_reg*} "gpio_out_iob_reg\[$k\]"]
    if {[llength $iob] != 1} { res 0 "Data\[$k\] IOB output register not found"; continue }
    set so [starts_of [pin_of [lindex $iob 0] D]]
    set dk [pad_dir $k]
    # direction sources: through the direction register if there is one
    set ddr [one {*fp_gpio_atr_inst/gpio_ddr_reg_reg*} "gpio_ddr_reg_reg\[$k\]"]
    set sd [expr {[llength $ddr] == 1 ? [starts_of [pin_of [lindex $ddr 0] D]] : {}}]
    set ok [expr {[any_match $so $STOCK] && ![any_match $so *fp_uart_x300_i*] && ![any_match $so $OTHERS]
                  && [string match "VAR*" $dk] && [any_match $sd "*fp_gpio_atr/gpio_ddr_reg\\\[$k\\\]/C"]
                  && ![any_match $sd *fp_uart_x300_i*] && ![any_match $sd $OTHERS]}]
    if {!$ok} { note "(Data\[$k\]: out sources [lrange $so 0 3]; pad $dk; ddr sources [lrange $sd 0 3])" }
    res $ok "Data\[$k\] (DB-15 pin [expr {$k + 2}]) output and direction from radio 0's stock fp_gpio_atr only"
}

# ---------------------------------------------------------------- readback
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
