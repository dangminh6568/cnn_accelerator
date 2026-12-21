# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, PORT_ONLY, FAST, RTL (de chay mutant)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/cfg_reg_block.sv
VERILOG_SOURCES = $(RTL)
COCOTB_TOPLEVEL = cfg_reg_block
COCOTB_TEST_MODULES = test_cfg
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
SIM_BUILD ?= sim_build_$(SEED)
include $(shell cocotb-config --makefiles)/Makefile.sim
