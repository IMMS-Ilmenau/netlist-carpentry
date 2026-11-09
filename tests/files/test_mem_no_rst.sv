/* =====================================================================
-- Copyright 2026
-- IMMS GmbH
-- All rights reserved
--
-- ---------------------------------------------------------------------
-- Title: Small Memory without Reset for test cases
-- ---------------------------------------------------------------------
-- Associated Filename: test_mem_no_rst.sv
-- =====================================================================
*/

module test_mem_no_rst #(
    parameter ADDR_WIDTH  = 4,
    parameter DATA_WIDTH = 8,
    parameter SIZE       = 16
) (
    input  logic CLK,
    input  logic RST,
    input  logic                    CLK_EN,
    input  logic [ADDR_WIDTH-1:0]   A,
    input  logic [DATA_WIDTH-1:0]   D,
    output logic [DATA_WIDTH-1:0]   Q
);

// RAM matrix
(* ram_style = "block" *) logic [DATA_WIDTH-1:0] RAM_matrix [SIZE-1:0];
genvar i;
for (i = 0; i < SIZE; i = i + 1) begin : WR
    always_ff @(posedge CLK) begin
        RAM_matrix[i] <= D;
    end
end

// Some additional stuff to wrap reading for test complexity
logic [ADDR_WIDTH-1:0] addr;
always_ff @(posedge CLK, posedge RST) begin
    if (RST) begin
        addr <= 0;
    end else begin
        if (~CLK_EN) begin // capturing on low: test different parameters
            addr <= A;
        end
    end
end
assign Q = RAM_matrix[addr];

endmodule
