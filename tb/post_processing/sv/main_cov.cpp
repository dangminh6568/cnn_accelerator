// main toi thieu cho Verilator: chay den $finish roi ghi coverage.dat
#include "Vtb_post.h"
#include "verilated.h"
#include "verilated_cov.h"
int main(int argc, char** argv) {
    const std::unique_ptr<VerilatedContext> ctx{new VerilatedContext};
    ctx->commandArgs(argc, argv);
    const std::unique_ptr<Vtb_post> top{new Vtb_post{ctx.get()}};
    while (!ctx->gotFinish()) {
        top->eval();
        if (!top->eventsPending()) break;
        ctx->time(top->nextTimeSlot());
    }
    top->final();
    const char* f = "coverage.dat";
    ctx->coveragep()->write(f);
    return 0;
}
