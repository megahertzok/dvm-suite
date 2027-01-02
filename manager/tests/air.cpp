// SPDX-License-Identifier: GPL-2.0-or-later
// Links against DVMProject's common library, so it carries the same license.
// Builds and reads P25 data packets as they look on the air, for test_hat.py.
//   air connect RID NAC SEQ   prints an APX data registration request, in hex
//   air read HEX              says what a transmitted packet is
//   air hello RID NAC SEQ     prints a rekey request by radio ID
//   air open HEX UKEK [KEY]   reads a key message as an APX would: voice keys must be wrapped with the UKEK
//   air ack RID NAC SEQ KEY KID MSG MN FORKID STATUS   prints the radio's answer, encrypted with KEY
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
#include <arpa/inet.h>
#include "common/p25/kmm/KMMRegistrationCommand.h"
#include "common/p25/kmm/KMMHello.h"
#include "common/p25/kmm/KMMFactory.h"
#include "common/p25/kmm/KMMRekeyAck.h"
#include "common/p25/kmm/KMMRekeyCommand.h"
#include "common/p25/kmm/KMMWarmStartCommand.h"
#include "common/p25/Crypto.h"
using namespace p25; using namespace p25::defines; using namespace p25::data;
static void unhex(const char* s, uint8_t* o, uint32_t n) { for (uint32_t i = 0; i < n; i++) { unsigned b = 0; sscanf(s + 2 * i, "%2x", &b); o[i] = b; } }
static void print(DataHeader& h, bool es, const uint8_t* u, uint32_t nac) {
  Assembler a; uint32_t bits = 0; UInt8Array p = a.assemble(h, false, es, u, &bits);
  uint8_t out[1200] = {0}; uint32_t n = P25Utils::encodeByLength(p.get(), out, bits);
  Sync::addP25Sync(out); NID nid(nac); nid.encode(out, DUID::PDU); P25Utils::addStatusBits(out, n, true, false);
  for (uint32_t i = 0; i < (n + 7) / 8; i++) printf("%02x", out[i]);
  printf("\n");
}
static void crypt(const uint8_t* key, uint8_t* mi, uint8_t* d, uint32_t n, bool make) {
  p25::crypto::P25Crypto x; if (make) { x.generateMI(); x.getMI(mi); } else x.setMI(mi);
  x.setTEKAlgoId(ALGO_AES_256); x.setKey(key, 32); x.generateKeystream(); x.cryptAES_PDU(d, n);
}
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
  if (c == 7 && !strcmp(v[1], "kmm")) {   // kmm RID NAC SEQ RADIOIP register|rekey: KMM in IP/UDP to 10.25.25.1, as an APX sends it
    uint32_t rid = atoi(v[2]), src = ntohl(inet_addr(v[5])), dst = 0x0A191901; uint8_t k[64] = {0}; uint32_t kl;
    if (!strcmp(v[6], "register")) { kmm::KMMRegistrationCommand r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setResponseKind(KMM_ResponseKind::IMMEDIATE); r.encode(k); kl = r.fullLength(); }
    else { kmm::KMMHello r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setFlag(KMM_HelloFlag::REKEY_REQUEST_UKEK); r.setResponseKind(KMM_ResponseKind::IMMEDIATE); r.encode(k); kl = r.fullLength(); }
    uint32_t ul = 22 + kl, tot = 20 + ul; uint8_t p[256] = {0};
    p[0] = 0x45; p[3] = tot; p[8] = 64; p[9] = 17; for (int i = 0; i < 4; i++) { p[12 + i] = src >> (24 - 8 * i); p[16 + i] = dst >> (24 - 8 * i); }
    uint32_t cs = 0; for (int i = 0; i < 20; i += 2) cs += p[i] << 8 | p[i + 1]; while (cs >> 16) cs = (cs & 0xffff) + (cs >> 16); p[10] = ~cs >> 8; p[11] = ~cs;
    p[20] = 64414 >> 8; p[21] = 64414 & 255; p[22] = p[20]; p[23] = p[21]; p[25] = ul; p[30] = 0x80; memcpy(p + 42, k, kl);
    DataHeader h; h.setFormat(PDUFormatType::CONFIRMED); h.setMFId(MFG_STANDARD); h.setAckNeeded(true); h.setOutbound(false); h.setSAP(PDUSAP::PACKET_DATA);
    h.setLLId(rid); h.setFullMessage(true); h.setNs(atoi(v[4]) % 8); h.setSynchronize(atoi(v[4]) == 0); h.setBlocksToFollow(1); h.calculateLength(tot);
    Assembler a; uint32_t bits = 0; UInt8Array q = a.assemble(h, false, false, p, &bits);
    uint8_t out[600] = {0}; uint32_t n = P25Utils::encodeByLength(q.get(), out, bits);
    Sync::addP25Sync(out); NID nid(atoi(v[3])); nid.encode(out, DUID::PDU); P25Utils::addStatusBits(out, n, true, false);
    for (uint32_t i = 0; i < (n + 7) / 8; i++) printf("%02x", out[i]);
    printf("\n"); return 0;
  }
  if (c == 5 && !strcmp(v[1], "hello")) {
    uint32_t rid = atoi(v[2]); uint8_t k[64] = {0}; kmm::KMMHello r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setFlag(KMM_HelloFlag::REKEY_REQUEST_UKEK); r.setResponseKind(KMM_ResponseKind::IMMEDIATE); r.encode(k);
    DataHeader h; h.setFormat(PDUFormatType::CONFIRMED); h.setMFId(MFG_STANDARD); h.setAckNeeded(true); h.setOutbound(false); h.setSAP(PDUSAP::UNENC_KMM); h.setLLId(rid); h.setFullMessage(true);
    h.setNs(atoi(v[4]) % 8); h.setSynchronize(false); h.setBlocksToFollow(1); h.calculateLength(r.fullLength()); print(h, false, k, atoi(v[3])); return 0;
  }
  if (c == 11 && !strcmp(v[1], "ack")) {
    uint32_t rid = atoi(v[2]); uint8_t key[32], mi[9] = {0}, k[128] = {0}; unhex(v[5], key, 32);
    kmm::KeyStatus st; st.algId(ALGO_AES_256); st.kId(atoi(v[9])); st.status(atoi(v[10]));
    kmm::KMMRekeyAck r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setHasMessageNumber(true); r.setMessageNumber(atoi(v[8])); r.setMACType(KMM_MAC::ENH_MAC); r.setMACAlgId(ALGO_AES_256);
    r.setMACKId(atoi(v[6])); r.setMACFormat(KMM_MAC_FORMAT_CBC); r.setAckMessageId(atoi(v[7])); r.setNumberOfKeyStatus(1); r.setKeyStatus({st}); r.encode(k); r.generateMAC(key, k);
    uint32_t n = r.fullLength(); crypt(key, mi, k, n, true);
    DataHeader h; h.setFormat(PDUFormatType::CONFIRMED); h.setMFId(MFG_STANDARD); h.setAckNeeded(true); h.setOutbound(false); h.setSAP(PDUSAP::ENC_USER_DATA); h.setLLId(rid); h.setFullMessage(true);
    h.setNs(atoi(v[4]) % 8); h.setSynchronize(false); h.setBlocksToFollow(1); h.setEXSAP(PDUSAP::UNENC_KMM); h.setAlgId(ALGO_AES_256); h.setKId(atoi(v[6])); h.setMI(mi); h.calculateLength(n); print(h, true, k, atoi(v[3])); return 0;
  }
  if (c >= 4 && !strcmp(v[1], "open")) {
    uint8_t in[1200] = {0}, raw[1200] = {0}, ukek[32], key[32] = {0}; uint32_t len = strlen(v[2]) / 2; if (len > 1190) return 2;
    unhex(v[2], in, len); unhex(v[3], ukek, 32); if (c > 4) unhex(v[4], key, 32);
    uint32_t bits = P25Utils::decode(in, raw, 0, len * 8); Assembler a; uint8_t b[P25_PDU_FEC_LENGTH_BYTES]; bool first = true;
    for (uint32_t o = P25_PREAMBLE_LENGTH_BITS; o + P25_PDU_FEC_LENGTH_BITS <= bits; o += P25_PDU_FEC_LENGTH_BITS) {
      memset(b, 0, sizeof b); Utils::getBitRange(raw, b, o, P25_PDU_FEC_LENGTH_BITS); if (!a.disassemble(b, P25_PDU_FEC_LENGTH_BYTES, first)) break;
      first = false; if (a.dataHeader.getFormat() == PDUFormatType::RSP || a.getComplete()) break;
    }
    if (!a.getComplete() || a.dataHeader.getFormat() == PDUFormatType::RSP) return 0;
    uint8_t u[2048] = {0}; a.getUserData(u); uint8_t* k = u; uint8_t sap = a.dataHeader.getSAP();
    if (sap == PDUSAP::ENC_USER_DATA) { uint8_t mi[9]; a.dataHeader.getMI(mi); crypt(key, mi, k, a.dataHeader.getPacketLength() - 13, false); }
    else if (sap != PDUSAP::UNENC_KMM) return 0;
    std::unique_ptr<kmm::KMMFrame> f = kmm::KMMFactory::create(k); if (!f) { printf("unreadable key message\n"); return 1; }
    uint8_t w[64]; p25::crypto::P25Crypto x; const char* out = sap == PDUSAP::ENC_USER_DATA ? "encrypted" : "clear";
    auto show = [&](UInt8Array p) { if (!p) { printf("-"); return; } for (int i = 0; i < 32; i++) printf("%02X", p[i]); };
    if (f->getMessageId() == KMM_MessageType::WARM_START_CMD) { auto* m = (kmm::KMMWarmStartCommand*)f.get(); kmm::KeyItem i = m->getKey(); i.getKey(w); printf("warm %s mn=%u kek=%u kid=%u key=", out, m->getMessageNumber(), m->getKEKKId(), i.kId()); show(x.decryptAES_TEK(ukek, w, 40)); printf("\n"); }
    else if (f->getMessageId() == KMM_MessageType::REKEY_CMD) { auto* m = (kmm::KMMRekeyCommand*)f.get(); for (auto& ks : m->getKeysets()) for (auto& i : ks.keys()) { kmm::KeyItem j = i; j.getKey(w); printf("rekey %s mn=%u kek=%u kid=%u key=", out, m->getMessageNumber(), m->getKId(), j.kId()); show(x.decryptAES_TEK(ukek, w, 40)); printf("\n"); } }
    else printf("message %u %s\n", f->getMessageId(), out);
    return 0;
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
    if (a.getComplete() && a.dataHeader.getSAP() == PDUSAP::PACKET_DATA) { uint32_t o = (u[0] >> 4) == 4 ? 0 : 2; printf("fmt=16 sap=04 llid=%u kmm=%02x to=%u.%u.%u.%u\n", a.dataHeader.getLLId(), u[o + 42], u[o + 16], u[o + 17], u[o + 18], u[o + 19]); return 0; }
    printf("fmt=%02x sap=%02x llid=%u out=%d type=%d ip=%u.%u.%u.%u\n", a.dataHeader.getFormat(), a.dataHeader.getSAP(), a.dataHeader.getLLId(), a.dataHeader.getOutbound(), u[0] >> 4, u[8], u[9], u[10], u[11]);
    return 0;
  }
  return 2;
}
