// Cross-compile only. Verify the broker's aarch64 Linux ioctl layout.
#include <linux/videodev2.h>
#include <stddef.h>
_Static_assert(VIDIOC_G_FMT == 0xc0d05604 && offsetof(struct v4l2_format, fmt.pix.width) == 8, "format");
_Static_assert(VIDIOC_G_PARM == 0xc0cc5615 && offsetof(struct v4l2_streamparm, parm.capture.timeperframe) == 12, "cadence");
_Static_assert(VIDIOC_REQBUFS == 0xc0145608 && sizeof(struct v4l2_requestbuffers) == 20, "buffers");
_Static_assert(V4L2_BUF_TYPE_VIDEO_CAPTURE == 1 && V4L2_MEMORY_MMAP == 1, "type");
_Static_assert(V4L2_MEMORY_DMABUF == 4 && offsetof(struct v4l2_format, fmt.pix.sizeimage) == 28, "import");
