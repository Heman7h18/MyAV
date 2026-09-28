`timescale 1ns/1ps

module rfnoc_gain_block_tb;

  // 1. Clock and Reset Signals
  reg clk = 0;
  reg reset = 1;
  always #5 clk = ~clk; // 100 MHz clock (10ns period)

  // 2. Settings Register Interface
  reg         set_stb  = 0;
  reg  [7:0]  set_addr = 0;
  reg  [31:0] set_data = 0;

  // 3. Input AXI-Stream Interface
  reg  [31:0] s_axis_tdata  = 0;
  reg         s_axis_tvalid = 0;
  wire        s_axis_tready;

  // 4. Output AXI-Stream Interface
  wire [31:0] m_axis_tdata;
  wire        m_axis_tvalid;
  reg         m_axis_tready = 1; // Always ready to accept output

  // 5. Instantiate the Device Under Test (DUT)
  rfnoc_gain_block dut (
    .clk(clk),
    .reset(reset),
    .set_stb(set_stb),
    .set_addr(set_addr),
    .set_data(set_data),
    .s_axis_tdata(s_axis_tdata),
    .s_axis_tvalid(s_axis_tvalid),
    .s_axis_tready(s_axis_tready),
    .m_axis_tdata(m_axis_tdata),
    .m_axis_tvalid(m_axis_tvalid),
    .m_axis_tready(m_axis_tready)
  );

  // Helper task to write to a settings register
  task write_reg(input [7:0] addr, input [31:0] data);
    begin
      @(posedge clk);
      set_addr = addr;
      set_data = data;
      set_stb  = 1; // Strobe high for 1 clock cycle
      @(posedge clk);
      set_stb  = 0; // Strobe low
    end
  endtask

  // Helper task to send one IQ sample
  task send_sample(input signed [15:0] real_val, input signed [15:0] imag_val);
    begin
      @(posedge clk);
      s_axis_tdata  = {real_val, imag_val};
      s_axis_tvalid = 1;
      @(posedge clk);
      while (!s_axis_tready) @(posedge clk); // Wait if block is not ready
      s_axis_tvalid = 0;
    end
  endtask

  // 6. Test Stimulus
  initial begin
    // Release reset after 50ns
    #50;
    reset = 0;
    #20;

    // --- TEST 1: Default Gain (1) ---
    $display("--- Test 1: Default Gain (1) ---");
    send_sample(16'd1, 16'd2); //real_val=100, imag_val=200
    #50;

    // --- TEST 2: Set Gain to 2 ---
    $display("--- Test 2: Setting Gain to 2 ---");
    write_reg(8'd128, 32'd2); 
    send_sample(16'd1, 16'd0); //real_val=100, imag_val=200
    #50;

    // --- TEST 3: Set Gain to 3 ---
    $display("--- Test 3: Setting Gain to 3 ---");
    write_reg(8'd128, 32'd5); 
    #20;
    send_sample(16'd0, 16'd1); //real_val=100, imag_val=200
    #50;

    $finish;
  end

endmodule