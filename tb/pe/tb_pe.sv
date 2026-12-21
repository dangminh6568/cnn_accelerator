// Testbench SV tu kiem cho `pe` (Verilator --timing --assert --coverage).
// Bo sung cho cocotb: assertion SVA + code coverage. Model SV doc lap, scoreboard cycle-accurate.
`timescale 1ns/1ps
module tb_pe;
    logic clk = 0;
    logic rst_n;
    logic valid_in;
    logic signed [7:0]  weight_in, act_in;
    logic signed [15:0] data_out;
    logic valid_out;

    pe dut (.clk, .rst_n, .valid_in, .weight_in, .act_in, .data_out, .valid_out);
    pe_sva sva (.clk, .rst_n, .valid_in, .weight_in, .act_in, .data_out, .valid_out);

    always #5 clk = ~clk;

    // model (so nguyen)
    int m_data; bit m_valid;
    int errors = 0, softv = 0, cycles = 0;
    int seed = 1;

    task automatic model_reset(); m_data = 0; m_valid = 0; endtask

    // 1 cycle bat dau o canh xuong
    task automatic cyc(input bit v, input int w, input int a, input bit r);
        if (!r && rst_n) begin               // ha reset bat dong bo giua cycle
            model_reset();
            valid_in = v; weight_in = w; act_in = a; rst_n = 0;
            #1;
            if (!(data_out == 0 && valid_out == 0)) begin errors++; $display("ERR async reset khong ve 0"); end
        end else begin
            valid_in = v; weight_in = w; act_in = a; rst_n = r;
            // Khong co duong to hop vao->ra: sau khi doi dau vao, dau ra van la trang thai cu (canh len chua toi)
            #1;
            if (valid_out !== m_valid || data_out !== m_data) begin
                errors++; $display("ERR t=%0t duong to hop vao->ra: valid_out=%b data_out=%0d, model cu=%b/%0d", $time, valid_out, data_out, m_valid, m_data);
            end
        end
        @(posedge clk);
        if (!r) model_reset();
        else begin
            m_valid = v;
            if (v) m_data = w * a;
        end
        @(negedge clk);
        cycles++;
        if (valid_out !== m_valid) begin errors++; $display("ERR t=%0t valid_out=%b model=%b", $time, valid_out, m_valid); end
        else if (m_valid && data_out !== m_data) begin errors++; $display("ERR t=%0t data_out=%0d model=%0d (w=%0d a=%0d)", $time, data_out, m_data, w, a); end
        else if (!m_valid && data_out !== m_data) softv++;
    endtask

    function automatic int rnd8();
        int c = $urandom_range(0, 9);
        case (c)
            0: return -128; 1: return 127; 2: return 0; 3: return -1; 4: return 1;
            default: return $urandom_range(0, 255) - 128;
        endcase
    endfunction

    initial begin
        int w, a;
        void'($value$plusargs("SEED=%d", seed));
        void'($urandom(seed));
        rst_n = 0; valid_in = 0; weight_in = 0; act_in = 0; model_reset();
        @(negedge clk);   // reset ban dau
        @(posedge clk); @(negedge clk);
        // PE-01
        cyc(0,0,0,1);
        cyc(1,3,4,1); cyc(0,0,0,1); cyc(1,-3,4,1); cyc(1,3,-4,1); cyc(1,-3,-4,1); cyc(1,0,5,1);
        // PE-02 vet can
        for (w = -128; w < 128; w++) for (a = -128; a < 128; a++) cyc(1, w, a, 1);
        // PE-03/04/05
        repeat (4000) begin
            repeat ($urandom_range(1, 16)) cyc(1, rnd8(), rnd8(), 1);
            repeat ($urandom_range(1, 16)) cyc(0, rnd8(), rnd8(), 1);
        end
        // PE-06/07: reset
        cyc(1, 7, 7, 1);
        cyc(1, 11, 13, 0);                    // reset khi valid_out=1, data!=0, valid_in=1
        repeat (2) cyc(1, 17, 17, 0);
        cyc(1, -5, 6, 1);
        cyc(0, 1, 1, 1);
        cyc(0, 1, 1, 0);                      // reset khi valid_out=0, data!=0
        cyc(1, 0, 9, 1);
        cyc(0, 0, 0, 0);                      // reset khi valid_out=1, data=0, valid_in=0
        cyc(1, 4, 4, 1);
        // PE-08 reset ngau nhien
        repeat (60000) begin
            int r = $urandom_range(0, 99);
            if (r < 1)       begin repeat ($urandom_range(1,3)) cyc($urandom_range(0,1), rnd8(), rnd8(), 0); end
            else if (r < 45) cyc(0, rnd8(), rnd8(), 1);
            else             cyc(1, rnd8(), rnd8(), 1);
        end
        $display("TB_PE cycles=%0d errors=%0d soft04=%0d", cycles, errors, softv);
        if (errors == 0 && softv == 0) $display("TB_PE RESULT: PASS");
        else                          $display("TB_PE RESULT: FAIL");
        $finish;
    end

    // an toan: dung neu treo
    initial begin #50_000_000; $display("TB_PE RESULT: FAIL (timeout)"); $finish; end
endmodule
