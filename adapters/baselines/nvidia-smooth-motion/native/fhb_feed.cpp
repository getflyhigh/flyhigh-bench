#include <vulkan/vulkan.h>

#include <dlfcn.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

typedef struct _XDisplay Display;
typedef unsigned long XWindow;
typedef struct {
    VkStructureType sType;
    const void* pNext;
    VkFlags flags;
    Display* dpy;
    XWindow window;
} XlibSurfaceInfo;
typedef VkResult(VKAPI_PTR* PFN_createXlib)(VkInstance, const XlibSurfaceInfo*, const VkAllocationCallbacks*, VkSurfaceKHR*);

static const VkStructureType STYPE_XLIB_SURFACE = (VkStructureType)1000004000;

#define CHECK(x)                                                                    \
    do {                                                                            \
        VkResult r_ = (x);                                                          \
        if (r_ != VK_SUCCESS) {                                                     \
            fprintf(stderr, "%s failed: %d (line %d)\n", #x, (int)r_, __LINE__);    \
            exit(2);                                                                \
        }                                                                           \
    } while (0)

static int64_t now_ns() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void sleep_until(int64_t t) {
    timespec ts{(time_t)(t / 1000000000LL), (long)(t % 1000000000LL)};
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, nullptr) != 0) {
    }
}

struct Args {
    std::string frames, seq, log, wsi = "xlib", mode = "fifo", format = "bgra";
    int w = 1920, h = 1080, images = 3, loops = 1;
    double fps = 60.0, seconds = 0.0;
};

static Args parse(int argc, char** argv) {
    Args a;
    for (int i = 1; i < argc; i++) {
        std::string k = argv[i];
        const char* v = i + 1 < argc ? argv[i + 1] : "";
        if (k == "--frames") a.frames = v, i++;
        else if (k == "--seq") a.seq = v, i++;
        else if (k == "--log") a.log = v, i++;
        else if (k == "--wsi") a.wsi = v, i++;
        else if (k == "--mode") a.mode = v, i++;
        else if (k == "--format") a.format = v, i++;
        else if (k == "--size") sscanf(v, "%dx%d", &a.w, &a.h), i++;
        else if (k == "--images") a.images = atoi(v), i++;
        else if (k == "--loops") a.loops = atoi(v), i++;
        else if (k == "--fps") a.fps = atof(v), i++;
        else if (k == "--seconds") a.seconds = atof(v), i++;
        else {
            fprintf(stderr, "unknown argument %s\n", k.c_str());
            exit(1);
        }
    }
    return a;
}

static uint32_t find_memory(const VkPhysicalDeviceMemoryProperties& mp, uint32_t bits, VkMemoryPropertyFlags want) {
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (mp.memoryTypes[i].propertyFlags & want) == want) return i;
    fprintf(stderr, "no memory type for flags %x\n", want);
    exit(2);
}

int main(int argc, char** argv) {
    Args a = parse(argc, argv);
    const size_t frame_bytes = (size_t)a.w * a.h * 4;

    int fd = open(a.frames.c_str(), O_RDONLY);
    if (fd < 0) {
        perror(a.frames.c_str());
        return 1;
    }
    struct stat st;
    fstat(fd, &st);
    const uint32_t nframes = (uint32_t)(st.st_size / frame_bytes);
    const uint8_t* pixels = (const uint8_t*)mmap(nullptr, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);

    std::vector<uint32_t> order;
    if (!a.seq.empty()) {
        FILE* f = fopen(a.seq.c_str(), "r");
        unsigned v;
        while (fscanf(f, "%u", &v) == 1) order.push_back(v);
        fclose(f);
    } else {
        for (uint32_t i = 0; i < nframes; i++) order.push_back(i);
    }
    for (uint32_t v : order)
        if (v >= nframes) {
            fprintf(stderr, "sequence names frame %u of %u\n", v, nframes);
            return 1;
        }

    Display* dpy = nullptr;
    XWindow win = 0;
    void* x11 = nullptr;
    std::vector<const char*> iext = {VK_KHR_SURFACE_EXTENSION_NAME};
    if (a.wsi == "xlib") {
        x11 = dlopen("libX11.so.6", RTLD_NOW | RTLD_GLOBAL);
        auto XOpenDisplay = (Display * (*)(const char*)) dlsym(x11, "XOpenDisplay");
        auto XDefaultRootWindow = (XWindow(*)(Display*))dlsym(x11, "XDefaultRootWindow");
        auto XCreateSimpleWindow = (XWindow(*)(Display*, XWindow, int, int, unsigned, unsigned, unsigned, unsigned long, unsigned long))dlsym(x11, "XCreateSimpleWindow");
        auto XMapRaised = (int (*)(Display*, XWindow))dlsym(x11, "XMapRaised");
        auto XSync = (int (*)(Display*, int))dlsym(x11, "XSync");
        auto XStoreName = (int (*)(Display*, XWindow, const char*))dlsym(x11, "XStoreName");
        dpy = XOpenDisplay(nullptr);
        if (!dpy) {
            fprintf(stderr, "cannot open display\n");
            return 1;
        }
        win = XCreateSimpleWindow(dpy, XDefaultRootWindow(dpy), 0, 0, a.w, a.h, 0, 0, 0);
        XStoreName(dpy, win, "fhb_feed");
        XMapRaised(dpy, win);
        XSync(dpy, 0);
        iext.push_back("VK_KHR_xlib_surface");
    } else {
        iext.push_back(VK_EXT_HEADLESS_SURFACE_EXTENSION_NAME);
    }

    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "fhb_feed";
    app.pEngineName = "fhb_feed";
    app.apiVersion = VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    ici.enabledExtensionCount = (uint32_t)iext.size();
    ici.ppEnabledExtensionNames = iext.data();
    VkInstance inst;
    CHECK(vkCreateInstance(&ici, nullptr, &inst));

    uint32_t npd = 0;
    vkEnumeratePhysicalDevices(inst, &npd, nullptr);
    std::vector<VkPhysicalDevice> pds(npd);
    vkEnumeratePhysicalDevices(inst, &npd, pds.data());
    VkPhysicalDevice pd = VK_NULL_HANDLE;
    VkPhysicalDeviceProperties props;
    for (auto p : pds) {
        vkGetPhysicalDeviceProperties(p, &props);
        if (props.vendorID == 0x10de) {
            pd = p;
            break;
        }
    }
    if (!pd) {
        fprintf(stderr, "no NVIDIA device\n");
        return 1;
    }
    fprintf(stderr, "device %s driver %u.%u\n", props.deviceName, props.driverVersion >> 22, (props.driverVersion >> 14) & 0xff);

    VkSurfaceKHR surf;
    if (a.wsi == "xlib") {
        auto create = (PFN_createXlib)vkGetInstanceProcAddr(inst, "vkCreateXlibSurfaceKHR");
        XlibSurfaceInfo si{STYPE_XLIB_SURFACE, nullptr, 0, dpy, win};
        CHECK(create(inst, &si, nullptr, &surf));
    } else {
        auto create = (PFN_vkCreateHeadlessSurfaceEXT)vkGetInstanceProcAddr(inst, "vkCreateHeadlessSurfaceEXT");
        VkHeadlessSurfaceCreateInfoEXT si{VK_STRUCTURE_TYPE_HEADLESS_SURFACE_CREATE_INFO_EXT};
        CHECK(create(inst, &si, nullptr, &surf));
    }

    uint32_t nq = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, nullptr);
    std::vector<VkQueueFamilyProperties> qf(nq);
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &nq, qf.data());
    uint32_t family = UINT32_MAX;
    for (uint32_t i = 0; i < nq; i++) {
        VkBool32 ok = VK_FALSE;
        vkGetPhysicalDeviceSurfaceSupportKHR(pd, i, surf, &ok);
        if (ok && (qf[i].queueFlags & VK_QUEUE_GRAPHICS_BIT)) {
            family = i;
            break;
        }
    }
    if (family == UINT32_MAX) {
        fprintf(stderr, "no graphics queue can present to this surface\n");
        return 1;
    }

    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = family;
    qci.queueCount = 1;
    qci.pQueuePriorities = &prio;
    const char* dext[] = {VK_KHR_SWAPCHAIN_EXTENSION_NAME};
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1;
    dci.pQueueCreateInfos = &qci;
    dci.enabledExtensionCount = 1;
    dci.ppEnabledExtensionNames = dext;
    VkDevice dev;
    CHECK(vkCreateDevice(pd, &dci, nullptr, &dev));
    VkQueue queue;
    vkGetDeviceQueue(dev, family, 0, &queue);

    VkSurfaceCapabilitiesKHR caps;
    CHECK(vkGetPhysicalDeviceSurfaceCapabilitiesKHR(pd, surf, &caps));
    uint32_t nfmt = 0;
    vkGetPhysicalDeviceSurfaceFormatsKHR(pd, surf, &nfmt, nullptr);
    std::vector<VkSurfaceFormatKHR> fmts(nfmt);
    vkGetPhysicalDeviceSurfaceFormatsKHR(pd, surf, &nfmt, fmts.data());
    uint32_t npm = 0;
    VkResult pmr = vkGetPhysicalDeviceSurfacePresentModesKHR(pd, surf, &npm, nullptr);
    std::vector<VkPresentModeKHR> pms(npm);
    if (pmr == VK_SUCCESS) pmr = vkGetPhysicalDeviceSurfacePresentModesKHR(pd, surf, &npm, pms.data());
    if (pmr != VK_SUCCESS) fprintf(stderr, "present mode query failed: %d\n", pmr);
    fprintf(stderr, "surface: images %u-%u, extent %ux%u, usage %x, formats", caps.minImageCount, caps.maxImageCount,
            caps.currentExtent.width, caps.currentExtent.height, caps.supportedUsageFlags);
    for (auto& f : fmts) fprintf(stderr, " %d/%d", f.format, f.colorSpace);
    fprintf(stderr, ", present modes");
    for (auto m : pms) fprintf(stderr, " %d", m);
    fprintf(stderr, "\n");

    VkFormat want = a.format == "rgba" ? VK_FORMAT_R8G8B8A8_UNORM : VK_FORMAT_B8G8R8A8_UNORM;
    VkColorSpaceKHR cs = VK_COLOR_SPACE_MAX_ENUM_KHR;
    for (auto& f : fmts)
        if (f.format == want) cs = f.colorSpace;
    if (cs == VK_COLOR_SPACE_MAX_ENUM_KHR) {
        fprintf(stderr, "format %d not offered\n", want);
        return 1;
    }
    VkPresentModeKHR pm = a.mode == "mailbox" ? VK_PRESENT_MODE_MAILBOX_KHR
                          : a.mode == "immediate" ? VK_PRESENT_MODE_IMMEDIATE_KHR
                          : a.mode == "relaxed" ? VK_PRESENT_MODE_FIFO_RELAXED_KHR
                                                : VK_PRESENT_MODE_FIFO_KHR;
    bool have_pm = false;
    for (auto m : pms) have_pm |= m == pm;
    if (!have_pm) fprintf(stderr, "present mode %s not offered, trying it anyway\n", a.mode.c_str());

    VkSwapchainCreateInfoKHR sci{VK_STRUCTURE_TYPE_SWAPCHAIN_CREATE_INFO_KHR};
    sci.surface = surf;
    sci.minImageCount = (uint32_t)a.images;
    if (sci.minImageCount < caps.minImageCount) sci.minImageCount = caps.minImageCount;
    if (caps.maxImageCount && sci.minImageCount > caps.maxImageCount) sci.minImageCount = caps.maxImageCount;
    sci.imageFormat = want;
    sci.imageColorSpace = cs;
    sci.imageExtent = {(uint32_t)a.w, (uint32_t)a.h};
    sci.imageArrayLayers = 1;
    sci.imageUsage = VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
    sci.imageSharingMode = VK_SHARING_MODE_EXCLUSIVE;
    sci.preTransform = VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR;
    sci.compositeAlpha = (caps.supportedCompositeAlpha & VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR) ? VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR
                                                                                           : (VkCompositeAlphaFlagBitsKHR)caps.supportedCompositeAlpha;
    sci.presentMode = pm;
    sci.clipped = VK_FALSE;
    VkSwapchainKHR sc;
    CHECK(vkCreateSwapchainKHR(dev, &sci, nullptr, &sc));
    uint32_t nimg = 0;
    vkGetSwapchainImagesKHR(dev, sc, &nimg, nullptr);
    std::vector<VkImage> imgs(nimg);
    vkGetSwapchainImagesKHR(dev, sc, &nimg, imgs.data());
    fprintf(stderr, "swapchain %dx%d format %d mode %d images %u, %u source frames, %zu presents per loop\n", a.w, a.h, want, pm, nimg,
            nframes, order.size());

    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(pd, &mp);
    auto make_buffer = [&](VkDeviceSize size, VkBufferUsageFlags usage, VkMemoryPropertyFlags flags, VkBuffer* b, VkDeviceMemory* m) {
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        bci.size = size;
        bci.usage = usage;
        CHECK(vkCreateBuffer(dev, &bci, nullptr, b));
        VkMemoryRequirements req;
        vkGetBufferMemoryRequirements(dev, *b, &req);
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        mai.allocationSize = req.size;
        mai.memoryTypeIndex = find_memory(mp, req.memoryTypeBits, flags);
        CHECK(vkAllocateMemory(dev, &mai, nullptr, m));
        CHECK(vkBindBufferMemory(dev, *b, *m, 0));
    };

    VkCommandPool pool;
    VkCommandPoolCreateInfo cpci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpci.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    cpci.queueFamilyIndex = family;
    CHECK(vkCreateCommandPool(dev, &cpci, nullptr, &pool));

    VkBuffer frames_buf;
    VkDeviceMemory frames_mem;
    make_buffer((VkDeviceSize)frame_bytes * nframes, VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT,
                VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, &frames_buf, &frames_mem);
    {
        VkBuffer stage;
        VkDeviceMemory stage_mem;
        make_buffer(frame_bytes, VK_BUFFER_USAGE_TRANSFER_SRC_BIT, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT,
                    &stage, &stage_mem);
        void* map;
        CHECK(vkMapMemory(dev, stage_mem, 0, VK_WHOLE_SIZE, 0, &map));
        VkCommandBuffer cb;
        VkCommandBufferAllocateInfo cbai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
        cbai.commandPool = pool;
        cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
        cbai.commandBufferCount = 1;
        CHECK(vkAllocateCommandBuffers(dev, &cbai, &cb));
        for (uint32_t i = 0; i < nframes; i++) {
            memcpy(map, pixels + (size_t)i * frame_bytes, frame_bytes);
            VkCommandBufferBeginInfo bi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
            bi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
            vkBeginCommandBuffer(cb, &bi);
            VkBufferCopy r{0, (VkDeviceSize)i * frame_bytes, frame_bytes};
            vkCmdCopyBuffer(cb, stage, frames_buf, 1, &r);
            vkEndCommandBuffer(cb);
            VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};
            si.commandBufferCount = 1;
            si.pCommandBuffers = &cb;
            CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));
            CHECK(vkQueueWaitIdle(queue));
        }
        vkFreeCommandBuffers(dev, pool, 1, &cb);
        vkDestroyBuffer(dev, stage, nullptr);
        vkFreeMemory(dev, stage_mem, nullptr);
    }
    munmap((void*)pixels, st.st_size);
    close(fd);

    const int inflight = 3;
    std::vector<VkCommandBuffer> cbs(inflight);
    VkCommandBufferAllocateInfo cbai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = pool;
    cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cbai.commandBufferCount = inflight;
    CHECK(vkAllocateCommandBuffers(dev, &cbai, cbs.data()));
    std::vector<VkFence> fences(inflight);
    std::vector<VkSemaphore> acquired(inflight), done(nimg);
    VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    fci.flags = VK_FENCE_CREATE_SIGNALED_BIT;
    VkSemaphoreCreateInfo semci{VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO};
    for (int i = 0; i < inflight; i++) {
        CHECK(vkCreateFence(dev, &fci, nullptr, &fences[i]));
        CHECK(vkCreateSemaphore(dev, &semci, nullptr, &acquired[i]));
    }
    for (uint32_t i = 0; i < nimg; i++) CHECK(vkCreateSemaphore(dev, &semci, nullptr, &done[i]));

    FILE* log = a.log.empty() ? nullptr : fopen(a.log.c_str(), "w");
    const int64_t period = a.fps > 0 ? (int64_t)(1e9 / a.fps) : 0;
    const int64_t t0 = now_ns() + 20000000LL;
    const int64_t deadline = a.seconds > 0 ? t0 + (int64_t)(a.seconds * 1e9) : INT64_MAX;
    uint64_t k = 0;
    int64_t t_last = t0;
    for (int loop = 0; loop < a.loops || a.seconds > 0; loop++) {
        for (size_t s = 0; s < order.size(); s++, k++) {
            if (period) sleep_until(t0 + (int64_t)k * period);
            int64_t t_start = now_ns();
            if (t_start > deadline) goto finished;
            int f = (int)(k % inflight);
            CHECK(vkWaitForFences(dev, 1, &fences[f], VK_TRUE, UINT64_MAX));
            uint32_t idx;
            VkResult ar = vkAcquireNextImageKHR(dev, sc, UINT64_MAX, acquired[f], VK_NULL_HANDLE, &idx);
            if (ar != VK_SUCCESS && ar != VK_SUBOPTIMAL_KHR) {
                fprintf(stderr, "acquire failed: %d\n", ar);
                return 3;
            }
            CHECK(vkResetFences(dev, 1, &fences[f]));
            VkCommandBuffer cb = cbs[f];
            vkResetCommandBuffer(cb, 0);
            VkCommandBufferBeginInfo bi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
            bi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
            vkBeginCommandBuffer(cb, &bi);
            VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
            b.srcAccessMask = 0;
            b.dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
            b.oldLayout = VK_IMAGE_LAYOUT_UNDEFINED;
            b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
            b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
            b.image = imgs[idx];
            b.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
            vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, nullptr, 0, nullptr, 1, &b);
            VkBufferImageCopy r{};
            r.bufferOffset = (VkDeviceSize)order[s] * frame_bytes;
            r.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
            r.imageExtent = {(uint32_t)a.w, (uint32_t)a.h, 1};
            vkCmdCopyBufferToImage(cb, frames_buf, imgs[idx], VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &r);
            b.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
            b.dstAccessMask = 0;
            b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
            b.newLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
            vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, 0, 0, nullptr, 0, nullptr, 1, &b);
            vkEndCommandBuffer(cb);
            VkPipelineStageFlags ws = VK_PIPELINE_STAGE_TRANSFER_BIT;
            VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};
            si.waitSemaphoreCount = 1;
            si.pWaitSemaphores = &acquired[f];
            si.pWaitDstStageMask = &ws;
            si.commandBufferCount = 1;
            si.pCommandBuffers = &cb;
            si.signalSemaphoreCount = 1;
            si.pSignalSemaphores = &done[idx];
            CHECK(vkQueueSubmit(queue, 1, &si, fences[f]));
            VkPresentInfoKHR pi{VK_STRUCTURE_TYPE_PRESENT_INFO_KHR};
            pi.waitSemaphoreCount = 1;
            pi.pWaitSemaphores = &done[idx];
            pi.swapchainCount = 1;
            pi.pSwapchains = &sc;
            pi.pImageIndices = &idx;
            int64_t t_present = now_ns();
            VkResult pr = vkQueuePresentKHR(queue, &pi);
            int64_t t_back = now_ns();
            if (pr != VK_SUCCESS && pr != VK_SUBOPTIMAL_KHR) {
                fprintf(stderr, "present failed: %d\n", pr);
                return 3;
            }
            if (log) fprintf(log, "%llu %u %lld %lld %lld %u\n", (unsigned long long)k, order[s], (long long)t_start, (long long)t_present, (long long)t_back, idx);
            t_last = t_back;
        }
    }
finished:
    vkDeviceWaitIdle(dev);
    {
        double secs = (t_last - t0) / 1e9;
        printf("presents %llu seconds %.4f rate %.3f\n", (unsigned long long)k, secs, secs > 0 ? k / secs : 0.0);
    }
    if (log) fclose(log);
    vkDestroySwapchainKHR(dev, sc, nullptr);
    vkDestroyDevice(dev, nullptr);
    vkDestroySurfaceKHR(inst, surf, nullptr);
    vkDestroyInstance(inst, nullptr);
    return 0;
}
