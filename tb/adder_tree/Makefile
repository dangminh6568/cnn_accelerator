# cocotb + Icarus Verilog (4 trang thai). Chay: make   (TREE_RTL=... de doi file adder_tree)
SIM ?= icarus
TOPLEVEL_LANG = verilog
TREE_RTL ?= $(CURDIR)/../../rtl/adder_tree.sv
VERILOG_SOURCES = $(TREE_RTL) $(CURDIR)/adder_tree_wrap.sv
COMPILE_ARGS += -g2012
COCOTB_TOPLEVEL = adder_tree_wrap
COCOTB_TEST_MODULES = test_adder_tree
SIM_BUILD ?= $(CURDIR)/../../build/sim_tree
COCOTB_RESULTS_FILE ?= $(CURDIR)/../../build/results_tree.xml
include $(shell cocotb-config --makefiles)/Makefile.sim
