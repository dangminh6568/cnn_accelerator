# cocotb 2.x + Icarus. Bien moi truong: SEED, N_RAND, PORT_ONLY, RTL (de chay mutant)
SIM ?= icarus
TOPLEVEL_LANG = verilog
HERE := $(abspath .)
RTL ?= $(HERE)/../../rtl/control_fsm.sv
# Icarus 12 khong nhan phep gan enum tu toan tu ba ngoi khi khong ep kieu (hop le theo SV): ban sao CHI cho Icarus, RTL goc khong sua.
SIM_BUILD ?= sim_build_$(SEED)
ICRTL := $(SIM_BUILD)/rtl_icarus.sv
_ := $(shell mkdir -p $(SIM_BUILD) && sed -E "s/fsm_d = ([^;?]+) \? (S_[A-Z_]+) : (S_[A-Z_]+);/fsm_d = fsm_t'(\1 ? \2 : \3);/" $(RTL) > $(ICRTL))
VERILOG_SOURCES = $(ICRTL)
COCOTB_TOPLEVEL = control_fsm
COCOTB_TEST_MODULES = test_fsm
COMPILE_ARGS += -g2012
export PYTHONPATH := $(HERE):$(HERE)/../../model:$(PYTHONPATH)
SIM_BUILD ?= sim_build_$(SEED)
include $(shell cocotb-config --makefiles)/Makefile.sim
