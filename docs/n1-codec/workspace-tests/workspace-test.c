// SPDX-License-Identifier: GPL-2.0-only
/* Offline test. The Python runner inserts the specified driver fragments.
 * No devices, kernel headers, DMA or firmware are used. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
typedef uint32_t u32;
typedef int32_t s32;
typedef uint8_t u8;
typedef unsigned long dma_addr_t;
#define CONFIG_CMA 1
#define PAGE_SHIFT 12
#define PAGE_SIZE (1u << PAGE_SHIFT)
#define ALIGN(n,a) (((n)+(a)-1)&~((a)-1))
#define MIB (1u << 20)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof(*(a)))
#define ERR_PTR(n) ((struct encode_wq_s *)(intptr_t)(n))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define ENCODE_NAME "test"
#define CODEC_MM_FLAGS_CPU 0
#define UCODE_MODE_FULL 0
#define enc_pr(...) ((void)0)
#define enc_canvas_offset 0
#define complete(...) ((void)0)
#define IS_ENABLED(k) ge2d
#define wait_event_timeout(...) 1
#define DMA_BIDIRECTIONAL 1
#define GFP_KERNEL 0
#define phys_to_page(addr) (&page)
static bool gxl, ge2d, fail_dma;
static unsigned calls, frees, queued, busy, maps;
static size_t bytes;
static u32 base;
static struct page { int stub; } page;
struct mock_device { int dev; };
static struct { struct mock_device *pdev; } venc_hw;
static struct { bool use_reserve, check_cma; u32 max_instance, cma_pool_size; } encode_manager;
static bool of_machine_is_compatible(const char *name)
{
    assert(strcmp(name,"amlogic,meson-gxl")==0);
    return gxl;
}
static struct page *dma_alloc_pages(void *dev, size_t size, dma_addr_t *dma, int dir, int flags)
{
    assert(!bytes && dir==DMA_BIDIRECTIONAL);
    ++calls;
    if (fail_dma) return NULL;
    bytes=size;
    *dma=base;
    return &page;
}
static void dma_free_pages(void *dev, size_t size, struct page *p, dma_addr_t dma, int dir)
{
    assert(!maps && p==&page && bytes && size==bytes && dma==base && dir==DMA_BIDIRECTIONAL);
    ++frees;
    bytes=0;
}
static u8 cbr[8192];
static u8 *codec_mm_vmap(u32 addr, u32 length)
{
    assert(addr>=base && (uint64_t)addr+length<=(uint64_t)base+bytes);
    assert(length==sizeof(cbr) && !maps);
    ++maps;
    return cbr;
}
static void codec_mm_unmap_phyaddr(void *p)
{
    assert(p==cbr && maps==1);
    --maps;
}
// @types
struct encode_wq_s {
    struct encode_meminfo_s mem;
    struct encode_picinfo_s pic;
    u32 ucode_index;
    struct { u32 scale_enable, plane_num; struct { void *paddr; int fd; } dma_cfg[3]; } request;
};
static struct encode_wq_s instance;
static struct encode_wq_s *create_encode_work_queue(void)
{
    if (busy) return NULL;
    ++busy;
    memset(&instance,0,sizeof(instance));
    if (encode_manager.use_reserve) {
        instance.mem.buf_start=base;
        instance.mem.buf_size=20*MIB;
    }
    return &instance;
}
static void destroy_encode_work_queue(struct encode_wq_s *encode_work_queue)
{
    struct encode_wq_s *wq=encode_work_queue;
    assert(wq==&instance && busy==1 && !encode_manager.use_reserve);
    // @release
    --busy;
}
static int convert_request(struct encode_wq_s *q,u32 *a)
{
    q->request.scale_enable=a[15];
    return 0;
}
static int encode_wq_add_request(struct encode_wq_s *q) { ++queued; return 0; }
// @driver

static void layout(struct encode_wq_s *q, unsigned w, unsigned h, bool small)
{
    struct encode_meminfo_s *m=&q->mem;
    struct BuffInfo_s *s=&m->bufspec;
    unsigned y=ALIGN(w,32)*ALIGN(h,16);
    unsigned dump=ALIGN(((w+15)/16)*((h+15)/16)*80,PAGE_SIZE);
    u32 tail=small ? 16*MIB : 19*MIB;
    assert(m->buf_start==base && m->buf_size==bytes && bytes==(small?17:20)*MIB);
    assert(s->min_buffsize==bytes && s->max_width==1920 && s->max_height==1088);
    assert(m->dct_buff_start_addr==base && m->dct_buff_end_addr==base+8*MIB-1);
    assert(4*y<=s->dct.buf_size);
    assert(s->dec0_y.buf_start==8*MIB && s->dec1_y.buf_start==11*MIB);
    assert(s->dec0_y.buf_size==3*MIB && s->dec1_y.buf_size==3*MIB);
    assert(s->dec0_uv.buf_start==8*MIB+y && s->dec1_uv.buf_start==11*MIB+y);
    assert(s->dec0_uv.buf_size==y/2 && s->dec1_uv.buf_size==y/2 && y+y/2<=3*MIB);
    assert(m->assit_buffer_offset==base+0xe10000 && s->assit.buf_size==0xc0000);
    assert(m->BitstreamStart==base+15*MIB && m->BitstreamEnd==base+16*MIB-1);
    assert(m->scaler_buff_start_addr==(small?0:base+16*MIB));
    assert(s->scale_buff.buf_size==(small?0:3*MIB));
    assert(m->dump_info_ddr_start_addr==base+tail && m->dump_info_ddr_size==dump);
    assert(s->dump_info.buf_size==0xa0000 && dump<=s->dump_info.buf_size);
    assert(m->cbr_info_ddr_start_addr==base+tail+0xb0000);
    assert(m->cbr_info_ddr_size==8192 && CBR_TABLE_SIZE*2<=m->cbr_info_ddr_size);
    assert(tail+0xb0000+8192<=bytes);
}
int main(void)
{
    static struct mock_device device;
    venc_hw.pdev=&device;
    encode_manager.cma_pool_size=60*MIB;
    assert(!compact_v4l2_cma);
    struct BuffInfo_s legacy=amvenc_buffspec[0];
    base=0x10000000;
    for (unsigned k=0;k<32;k++) {
        compact_v4l2_cma=k&1;
        gxl=k&2;
        ge2d=k&4;
        bool direct=k&8;
        encode_manager.use_reserve=k&16;
        bool small=k==11;
        unsigned before=calls;
        struct encode_wq_s *q=avc_instance_open(direct);
        assert(!IS_ERR(q) && q->mem.buf_size==(small?17:20)*MIB);
        assert(IS_ERR(avc_instance_open(direct)));
        assert(calls-before==!encode_manager.use_reserve);
        if (encode_manager.use_reserve) {
            assert(!bytes && !memcmp(&legacy,&q->mem.bufspec,sizeof(legacy)));
            busy=0; /* reserved-pool teardown is outside this DMA test */
            continue;
        }
        assert(!avc_instance_config(q,0,68,1920,1080,0));
        layout(q,1920,1080,small);
        u32 a[56]={0};
        unsigned n=queued;
        a[15]=1;
        assert(avc_k_run(q,a,1,2,3)==(small?-EINVAL:0));
        assert(queued==n+!small);
        a[15]=0;
        assert(!avc_k_run(q,a,1,2,3) && q->request.plane_num==3);
        avc_k_close(q);
        assert(!busy && !maps && !bytes);
    }
    gxl=compact_v4l2_cma=true;
    ge2d=encode_manager.use_reserve=false;
    fail_dma=true;
    assert(avc_k_open(1920,1080,true)==ERR_PTR(-ENOMEM));
    fail_dma=false;
    assert(avc_k_open(1920,1090,true)==ERR_PTR(-EINVAL));
    assert(!busy && !bytes);
    unsigned configs=0;
    for (unsigned w=MIN_W;w<=MAX_W;w+=2)
        for (unsigned h=MIN_H;h<=MAX_H;h+=2)
            for (unsigned small=0;small<2;small++) {
                compact_v4l2_cma=small;
                base=0x7e000000;
                struct encode_wq_s *q=avc_k_open(w,h,true);
                assert(!IS_ERR(q));
                layout(q,w,h,small);
                avc_k_close(q);
                assert(!maps && !bytes && !busy);
                ++configs;
            }
    assert(!memcmp(&legacy,amvenc_buffspec,sizeof(legacy)));
    assert(calls==frees+1 && configs==2*929*513);
    printf("{\"configurations\":%u,\"gate_cases\":32,\"dma_pairs\":%u,\"failed_allocations\":1}\n",configs,frees);
    return 0;
}
