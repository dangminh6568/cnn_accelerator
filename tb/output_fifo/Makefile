# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, PORT_ONLY, FAST, RTL (de chay mutant)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/output_fifo.sv
# Icarus 12 chua ho tro gan ca mang (fifo_mem <= '0): ban sao CHI cho Icarus thay bang vong for, RTL goc khong sua.
SIM_BUILD ?= sim_build_$(SEED)
ICRTL := $(SIM_BUILD)/rtl_icarus.sv
_ := $(shell mkdir -p $(SIM_BUILD) && sed -E "s/fifo_mem <= '0;/for (int zi = 0; zi < OFIFO_DEPTH; zi++) fifo_mem[zi] <= '0;/" $(RTL) > $(ICRTL))
VERILOG_SOURCES = $(ICRTL) $(HERE)/output_fifo_wrap.sv
COCOTB_TOPLEVEL = output_fifo_wrap
COCOTB_TEST_MODULES = test_ofifo
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
SIM_BUILD ?= sim_build_$(SEED)
include $(shell cocotb-config --makefiles)/Makefile.sim
