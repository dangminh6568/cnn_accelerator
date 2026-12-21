// Main toi thieu cho Verilator --timing; ghi coverage.dat khi ket thuc.
#include <memory>
#include "Vtb_pe.h"
#include "verilated.h"
#include "verilated_cov.h"
int main(int argc, char** argv) {
    const std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    ctx->commandArgs(argc, argv);
    const std::unique_ptr<Vtb_pe> top{new Vtb_pe{ctx.get(), ""}};
    while (!ctx->gotFinish()) {
        top->eval();
        if (!top->eventsPending()) break;
        ctx->time(top->nextTimeSlot());
    }
    top->final();
#if VM_COVERAGE
    ctx->coveragep()->write("coverage.dat");
#endif
    return 0;
}
