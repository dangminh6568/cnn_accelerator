# cocotb + Icarus Verilog (4 trang thai). Chay: make   (ACC_RTL=... de doi file accumulator_bank)
SIM ?= icarus
TOPLEVEL_LANG = verilog
ACC_RTL ?= $(CURDIR)/../../rtl/accumulator_bank.sv
VERILOG_SOURCES = $(ACC_RTL) $(CURDIR)/accumulator_bank_wrap.sv
COMPILE_ARGS += -g2012
COCOTB_TOPLEVEL = accumulator_bank_wrap
COCOTB_TEST_MODULES = test_accumulator_bank
SIM_BUILD ?= $(CURDIR)/../../build/sim_acc
COCOTB_RESULTS_FILE ?= $(CURDIR)/../../build/results_acc.xml
include $(shell cocotb-config --makefiles)/Makefile.sim
