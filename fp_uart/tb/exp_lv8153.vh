// exp_lv8153.vh -- GENERATED literal table: expected UART byte for LV8153 address a, nibble n.
// Rule (datasheet SCLS555 p.3 + bench 2026-10-06): {D3..D0 or D7..D4, A2, A1, A0, ST1=1}.
function [7:0] exp_frame; input [2:0] a; input [3:0] n;
    case ({a, n})
        7'h00: exp_frame = 8'h01; 7'h01: exp_frame = 8'h11; 7'h02: exp_frame = 8'h21; 7'h03: exp_frame = 8'h31;
        7'h04: exp_frame = 8'h41; 7'h05: exp_frame = 8'h51; 7'h06: exp_frame = 8'h61; 7'h07: exp_frame = 8'h71;
        7'h08: exp_frame = 8'h81; 7'h09: exp_frame = 8'h91; 7'h0A: exp_frame = 8'hA1; 7'h0B: exp_frame = 8'hB1;
        7'h0C: exp_frame = 8'hC1; 7'h0D: exp_frame = 8'hD1; 7'h0E: exp_frame = 8'hE1; 7'h0F: exp_frame = 8'hF1;
        7'h10: exp_frame = 8'h03; 7'h11: exp_frame = 8'h13; 7'h12: exp_frame = 8'h23; 7'h13: exp_frame = 8'h33;
        7'h14: exp_frame = 8'h43; 7'h15: exp_frame = 8'h53; 7'h16: exp_frame = 8'h63; 7'h17: exp_frame = 8'h73;
        7'h18: exp_frame = 8'h83; 7'h19: exp_frame = 8'h93; 7'h1A: exp_frame = 8'hA3; 7'h1B: exp_frame = 8'hB3;
        7'h1C: exp_frame = 8'hC3; 7'h1D: exp_frame = 8'hD3; 7'h1E: exp_frame = 8'hE3; 7'h1F: exp_frame = 8'hF3;
        7'h20: exp_frame = 8'h05; 7'h21: exp_frame = 8'h15; 7'h22: exp_frame = 8'h25; 7'h23: exp_frame = 8'h35;
        7'h24: exp_frame = 8'h45; 7'h25: exp_frame = 8'h55; 7'h26: exp_frame = 8'h65; 7'h27: exp_frame = 8'h75;
        7'h28: exp_frame = 8'h85; 7'h29: exp_frame = 8'h95; 7'h2A: exp_frame = 8'hA5; 7'h2B: exp_frame = 8'hB5;
        7'h2C: exp_frame = 8'hC5; 7'h2D: exp_frame = 8'hD5; 7'h2E: exp_frame = 8'hE5; 7'h2F: exp_frame = 8'hF5;
        7'h30: exp_frame = 8'h07; 7'h31: exp_frame = 8'h17; 7'h32: exp_frame = 8'h27; 7'h33: exp_frame = 8'h37;
        7'h34: exp_frame = 8'h47; 7'h35: exp_frame = 8'h57; 7'h36: exp_frame = 8'h67; 7'h37: exp_frame = 8'h77;
        7'h38: exp_frame = 8'h87; 7'h39: exp_frame = 8'h97; 7'h3A: exp_frame = 8'hA7; 7'h3B: exp_frame = 8'hB7;
        7'h3C: exp_frame = 8'hC7; 7'h3D: exp_frame = 8'hD7; 7'h3E: exp_frame = 8'hE7; 7'h3F: exp_frame = 8'hF7;
        7'h40: exp_frame = 8'h09; 7'h41: exp_frame = 8'h19; 7'h42: exp_frame = 8'h29; 7'h43: exp_frame = 8'h39;
        7'h44: exp_frame = 8'h49; 7'h45: exp_frame = 8'h59; 7'h46: exp_frame = 8'h69; 7'h47: exp_frame = 8'h79;
        7'h48: exp_frame = 8'h89; 7'h49: exp_frame = 8'h99; 7'h4A: exp_frame = 8'hA9; 7'h4B: exp_frame = 8'hB9;
        7'h4C: exp_frame = 8'hC9; 7'h4D: exp_frame = 8'hD9; 7'h4E: exp_frame = 8'hE9; 7'h4F: exp_frame = 8'hF9;
        7'h50: exp_frame = 8'h0B; 7'h51: exp_frame = 8'h1B; 7'h52: exp_frame = 8'h2B; 7'h53: exp_frame = 8'h3B;
        7'h54: exp_frame = 8'h4B; 7'h55: exp_frame = 8'h5B; 7'h56: exp_frame = 8'h6B; 7'h57: exp_frame = 8'h7B;
        7'h58: exp_frame = 8'h8B; 7'h59: exp_frame = 8'h9B; 7'h5A: exp_frame = 8'hAB; 7'h5B: exp_frame = 8'hBB;
        7'h5C: exp_frame = 8'hCB; 7'h5D: exp_frame = 8'hDB; 7'h5E: exp_frame = 8'hEB; 7'h5F: exp_frame = 8'hFB;
        7'h60: exp_frame = 8'h0D; 7'h61: exp_frame = 8'h1D; 7'h62: exp_frame = 8'h2D; 7'h63: exp_frame = 8'h3D;
        7'h64: exp_frame = 8'h4D; 7'h65: exp_frame = 8'h5D; 7'h66: exp_frame = 8'h6D; 7'h67: exp_frame = 8'h7D;
        7'h68: exp_frame = 8'h8D; 7'h69: exp_frame = 8'h9D; 7'h6A: exp_frame = 8'hAD; 7'h6B: exp_frame = 8'hBD;
        7'h6C: exp_frame = 8'hCD; 7'h6D: exp_frame = 8'hDD; 7'h6E: exp_frame = 8'hED; 7'h6F: exp_frame = 8'hFD;
        7'h70: exp_frame = 8'h0F; 7'h71: exp_frame = 8'h1F; 7'h72: exp_frame = 8'h2F; 7'h73: exp_frame = 8'h3F;
        7'h74: exp_frame = 8'h4F; 7'h75: exp_frame = 8'h5F; 7'h76: exp_frame = 8'h6F; 7'h77: exp_frame = 8'h7F;
        7'h78: exp_frame = 8'h8F; 7'h79: exp_frame = 8'h9F; 7'h7A: exp_frame = 8'hAF; 7'h7B: exp_frame = 8'hBF;
        7'h7C: exp_frame = 8'hCF; 7'h7D: exp_frame = 8'hDF; 7'h7E: exp_frame = 8'hEF; 7'h7F: exp_frame = 8'hFF;
        default: exp_frame = 8'hXX;
    endcase
endfunction
