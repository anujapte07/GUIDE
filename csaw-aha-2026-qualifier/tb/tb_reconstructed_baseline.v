`timescale 1ns/1ps
//
// Structural/self-consistency testbench for rtl/reconstructed_baseline.v.
//
// K is still a PLACEHOLDER value at this stage (the real key hasn't been
// recovered yet), so we do NOT expect to see the real documented ciphertext
// (0x9CD84392) here -- that comparison will come later once the real K is
// substituted in. What this testbench validates instead, independent of
// what K actually is:
//   1. The SPI handshake/timing matches the reference MicroPython test
//      script exactly (reset, 32-bit shift-in, START pulse, BUSY behavior
//      over 4 rounds, 32-bit shift-out).
//   2. decrypt(encrypt(x)) == x -- i.e. the two cores are genuinely correct
//      inverses of each other, which is strong evidence the AI implemented
//      the rotate direction / S-box selection / round count as specified
//      (a bug in any of those would very likely break the round-trip too).
//
module tb_reconstructed_baseline;

    reg         SCK = 0;
    reg         RST_N = 1;
    reg         MOSI = 0;
    reg         NORM_CS_N = 1;
    reg         START = 0;
    reg         ENC_DEC = 0;
    wire        MISO;
    wire        BUSY;
    wire        ICE_LED;

    integer     i;
    integer     errors = 0;

    reg [31:0]  result;
    reg [31:0]  roundtrip_result;

    spi_les_top dut (
        .SCK(SCK), .RST_N(RST_N), .MOSI(MOSI), .NORM_CS_N(NORM_CS_N),
        .START(START), .ENC_DEC(ENC_DEC),
        .MISO(MISO), .BUSY(BUSY), .ICE_LED(ICE_LED)
    );

    // One manual SCK pulse (low -> high -> low), mirroring the reference
    // MicroPython script's SCK.value(1); SCK.value(0) bit-bang style.
    task sck_pulse;
        begin
            #10 SCK = 1;
            #10 SCK = 0;
        end
    endtask

    task do_reset;
        begin
            RST_N = 0;
            sck_pulse;
            RST_N = 1;
            sck_pulse;
        end
    endtask

    task spi_write_word;
        input [31:0] data;
        begin
            NORM_CS_N = 0;
            for (i = 31; i >= 0; i = i - 1) begin
                MOSI = data[i];
                sck_pulse;
            end
            NORM_CS_N = 1;
        end
    endtask

    task spi_read_word;
        output [31:0] data;
        begin
            NORM_CS_N = 0;
            for (i = 31; i >= 0; i = i - 1) begin
                data[i] = MISO;
                sck_pulse;
            end
            NORM_CS_N = 1;
        end
    endtask

    task pulse_start;
        begin
            START = 1;
            sck_pulse;
            START = 0;
        end
    endtask

    task run_cycles;
        input integer n;
        begin
            for (i = 0; i < n; i = i + 1)
                sck_pulse;
        end
    endtask

    initial begin
        $dumpfile("tb_reconstructed_baseline.vcd");
        $dumpvars(0, tb_reconstructed_baseline);

        // ---- Encrypt path ----
        do_reset;
        ENC_DEC = 0; // encrypt
        spi_write_word(32'h59C359C3);
        pulse_start;
        if (BUSY !== 1'b1) begin
            $display("FAIL: BUSY did not go high after START");
            errors = errors + 1;
        end
        run_cycles(7); // matches reference script's cycle count exactly
        if (BUSY !== 1'b0) begin
            $display("FAIL: BUSY did not fall after the rounds completed");
            errors = errors + 1;
        end
        spi_read_word(result);
        $display("Encrypt(0x59C359C3) with placeholder K = 0x%08h", result);
        $display("  (NOT expected to equal the real 0x9CD84392 yet -- K is a placeholder)");

        // ---- Decrypt path: round-trip self-consistency check ----
        do_reset;
        ENC_DEC = 1; // decrypt
        spi_write_word(result);
        pulse_start;
        run_cycles(7);
        spi_read_word(roundtrip_result);
        $display("Decrypt(that result) = 0x%08h (expect 0x59c359c3)", roundtrip_result);

        if (roundtrip_result !== 32'h59C359C3) begin
            $display("FAIL: round-trip encrypt->decrypt did not return the original plaintext");
            errors = errors + 1;
        end else begin
            $display("PASS: round-trip encrypt->decrypt is self-consistent");
        end

        if (errors == 0)
            $display("ALL STRUCTURAL CHECKS PASSED (real K still unknown -- next step)");
        else
            $display("%0d CHECK(S) FAILED", errors);

        $finish;
    end

endmodule
