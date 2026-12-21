# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, PORT_ONLY, RTL (de chay mutant)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/weight_mem.sv
VERILOG_SOURCES = $(RTL) $(HERE)/weight_mem_wrap.sv
COCOTB_TOPLEVEL = weight_mem_wrap
COCOTB_TEST_MODULES = test_weight
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
SIM_BUILD ?= sim_build_$(SEED)
include $(shell cocotb-config --makefiles)/Makefile.sim
