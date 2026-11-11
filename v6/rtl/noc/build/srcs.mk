# prints the Ettus UHD-3.15 simulation source list (read in place; nothing in the Ettus tree is written)
BASE_DIR := /home/avgarde-imsi-2/MyAV/fpga-uhd-3.15/usrp3/top
include $(BASE_DIR)/../lib/sim/Makefile.srcs
include $(BASE_DIR)/../sim/general/Makefile.srcs
include $(BASE_DIR)/../sim/axi/Makefile.srcs
include $(BASE_DIR)/../sim/control/Makefile.srcs
include $(BASE_DIR)/../sim/rfnoc/Makefile.srcs
design:
	@echo $(SIM_DESIGN_SRCS)
inc:
	@echo $(SIM_GENERAL_SRCS) $(SIM_AXI_SRCS) $(SIM_CONTROL_SRCS) $(SIM_RFNOC_SRCS)
