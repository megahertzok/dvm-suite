// SPDX-License-Identifier: GPL-2.0-or-later
// Links against DVMProject's common library, so it carries the same license.
// Build it from a DVM build folder:
//   g++ -O1 -std=c++14 -w -DASIO_STANDALONE -DDVMCOMMON_STATIC -DENABLE_SSL -I../src -I_deps/asio-src/asio/include radio.cpp -o radio libdvmcommon.a -lssl -lcrypto -lutil -lpthread
// A pretend site with one pretend radio on it. Logs in to the real dvmfne and sends P25 data
// carrying IP/UDP/KMM, the way an APX rekeying over IP would.
#include "common/Defines.h"
#include "common/Log.h"
#include "common/Utils.h"
#include "common/Thread.h"
#include "common/edac/CRC.h"
#include "common/p25/P25Defines.h"
#include "common/p25/data/Assembler.h"
#include "common/p25/data/DataHeader.h"
#include "common/p25/kmm/KMMRegistrationCommand.h"
#include "common/p25/kmm/KMMHello.h"
#include "common/network/Network.h"
#include <cstdio>
#include <cstring>
#include <vector>
#include <arpa/inet.h>
using namespace p25; using namespace p25::defines; using namespace p25::data;
static uint16_t sum(const uint8_t* d, int n){ uint32_t s=0; for(int i=0;i<n;i+=2) s+=(d[i]<<8)|(i+1<n?d[i+1]:0); while(s>>16) s=(s&0xffff)+(s>>16); return ~s; }
static uint8_t ns=0;
static void sendIP(network::Network& net, uint32_t rid, uint32_t src, uint32_t dst, const std::vector<uint8_t>& kmm){
  uint32_t ulen=8+14+kmm.size(), tot=20+ulen; std::vector<uint8_t> p(tot,0);
  p[0]=0x45; p[2]=tot>>8; p[3]=tot; p[8]=64; p[9]=17; for(int i=0;i<4;i++){p[12+i]=src>>(24-8*i); p[16+i]=dst>>(24-8*i);}
  uint16_t c=sum(p.data(),20); p[10]=c>>8; p[11]=c;
  p[20]=64414>>8; p[21]=64414&255; p[22]=64414>>8; p[23]=64414&255; p[24]=ulen>>8; p[25]=ulen; p[30]=0x80;
  memcpy(&p[42],kmm.data(),kmm.size());
  DataHeader h; h.setFormat(PDUFormatType::CONFIRMED); h.setMFId(MFG_STANDARD); h.setAckNeeded(true); h.setOutbound(false); h.setSAP(PDUSAP::PACKET_DATA); h.setLLId(rid); h.setNs(ns++%8); h.setSynchronize(ns==1); h.setBlocksToFollow(1); h.calculateLength(tot);
  std::vector<uint8_t> u(h.getPDULength()+64,0); memcpy(u.data(),p.data(),tot);
  Assembler a; struct X{network::Network*n;DataHeader*h;} x{&net,&h};
  a.setBlockWriter([](const void* ctx,const uint8_t cur,const uint8_t* d,uint32_t len,bool last){ auto*x=(X*)ctx; x->n->writeP25PDU(*x->h,cur,d,len,last); Thread::sleep(20);});
  uint32_t bl=0; a.assemble(h,false,false,u.data(),&bl,&x); net.resetP25();
}
int main(int c,char**v){ // port password psk rid radio-ip kmf-ip
  ::LogInitialise("","",1,1); uint32_t rid=atoi(v[4]), src=ntohl(inet_addr(v[5])), dst=ntohl(inet_addr(v[6]));
  network::Network net("127.0.0.1",atoi(v[1]),0,100777,v[2],false,false,true,true,false,false,true,true,true,true,false,false);
  uint8_t key[32]; for(int i=0;i<32;i++){unsigned b; sscanf(v[3]+2*i,"%2x",&b); key[i]=b;} net.setPresharedKey(key);
  net.setMetadata("RADIO",441000000,441000000,5,12.5,2,1,1,0,0,0,"x"); net.enable(true); net.open();
  Assembler rx; int step=0, ms=0, got=0; 
  for(;ms<14000;ms+=5){ net.clock(5); Thread::sleep(5);
    if(net.getStatus()==network::NET_STAT_RUNNING){ 
      if(step==0&&ms>1500){ step=1; printf("site logged in\n");
        uint8_t b[64]; memset(b,0,64); kmm::KMMRegistrationCommand r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setResponseKind(KMM_ResponseKind::IMMEDIATE); r.encode(b); sendIP(net,rid,src,dst,std::vector<uint8_t>(b,b+r.fullLength())); printf("sent registration\n"); }
      if(step==2){ step=3; uint8_t b[64]; memset(b,0,64); kmm::KMMHello r; r.setSrcLLId(rid); r.setDstLLId(9999999); r.setFlag(KMM_HelloFlag::REKEY_REQUEST_UKEK); r.setResponseKind(KMM_ResponseKind::IMMEDIATE); r.encode(b); Thread::sleep(300); sendIP(net,rid,src,dst,std::vector<uint8_t>(b,b+r.fullLength())); printf("asked for a rekey\n"); } }
    bool ret=false; uint32_t len=0; UInt8Array d=net.readP25(ret,len);
    if(ret&&d) printf("rx duid %02X block %u/%u len %u\n",d[22],d[21],d[20],len); if(ret&&d&&len>=49&&d[22]==DUID::PDU){ bool first=d[21]==0; bool ok=rx.disassemble(d.get()+24,25,first); if(first) printf("  hdr ok=%d fmt %02X sap %02X btf %u\n",ok,rx.dataHeader.getFormat(),rx.dataHeader.getSAP(),rx.dataHeader.getBlocksToFollow());
      if(ok&&rx.getComplete()&&rx.dataHeader.getFormat()!=PDUFormatType::RSP){ uint8_t u[1024]; memset(u,0,1024); rx.getUserData(u);
        uint32_t o=0; if((u[0]>>4)!=4) o=2; if(u[o+9]==17){ uint32_t ihl=(u[o]&15)*4; uint8_t* k=u+o+ihl+8+14; got++; printf("KMF answered over IP: port %u, message 0x%02X, enc alg 0x%02X\n",(u[o+ihl]<<8)|u[o+ihl+1],k[0],k[-12]); if(step==1) step=2; } } }
    fflush(stdout); }
  net.close(); _exit(got>=2?0:1); }
