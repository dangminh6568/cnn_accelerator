# cocotb + Icarus Verilog (4 trang thai: can cho PE-09). Chay: make  (RTL=... de doi file RTL)
SIM ?= icarus
TOPLEVEL_LANG = verilog
RTL ?= $(CURDIR)/../../rtl/pe.sv
VERILOG_SOURCES = $(RTL)
COMPILE_ARGS += -g2012
COCOTB_TOPLEVEL = pe
COCOTB_TEST_MODULES = test_pe
SIM_BUILD ?= $(CURDIR)/../../build/sim_pe
COCOTB_RESULTS_FILE ?= $(CURDIR)/../../build/results_pe.xml
include $(shell cocotb-config --makefiles)/Makefile.sim
