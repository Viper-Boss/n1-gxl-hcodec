/* Linux arm64 UVC MJPEG -> n1-codec-engine stdin. Never set the camera format.
 * Only writes to a pipe. No raw frame files and no network sockets. */
#include <errno.h>
#include <signal.h>
static volatile sig_atomic_t finish;
static void stop_capture(int sig) { (void)sig; finish=1; }
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static void check(int ok, const char *stage) {
    if (!ok) {
        fprintf(stderr, "UVC failed at %s\n", stage);
        exit(1); /* closing the fd releases V4L2 buffers and stops capture */
    }
}

static void send_all(const uint8_t *p, size_t n) {
    while (n) {
        ssize_t done = write(STDOUT_FILENO, p, n);
        if (done < 0 && errno == EINTR) continue;
        check(done > 0, "pipe");
        n -= done;
        p += done;
    }
}

static int64_t now_ns(void) {
    struct timespec t;
    check(!clock_gettime(CLOCK_MONOTONIC, &t), "clock");
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

/* Reject unexpected size, progressive JPEG, and untested chroma layouts. */
static int baseline422(const uint8_t *p, size_t n) {
    if (n < 4 || p[0] != 255 || p[1] != 216) return 0;
    for (size_t i = 2; i + 4 <= n && i < 65536;) {
        if (p[i++] != 255) return 0;
        while (i < n && p[i] == 255) ++i;
        if (i + 3 > n) return 0;
        unsigned marker = p[i++];
        unsigned len = p[i] * 256 + p[i+1];
        if (len < 2 || len > n-i || marker == 0xda) return 0;
        if (marker == 0xc0)
            return len == 17 && p[i+2] == 8 && p[i+3]*256+p[i+4] == 1080 &&
                p[i+5]*256+p[i+6] == 1920 && p[i+7] == 3 &&
                p[i+9] == 0x21 && p[i+12] == 0x11 && p[i+15] == 0x11;
        i += len;
    }
    return 0;
}

int main(int argc, char **argv) {
    struct stat out;
    check(!fstat(STDOUT_FILENO, &out) && S_ISFIFO(out.st_mode), "output type");
    int soak = argc == 3 && !strcmp(argv[2],"--soak");
    const unsigned count = argc == 3 && !strcmp(argv[2],"--quality") ? 6 : 300;
    check((argc == 2 || soak || count == 6) && atoi(argv[1]) > 2, "inherited fd");
    if (soak) signal(SIGUSR1, stop_capture);
    int fd = atoi(argv[1]);
    check(fd >= 0, "open");
    struct v4l2_capability cap = {0};
    check(!ioctl(fd, VIDIOC_QUERYCAP, &cap) && !strcmp((char *)cap.driver,"uvcvideo"), "driver");
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    struct v4l2_format fmt = {.type=type};
    struct v4l2_streamparm param = {.type=type};
    check(!ioctl(fd, VIDIOC_G_FMT, &fmt) && fmt.fmt.pix.width == 1920 &&
          fmt.fmt.pix.height == 1080 && fmt.fmt.pix.pixelformat == V4L2_PIX_FMT_MJPEG, "format");
    check(!ioctl(fd, VIDIOC_G_PARM, &param), "interval");
    struct v4l2_fract iv = param.parm.capture.timeperframe;
    check(iv.numerator && iv.denominator == 60ULL*iv.numerator, "fps");
    struct v4l2_requestbuffers rb = {.count=2,.type=type,.memory=V4L2_MEMORY_MMAP};
    check(!ioctl(fd, VIDIOC_REQBUFS, &rb) && rb.count >= 2 && rb.count <= 4, "buffers");
    uint8_t *buf[4];
    unsigned size[4];
    for (unsigned i=0; i<rb.count; ++i) {
        struct v4l2_buffer b = {.index=i,.type=type,.memory=rb.memory};
        check(!ioctl(fd, VIDIOC_QUERYBUF, &b), "query");
        size[i] = b.length;
        buf[i] = mmap(NULL,b.length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,b.m.offset);
        check(buf[i] != MAP_FAILED && !ioctl(fd,VIDIOC_QBUF,&b), "queue");
    }
    check(!ioctl(fd,VIDIOC_STREAMON,&type), "start");
    unsigned sent=0, invalid=0, missed=0, previous=0;
    int64_t first=0, last=0, gap=0;
    while (!finish && (soak ? (!sent || last-first < 1850LL*1000000000) : sent < count) && invalid < (soak ? 30u : 4u)) {
        struct pollfd wait = {.fd=fd,.events=POLLIN};
        int ret=poll(&wait,1,800);
        if (finish) break;
        check(ret == 1, "timeout");
        struct v4l2_buffer b = {.type=type,.memory=rb.memory};
        check(!ioctl(fd,VIDIOC_DQBUF,&b) && b.index < rb.count, "dequeue");
        int64_t pts = now_ns();
        if (sent && b.sequence > previous+1) missed += b.sequence-previous-1;
        previous=b.sequence;
        if ((b.flags & V4L2_BUF_FLAG_ERROR) || b.bytesused > size[b.index] ||
            b.bytesused > 1048576-1543 || !baseline422(buf[b.index], b.bytesused)) {
            ++invalid;
        } else {
            if (!sent) first=pts;
            if (sent && pts-last > gap) gap=pts-last;
            if (pts <= last) pts=last+1;
            last=pts;
            int64_t pts_ms = pts / 1000000;
            send_all((uint8_t *)&pts_ms,8);
            send_all((uint8_t *)&b.bytesused,4);
            send_all(buf[b.index],b.bytesused);
            ++sent;
        }
        check(!ioctl(fd,VIDIOC_QBUF,&b), "requeue");
    }
    check(!ioctl(fd,VIDIOC_STREAMOFF,&type), "stop");
    close(fd);
    fprintf(stderr,"{\"uvc_frames\":%u,\"invalid\":%u,\"sequence_gaps\":%u,"
            "\"uvc_max_gap_ns\":%lld,\"uvc_span_ns\":%lld}\n",sent,invalid,missed,
            (long long)gap,(long long)(last-first));
    return (soak ? finish && sent>0 : sent == count) ? 0 : 1;
}
