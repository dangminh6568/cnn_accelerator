# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, PORT_ONLY, RTL (de chay mutant)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/post_processing.sv
VERILOG_SOURCES = $(RTL) $(HERE)/post_processing_wrap.sv
COCOTB_TOPLEVEL = post_processing_wrap
COCOTB_TEST_MODULES = test_post
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
SIM_BUILD ?= sim_build_$(SEED)
include $(shell cocotb-config --makefiles)/Makefile.sim
