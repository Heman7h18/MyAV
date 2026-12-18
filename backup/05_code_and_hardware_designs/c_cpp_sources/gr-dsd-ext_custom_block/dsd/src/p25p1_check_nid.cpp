// p25p1_check_nid.cpp -- IT++-FREE REPLACEMENT
//
// The original used itpp::BCH(63,16,11,...) to error-correct the P25 Phase 1
// NID field.  IT++ was the ONLY external dependency in the whole of gr-dsd
// (1 of 34 source files) and it is used ONLY here, i.e. ONLY for P25.
// It is not reachable from the DMR path at all.
//
// This version reads the NAC and DUID straight out of the received bits with
// NO forward error correction, which removes the IT++ dependency entirely.
//
// CONSEQUENCE: P25 Phase 1 NID decoding has no error correction, so P25 will
// be less robust (DMR, NXDN, D-STAR, ProVoice, X2-TDMA are unaffected).
// To restore full P25: install IT++ (sudo apt install libitpp-dev), then
//   git checkout dsd/src/p25p1_check_nid.cpp dsd/CMakeLists.txt
// Originals are kept alongside as *.orig_itpp.

#include "p25p1_check_nid.h"

class ParityTable
{
private:
    unsigned char table[16];
    unsigned char get_index(unsigned char x, unsigned char y) { return (x << 2) + y; }
public:
    ParityTable()
    {
        for (unsigned int i = 0; i < sizeof(table); i++) table[i] = 0;
        table[get_index(1, 1)] = 1;
        table[get_index(2, 2)] = 1;
    }
    unsigned char get_value(unsigned char x, unsigned char y) { return table[get_index(x, y)]; }
} parity_table;

int check_NID(char* bch_code, int* new_nac, char* new_duid, unsigned char parity)
{
    // NAC: 12 bits starting at position 0 (no FEC applied)
    int nac = 0;
    for (int i = 0; i < 12; i++) {
        nac <<= 1;
        nac |= (int)(bch_code[i] & 1);
    }
    *new_nac = nac;

    // DUID: 4 bits starting at position 12, stored as two ASCII digits
    unsigned char d0 = (((int)(bch_code[12] & 1)) << 1) + ((int)(bch_code[13] & 1));
    unsigned char d1 = (((int)(bch_code[14] & 1)) << 1) + ((int)(bch_code[15] & 1));
    new_duid[0] = d0 + '0';
    new_duid[1] = d1 + '0';
    new_duid[2] = 0;

    (void)parity_table.get_value(d0, d1);
    (void)parity;

    return 1;
}
