# cocotb + Icarus Verilog (4 trang thai: can cho PEA-11). Chay: make   (PEA_RTL=... de doi file pe_array, PE_RTL=... doi pe)
SIM ?= icarus
TOPLEVEL_LANG = verilog
PE_RTL  ?= $(CURDIR)/../../rtl/pe.sv
PEA_RTL ?= $(CURDIR)/../../rtl/pe_array.sv
VERILOG_SOURCES = $(PE_RTL) $(PEA_RTL) $(CURDIR)/pe_array_wrap.sv
COMPILE_ARGS += -g2012
COCOTB_TOPLEVEL = pe_array_wrap
COCOTB_TEST_MODULES = test_pe_array
SIM_BUILD ?= $(CURDIR)/../../build/sim_pea
COCOTB_RESULTS_FILE ?= $(CURDIR)/../../build/results_pea.xml
include $(shell cocotb-config --makefiles)/Makefile.sim
