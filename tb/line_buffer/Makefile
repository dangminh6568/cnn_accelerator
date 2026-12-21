# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, K1 (1 = them K=1 vao moi test), RTL (de chay mutant / ban sua)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/line_buffer.sv
SIM_BUILD ?= sim_build_$(SEED)
# Icarus 12 khong nhan 'fsm_d = cond ? S_A : S_B' (enum) trong control_fsm: ban sao CHI cho Icarus, RTL goc khong sua.
FSMRTL ?= $(HERE)/../../rtl/control_fsm.sv
ICFSM := $(SIM_BUILD)/control_fsm_ic.sv
_ := $(shell mkdir -p $(SIM_BUILD) && sed -E "s/fsm_d = ([^;?]+) \? (S_[A-Z_]+) : (S_[A-Z_]+);/fsm_d = fsm_t'(\1 ? \2 : \3);/" $(FSMRTL) > $(ICFSM))
VERILOG_SOURCES = $(ICFSM) $(RTL) $(HERE)/lbuf_wrap.sv
COCOTB_TOPLEVEL = lbuf_wrap
COCOTB_TEST_MODULES = test_lbuf
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
