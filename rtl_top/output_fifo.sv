module output_fifo #(
    parameter QUANT_OUT        =  8,
    parameter COUT_TILE        =  8,
    parameter OFIFO_DEPTH      = 16,
    parameter PIPE_DELAY_TOTAL =  9
) (
    input logic clk, rst_n,

// write side  //
    input logic valid_in,
    input logic signed [QUANT_OUT-1:0] data_in [COUT_TILE -1:0],

//  read sign  //
    output logic valid_out,
    input logic  ready_out,
    output logic signed [(QUANT_OUT*COUT_TILE)-1:0] data_out,

//  control signal  FSM  //
    output logic ofifo_almost_full,
    input logic soft_reset,

//  debug  //
    output logic ofifo_overflow,
    output logic ofifo_empty
);



//  package data_in  //
logic [(QUANT_OUT*COUT_TILE)-1:0] packed_in;
genvar i;
generate
    for(i=0 ; i <COUT_TILE ; i++) begin
        assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i];
    end
endgenerate




logic [(QUANT_OUT*COUT_TILE)-1:0] fifo_mem [0:OFIFO_DEPTH-1];
logic [3:0] wr_ptr;
logic [3:0] rd_ptr;
logic [4:0] count;


logic wr_en;
assign wr_en = (count < OFIFO_DEPTH)  && valid_in;
logic rd_en;
assign rd_en = valid_out && ready_out;

always_ff @(posedge clk or negedge rst_n) begin
    if(!rst_n) begin
        wr_ptr   <= 0;
        rd_ptr   <= 0;
        fifo_mem <= '0;
        count    <= 0;
        ofifo_overflow <= 0;
    end else begin
        if(soft_reset) begin
            wr_ptr   <= 0;
            rd_ptr   <= 0;
            fifo_mem <= '0;
            count    <= 0;
            ofifo_overflow <= 0;
        end else begin


            if (wr_en) begin
                    fifo_mem[wr_ptr] <= packed_in;
                    wr_ptr <= wr_ptr + 1;
                end


            if(rd_en)begin
                    rd_ptr <= rd_ptr + 1;
                end


            if(wr_en && !rd_en) begin
                count <= count + 1;
            end
            if(!wr_en && rd_en) begin
                count <= count - 1;
            end

            if (valid_in && (count == OFIFO_DEPTH)) begin
                ofifo_overflow <= 1'b1;
            end

        end

       
    end
end


assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);
assign data_out = fifo_mem [rd_ptr];
assign valid_out = (count != 0); 
assign ofifo_empty = (count ==0);
    
endmodule
