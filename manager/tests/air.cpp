// SPDX-License-Identifier: GPL-2.0-or-later
// Links against DVMProject's common library, so it carries the same license.
// Builds and reads P25 data packets as they look on the air, for test_hat.py.
//   air connect RID NAC SEQ   prints an APX data registration request, in hex
//   air read HEX              says what a transmitted packet is
#include "common/Defines.h"
#include "common/Log.h"
#include "common/Utils.h"
#include "common/p25/P25Defines.h"
#include "common/p25/P25Utils.h"
#include "common/p25/NID.h"
#include "common/p25/Sync.h"
#include "common/p25/data/Assembler.h"
#include "common/p25/data/DataHeader.h"
#include <cstdio>
#include <cstring>
#include <cstdlib>
using namespace p25; using namespace p25::defines; using namespace p25::data;
int main(int c, char** v) {
  ::LogInitialise("", "", 0, 0);
  if (c == 5 && !strcmp(v[1], "connect")) {
    uint32_t rid = atoi(v[2]); uint8_t u[64] = {0};
    u[0] = PDURegType::CONNECT << 4; u[1] = rid >> 16; u[2] = rid >> 8; u[3] = rid;
    DataHeader h; h.setFormat(PDUFormatType::CONFIRMED); h.setMFId(0x90); h.setAckNeeded(true); h.setOutbound(false); h.setSAP(PDUSAP::CONV_DATA_REG);
    h.setLLId(rid); h.setFullMessage(true); h.setNs(atoi(v[4]) % 8); h.setSynchronize(true); h.setBlocksToFollow(1); h.calculateLength(12);
    Assembler a; uint32_t bits = 0; UInt8Array p = a.assemble(h, false, false, u, &bits);
    uint8_t out[600] = {0}; uint32_t n = P25Utils::encodeByLength(p.get(), out, bits);
    Sync::addP25Sync(out); NID nid(atoi(v[3])); nid.encode(out, DUID::PDU); P25Utils::addStatusBits(out, n, true, false);
    for (uint32_t i = 0; i < (n + 7) / 8; i++) printf("%02x", out[i]);
    printf("\n"); return 0;
  }
  if (c == 3 && !strcmp(v[1], "read")) {
    uint8_t in[600] = {0}, raw[600] = {0}; uint32_t len = strlen(v[2]) / 2; if (len > 590) return 2;
    for (uint32_t i = 0; i < len; i++) { unsigned b; sscanf(v[2] + 2 * i, "%2x", &b); in[i] = b; }
    uint32_t bits = P25Utils::decode(in, raw, 0, len * 8);
    Assembler a; uint8_t b[P25_PDU_FEC_LENGTH_BYTES]; uint32_t o = P25_PREAMBLE_LENGTH_BITS; bool first = true;
    for (; o + P25_PDU_FEC_LENGTH_BITS <= bits; o += P25_PDU_FEC_LENGTH_BITS) {
      memset(b, 0, sizeof b); Utils::getBitRange(raw, b, o, P25_PDU_FEC_LENGTH_BITS);
      if (!a.disassemble(b, P25_PDU_FEC_LENGTH_BYTES, first)) { printf("unreadable\n"); return 1; }
      first = false; if (a.dataHeader.getFormat() == PDUFormatType::RSP || a.getComplete()) break;
    }
    uint8_t u[2048] = {0}; if (a.getComplete()) a.getUserData(u);
    printf("fmt=%02x sap=%02x llid=%u out=%d type=%d ip=%u.%u.%u.%u\n", a.dataHeader.getFormat(), a.dataHeader.getSAP(), a.dataHeader.getLLId(), a.dataHeader.getOutbound(), u[0] >> 4, u[8], u[9], u[10], u[11]);
    return 0;
  }
  return 2;
}
