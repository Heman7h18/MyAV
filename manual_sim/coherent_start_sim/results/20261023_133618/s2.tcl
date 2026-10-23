set s [lindex [lsearch -all -inline [get_scopes /tb_coherent_start/*] {*u_rx*}] 0]
puts "S=<$s>"
puts "A [get_objects $s/ibs_state]"
puts "B [get_objects -r $s/*state*]"
current_scope $s
puts "C [get_objects ibs_state]"
puts "D [get_objects now]"
current_scope /tb_coherent_start
puts "E [get_objects {/tb_coherent_start/\CH[0].u_rx /ibs_state}]"
quit
