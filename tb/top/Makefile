# cocotb 2.x + Icarus 12.  Bien moi truong: SEED, N_LAYERS, FIX (1 = control_fsm da sua OI-02), RESNET (1 = 9 run), TOP (conv_accel_top.sv hoac mutant)
SIM ?= verilator
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
ROOT ?= $(HERE)/../..
RT := $(ROOT)/rtl_top
FIX ?= 0
SEED ?= 1
SIM_BUILD ?= sim_build_$(SIM)_$(FIX)_$(SEED)
TOP ?= $(RT)/conv_accel_top.sv
ifeq ($(FIX),1)
FSMSRC := $(RT)/control_fsm_fixed.sv
else
FSMSRC := $(RT)/control_fsm_orig.sv
endif
ifdef FSMOVR
FSMSRC := $(FSMOVR)
endif
# Icarus 12: (1) enum tu ternary trong control_fsm, (2) gan ca mang trong output_fifo -> ban sao CHI cho Icarus, RTL goc khong sua.
_ := $(shell mkdir -p $(SIM_BUILD) && sed -E "s/fsm_d = ([^;?]+) \? (S_[A-Z_]+) : (S_[A-Z_]+);/fsm_d = fsm_t'(\1 ? \2 : \3);/" $(FSMSRC) > $(SIM_BUILD)/control_fsm_ic.sv && sed -E "s/fifo_mem <= '0;/for (int zi = 0; zi < OFIFO_DEPTH; zi++) fifo_mem[zi] <= '0;/" $(RT)/output_fifo.sv > $(SIM_BUILD)/output_fifo_ic.sv)
VERILOG_SOURCES = $(SIM_BUILD)/control_fsm_ic.sv $(SIM_BUILD)/output_fifo_ic.sv $(RT)/pe.sv $(RT)/pe_array.sv $(RT)/adder_tree.sv $(RT)/accumulator_bank.sv \
  $(RT)/bias_mem.sv $(RT)/cfg_reg_block.sv $(RT)/post_processing.sv $(RT)/skip_mem.sv $(RT)/weight_mem.sv $(RT)/line_buffer.sv $(TOP)
COCOTB_TOPLEVEL = conv_accel_top
COCOTB_TEST_MODULES = test_top
ifeq ($(SIM),icarus)
COMPILE_ARGS += -g2012
else
# Verilator 5 (2 trang thai). Cac canh bao do do rong bit cua RTL goc da duoc ghi o cac bao cao module; khong chan.
COMPILE_ARGS += -Wno-fatal -Wno-lint -Wno-style -Wno-WIDTH --top-module conv_accel_top --timing -O1
EXTRA_ARGS += -Wno-fatal -Wno-lint -Wno-style -Wno-WIDTH --timing
endif
export FIX
export PYTHONPATH := $(HERE):$(ROOT)/model:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
