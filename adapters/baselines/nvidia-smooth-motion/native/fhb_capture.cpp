#include <vulkan/vk_layer.h>
#include <vulkan/vulkan.h>

#include <fcntl.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#define EXPORT extern "C" __attribute__((visibility("default")))

static void* key(const void* h) { return *(void**)h; }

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

static long tid() { return syscall(SYS_gettid); }

static std::mutex g_log_lock;
static FILE* g_log = nullptr;
static std::string g_dir;
static double g_virt_hz = 0.0;
static bool g_init = false;

static void init_env() {
    if (g_init) return;
    g_init = true;
    if (const char* p = getenv("FHB_CAP_LOG")) g_log = fopen(p, "w");
    if (const char* p = getenv("FHB_CAP_DIR")) g_dir = p;
    if (const char* p = getenv("FHB_VIRT_HZ")) g_virt_hz = atof(p);
}

static void logf(const char* fmt, ...) {
    if (!g_log) return;
    std::lock_guard<std::mutex> l(g_log_lock);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fflush(g_log);
}

static std::string chain_types(const void* p) {
    std::string s;
    for (auto* b = (const VkBaseInStructure*)p; b; b = b->pNext) s += (s.empty() ? "" : ",") + std::to_string((int)b->sType);
    return s.empty() ? "-" : s;
}

static const void* find_struct(const void* chain, VkStructureType t) {
    for (auto* b = (const VkBaseInStructure*)chain; b; b = b->pNext)
        if (b->sType == t) return b;
    return nullptr;
}

struct InstanceData {
    VkInstance instance;
    PFN_vkGetInstanceProcAddr gipa;
    PFN_vkDestroyInstance DestroyInstance;
    PFN_vkGetPhysicalDeviceMemoryProperties GetPhysicalDeviceMemoryProperties;
    PFN_vkGetPhysicalDeviceSurfacePresentModesKHR GetPhysicalDeviceSurfacePresentModesKHR;
    PFN_vkGetPhysicalDeviceSurfaceCapabilities2KHR GetPhysicalDeviceSurfaceCapabilities2KHR;
};

enum { AVAILABLE, ACQUIRED, QUEUED, ON_SCREEN };

struct Swap {
    uint64_t id;
    bool virt = false;
    VkFormat format;
    VkExtent2D extent;
    VkPresentModeKHR mode;
    std::vector<VkImage> images;
    std::vector<VkDeviceMemory> mems;
    std::vector<int> state;
    std::deque<uint32_t> avail;
    int on_screen = -1;
    uint64_t done_id = 0;
    int64_t last_disp = 0;
    uint64_t displayed = 0;
};

struct Part {
    VkSwapchainKHR sc;
    uint64_t swap_id;
    uint32_t image_index;
    VkDeviceSize offset, bytes;
    uint32_t w, h;
    VkFormat format;
    uint64_t present_id;
};

struct Slot {
    VkBuffer buf = VK_NULL_HANDLE;
    VkDeviceMemory mem = VK_NULL_HANDLE;
    VkDeviceSize size = 0;
    uint8_t* map = nullptr;
    VkFence fence = VK_NULL_HANDLE;
    VkSemaphore sem = VK_NULL_HANDLE;
    std::map<uint32_t, VkCommandBuffer> cb;
    int refs = 0;
};

struct Job {
    int slot;
    uint64_t seq;
    int64_t t;
    uint32_t family;
    std::vector<Part> parts;
};

struct DeviceData {
    VkDevice device;
    InstanceData* inst;
    PFN_vkGetDeviceProcAddr gdpa;
    PFN_vkSetDeviceLoaderData set_loader_data;
    VkPhysicalDeviceMemoryProperties mp;
    bool coherent = true;
    uint32_t mem_type = UINT32_MAX;
    VkQueue own_queue = VK_NULL_HANDLE;
    std::mutex own_queue_lock;
    int64_t epoch = 0;

#define FN(name) PFN_vk##name name = nullptr;
    FN(DestroyDevice) FN(GetDeviceQueue) FN(GetDeviceQueue2) FN(CreateSwapchainKHR) FN(DestroySwapchainKHR)
    FN(GetSwapchainImagesKHR) FN(QueuePresentKHR) FN(QueueSubmit) FN(QueueSubmit2) FN(QueueSubmit2KHR)
    FN(AcquireNextImageKHR) FN(AcquireNextImage2KHR) FN(CreateCommandPool) FN(DestroyCommandPool)
    FN(AllocateCommandBuffers) FN(BeginCommandBuffer) FN(EndCommandBuffer) FN(ResetCommandBuffer)
    FN(CmdPipelineBarrier) FN(CmdCopyImageToBuffer) FN(CreateBuffer) FN(DestroyBuffer) FN(GetBufferMemoryRequirements)
    FN(AllocateMemory) FN(FreeMemory) FN(BindBufferMemory) FN(MapMemory) FN(InvalidateMappedMemoryRanges)
    FN(CreateFence) FN(DestroyFence) FN(WaitForFences) FN(ResetFences) FN(CreateSemaphore) FN(DestroySemaphore)
    FN(DeviceWaitIdle) FN(CreateImage) FN(DestroyImage) FN(GetImageMemoryRequirements) FN(BindImageMemory)
    FN(SignalSemaphore) FN(WaitForPresentKHR) FN(ReleaseSwapchainImagesEXT) FN(SetLatencySleepModeNV)
    FN(LatencySleepNV) FN(SetLatencyMarkerNV) FN(GetLatencyTimingsNV) FN(GetDeviceGroupSurfacePresentModesKHR)
#undef FN

    std::map<VkQueue, uint32_t> family;
    std::map<VkSwapchainKHR, Swap> swaps;
    std::map<uint32_t, VkCommandPool> pools;
    std::vector<Slot> slots;
    int next_slot = 0;
    uint64_t seq = 0, swap_ids = 0, submits = 0;

    std::mutex lock;
    std::condition_variable cv;
    std::deque<Job> jobs, disp_jobs;
    std::thread writer, display;
    bool quit = false;
    FILE* index = nullptr;
};

static std::mutex g_lock;
static std::map<void*, InstanceData*> g_instances;
static std::map<void*, DeviceData*> g_devices;

static InstanceData* inst_of(const void* h) {
    std::lock_guard<std::mutex> l(g_lock);
    auto it = g_instances.find(key(h));
    return it == g_instances.end() ? nullptr : it->second;
}

static DeviceData* dev_of(const void* h) {
    std::lock_guard<std::mutex> l(g_lock);
    auto it = g_devices.find(key(h));
    return it == g_devices.end() ? nullptr : it->second;
}

static Swap* virt_swap(DeviceData* d, VkSwapchainKHR sc) {
    std::lock_guard<std::mutex> l(d->lock);
    auto it = d->swaps.find(sc);
    return it != d->swaps.end() && it->second.virt ? &it->second : nullptr;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_CreateInstance(const VkInstanceCreateInfo* ci, const VkAllocationCallbacks* alloc, VkInstance* out) {
    init_env();
    auto* link = (VkLayerInstanceCreateInfo*)ci->pNext;
    while (link && !(link->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO && link->function == VK_LAYER_LINK_INFO))
        link = (VkLayerInstanceCreateInfo*)link->pNext;
    if (!link) return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr gipa = link->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    link->u.pLayerInfo = link->u.pLayerInfo->pNext;
    auto create = (PFN_vkCreateInstance)gipa(VK_NULL_HANDLE, "vkCreateInstance");
    VkResult r = create(ci, alloc, out);
    if (r != VK_SUCCESS) return r;
    auto* d = new InstanceData();
    d->instance = *out;
    d->gipa = gipa;
    d->DestroyInstance = (PFN_vkDestroyInstance)gipa(*out, "vkDestroyInstance");
    d->GetPhysicalDeviceMemoryProperties = (PFN_vkGetPhysicalDeviceMemoryProperties)gipa(*out, "vkGetPhysicalDeviceMemoryProperties");
    d->GetPhysicalDeviceSurfacePresentModesKHR = (PFN_vkGetPhysicalDeviceSurfacePresentModesKHR)gipa(*out, "vkGetPhysicalDeviceSurfacePresentModesKHR");
    d->GetPhysicalDeviceSurfaceCapabilities2KHR = (PFN_vkGetPhysicalDeviceSurfaceCapabilities2KHR)gipa(*out, "vkGetPhysicalDeviceSurfaceCapabilities2KHR");
    {
        std::lock_guard<std::mutex> l(g_lock);
        g_instances[key(*out)] = d;
    }
    std::string ext;
    for (uint32_t i = 0; i < ci->enabledExtensionCount; i++) ext += std::string(i ? "," : "") + ci->ppEnabledExtensionNames[i];
    logf("instance t=%lld app=%s api=%u ext=%s virt_hz=%.3f capture=%s\n", (long long)now_ns(),
         ci->pApplicationInfo && ci->pApplicationInfo->pApplicationName ? ci->pApplicationInfo->pApplicationName : "-",
         ci->pApplicationInfo ? ci->pApplicationInfo->apiVersion : 0, ext.c_str(), g_virt_hz, g_dir.empty() ? "-" : g_dir.c_str());
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL fhb_DestroyInstance(VkInstance instance, const VkAllocationCallbacks* alloc) {
    InstanceData* d = inst_of(instance);
    {
        std::lock_guard<std::mutex> l(g_lock);
        g_instances.erase(key(instance));
    }
    d->DestroyInstance(instance, alloc);
    delete d;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_GetPhysicalDeviceSurfacePresentModesKHR(VkPhysicalDevice pd, VkSurfaceKHR surface, uint32_t* count, VkPresentModeKHR* modes) {
    InstanceData* id = inst_of(pd);
    if (g_virt_hz <= 0) return id->GetPhysicalDeviceSurfacePresentModesKHR(pd, surface, count, modes);
    static const VkPresentModeKHR all[] = {VK_PRESENT_MODE_FIFO_KHR, VK_PRESENT_MODE_MAILBOX_KHR, VK_PRESENT_MODE_IMMEDIATE_KHR, VK_PRESENT_MODE_FIFO_RELAXED_KHR};
    logf("surface_present_modes tid=%ld query=%d\n", tid(), modes != nullptr);
    if (!modes) {
        *count = 4;
        return VK_SUCCESS;
    }
    uint32_t n = std::min<uint32_t>(*count, 4);
    memcpy(modes, all, n * sizeof(VkPresentModeKHR));
    *count = n;
    return n < 4 ? VK_INCOMPLETE : VK_SUCCESS;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_GetPhysicalDeviceSurfaceCapabilities2KHR(VkPhysicalDevice pd, const VkPhysicalDeviceSurfaceInfo2KHR* info,
                                                                                    VkSurfaceCapabilities2KHR* caps) {
    InstanceData* id = inst_of(pd);
    VkResult r = id->GetPhysicalDeviceSurfaceCapabilities2KHR(pd, info, caps);
    logf("surface_caps2 tid=%ld in=%s out=%s result=%d\n", tid(), chain_types(info->pNext).c_str(), chain_types(caps->pNext).c_str(), (int)r);
    if (r == VK_SUCCESS || g_virt_hz <= 0) return r;
    VkPhysicalDeviceSurfaceInfo2KHR plain_info = *info;
    plain_info.pNext = nullptr;
    VkSurfaceCapabilities2KHR plain_caps{VK_STRUCTURE_TYPE_SURFACE_CAPABILITIES_2_KHR};
    r = id->GetPhysicalDeviceSurfaceCapabilities2KHR(pd, &plain_info, &plain_caps);
    if (r != VK_SUCCESS) return r;
    caps->surfaceCapabilities = plain_caps.surfaceCapabilities;
    auto* pm = (const VkSurfacePresentModeEXT*)find_struct(info->pNext, VK_STRUCTURE_TYPE_SURFACE_PRESENT_MODE_EXT);
    for (auto* b = (VkBaseOutStructure*)caps->pNext; b; b = b->pNext) {
        if (b->sType == VK_STRUCTURE_TYPE_SURFACE_PRESENT_MODE_COMPATIBILITY_EXT) {
            auto* c = (VkSurfacePresentModeCompatibilityEXT*)b;
            if (c->pPresentModes && c->presentModeCount) c->pPresentModes[0] = pm ? pm->presentMode : VK_PRESENT_MODE_FIFO_KHR;
            c->presentModeCount = 1;
        } else if (b->sType == VK_STRUCTURE_TYPE_SURFACE_PRESENT_SCALING_CAPABILITIES_EXT) {
            auto* c = (VkSurfacePresentScalingCapabilitiesEXT*)b;
            c->supportedPresentScaling = 0;
            c->supportedPresentGravityX = 0;
            c->supportedPresentGravityY = 0;
            c->minScaledImageExtent = plain_caps.surfaceCapabilities.minImageExtent;
            c->maxScaledImageExtent = plain_caps.surfaceCapabilities.maxImageExtent;
        } else if (b->sType == VK_STRUCTURE_TYPE_LATENCY_SURFACE_CAPABILITIES_NV) {
            auto* c = (VkLatencySurfaceCapabilitiesNV*)b;
            static const VkPresentModeKHR all[] = {VK_PRESENT_MODE_FIFO_KHR, VK_PRESENT_MODE_MAILBOX_KHR, VK_PRESENT_MODE_IMMEDIATE_KHR};
            if (c->pPresentModes) {
                uint32_t n = std::min<uint32_t>(c->presentModeCount, 3);
                memcpy(c->pPresentModes, all, n * sizeof(VkPresentModeKHR));
                c->presentModeCount = n;
            } else {
                c->presentModeCount = 3;
            }
        } else if (b->sType == VK_STRUCTURE_TYPE_SURFACE_PROTECTED_CAPABILITIES_KHR) {
            ((VkSurfaceProtectedCapabilitiesKHR*)b)->supportsProtected = VK_FALSE;
        }
    }
    logf("surface_caps2 emulated tid=%ld\n", tid());
    return VK_SUCCESS;
}

static void release_slot(DeviceData* d, Slot& s) {
    {
        std::lock_guard<std::mutex> l(d->lock);
        s.refs--;
    }
    d->cv.notify_all();
}

static void writer_main(DeviceData* d) {
    for (;;) {
        Job job;
        {
            std::unique_lock<std::mutex> l(d->lock);
            d->cv.wait(l, [&] { return d->quit || !d->jobs.empty(); });
            if (d->jobs.empty()) return;
            job = d->jobs.front();
            d->jobs.pop_front();
        }
        Slot& s = d->slots[job.slot];
        d->WaitForFences(d->device, 1, &s.fence, VK_TRUE, UINT64_MAX);
        if (!d->coherent) {
            VkMappedMemoryRange r{VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE, nullptr, s.mem, 0, VK_WHOLE_SIZE};
            d->InvalidateMappedMemoryRanges(d->device, 1, &r);
        }
        for (size_t k = 0; k < job.parts.size(); k++) {
            const Part& p = job.parts[k];
            char name[64];
            if (job.parts.size() == 1) snprintf(name, sizeof name, "%06llu.raw", (unsigned long long)job.seq);
            else snprintf(name, sizeof name, "%06llu_%zu.raw", (unsigned long long)job.seq, k);
            std::string path = g_dir + "/" + name;
            int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
            const uint8_t* src = s.map + p.offset;
            VkDeviceSize left = p.bytes;
            while (left > 0) {
                ssize_t n = write(fd, src, left);
                if (n <= 0) break;
                src += n;
                left -= n;
            }
            close(fd);
            fprintf(d->index, "%llu %lld %u %llu %u %u %u %d %s %llu\n", (unsigned long long)job.seq, (long long)job.t, job.family,
                    (unsigned long long)p.swap_id, p.image_index, p.w, p.h, (int)p.format, name, (unsigned long long)p.present_id);
            fflush(d->index);
        }
        release_slot(d, s);
    }
}

static void display_main(DeviceData* d) {
    const int64_t period = (int64_t)(1e9 / g_virt_hz);
    for (;;) {
        Job job;
        {
            std::unique_lock<std::mutex> l(d->lock);
            d->cv.wait(l, [&] { return d->quit || !d->disp_jobs.empty(); });
            if (d->disp_jobs.empty()) return;
            job = d->disp_jobs.front();
            d->disp_jobs.pop_front();
        }
        Slot& s = d->slots[job.slot];
        d->WaitForFences(d->device, 1, &s.fence, VK_TRUE, UINT64_MAX);
        int64_t ready = now_ns();
        for (const Part& p : job.parts) {
            int64_t t;
            {
                std::lock_guard<std::mutex> l(d->lock);
                Swap& sw = d->swaps[p.sc];
                if (sw.mode == VK_PRESENT_MODE_FIFO_KHR || sw.mode == VK_PRESENT_MODE_FIFO_RELAXED_KHR) {
                    t = std::max(ready, sw.last_disp + period);
                    t = d->epoch + (t - d->epoch + period - 1) / period * period;
                } else {
                    t = ready;
                }
            }
            sleep_until(t);
            {
                std::lock_guard<std::mutex> l(d->lock);
                Swap& sw = d->swaps[p.sc];
                if (sw.on_screen >= 0) {
                    sw.state[sw.on_screen] = AVAILABLE;
                    sw.avail.push_back(sw.on_screen);
                }
                sw.on_screen = (int)p.image_index;
                sw.state[p.image_index] = ON_SCREEN;
                sw.last_disp = t;
                sw.done_id = std::max(sw.done_id, p.present_id);
                sw.displayed++;
            }
            logf("display seq=%llu t=%lld ready=%lld sc=%llu img=%u present_id=%llu\n", (unsigned long long)job.seq, (long long)t, (long long)ready,
                 (unsigned long long)p.swap_id, p.image_index, (unsigned long long)p.present_id);
        }
        release_slot(d, s);
    }
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_CreateDevice(VkPhysicalDevice pd, const VkDeviceCreateInfo* ci, const VkAllocationCallbacks* alloc, VkDevice* out) {
    InstanceData* id = inst_of(pd);
    auto* link = (VkLayerDeviceCreateInfo*)ci->pNext;
    while (link && !(link->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO && link->function == VK_LAYER_LINK_INFO))
        link = (VkLayerDeviceCreateInfo*)link->pNext;
    if (!link) return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr gipa = link->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    PFN_vkGetDeviceProcAddr gdpa = link->u.pLayerInfo->pfnNextGetDeviceProcAddr;
    link->u.pLayerInfo = link->u.pLayerInfo->pNext;
    PFN_vkSetDeviceLoaderData sld = nullptr;
    for (auto* c = (VkLayerDeviceCreateInfo*)ci->pNext; c; c = (VkLayerDeviceCreateInfo*)c->pNext)
        if (c->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO && c->function == VK_LOADER_DATA_CALLBACK) sld = c->u.pfnSetDeviceLoaderData;
    auto create = (PFN_vkCreateDevice)gipa(id->instance, "vkCreateDevice");

    VkDeviceCreateInfo c = *ci;
    std::vector<VkDeviceQueueCreateInfo> qcis(ci->pQueueCreateInfos, ci->pQueueCreateInfos + ci->queueCreateInfoCount);
    std::vector<float> prios;
    uint32_t own_index = UINT32_MAX;
    if (g_virt_hz > 0) {
        bool found = false;
        for (auto& q : qcis)
            if (q.queueFamilyIndex == 0 && q.flags == 0) {
                prios.assign(q.pQueuePriorities, q.pQueuePriorities + q.queueCount);
                prios.push_back(1.0f);
                own_index = q.queueCount;
                q.queueCount++;
                q.pQueuePriorities = prios.data();
                found = true;
            }
        if (!found) {
            prios.assign(1, 1.0f);
            VkDeviceQueueCreateInfo q{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
            q.queueFamilyIndex = 0;
            q.queueCount = 1;
            q.pQueuePriorities = prios.data();
            qcis.push_back(q);
            own_index = 0;
        }
        c.queueCreateInfoCount = (uint32_t)qcis.size();
        c.pQueueCreateInfos = qcis.data();
    }
    VkResult r = create(pd, &c, alloc, out);
    if (r != VK_SUCCESS) {
        logf("device creation failed %d\n", (int)r);
        return r;
    }

    auto* d = new DeviceData();
    d->device = *out;
    d->inst = id;
    d->gdpa = gdpa;
    d->set_loader_data = sld;
    d->epoch = now_ns();
    id->GetPhysicalDeviceMemoryProperties(pd, &d->mp);
#define FN(name) d->name = (PFN_vk##name)gdpa(*out, "vk" #name);
    FN(DestroyDevice) FN(GetDeviceQueue) FN(GetDeviceQueue2) FN(CreateSwapchainKHR) FN(DestroySwapchainKHR)
    FN(GetSwapchainImagesKHR) FN(QueuePresentKHR) FN(QueueSubmit) FN(QueueSubmit2) FN(QueueSubmit2KHR)
    FN(AcquireNextImageKHR) FN(AcquireNextImage2KHR) FN(CreateCommandPool) FN(DestroyCommandPool)
    FN(AllocateCommandBuffers) FN(BeginCommandBuffer) FN(EndCommandBuffer) FN(ResetCommandBuffer)
    FN(CmdPipelineBarrier) FN(CmdCopyImageToBuffer) FN(CreateBuffer) FN(DestroyBuffer) FN(GetBufferMemoryRequirements)
    FN(AllocateMemory) FN(FreeMemory) FN(BindBufferMemory) FN(MapMemory) FN(InvalidateMappedMemoryRanges)
    FN(CreateFence) FN(DestroyFence) FN(WaitForFences) FN(ResetFences) FN(CreateSemaphore) FN(DestroySemaphore)
    FN(DeviceWaitIdle) FN(CreateImage) FN(DestroyImage) FN(GetImageMemoryRequirements) FN(BindImageMemory)
    FN(SignalSemaphore) FN(WaitForPresentKHR) FN(ReleaseSwapchainImagesEXT) FN(SetLatencySleepModeNV)
    FN(LatencySleepNV) FN(SetLatencyMarkerNV) FN(GetLatencyTimingsNV) FN(GetDeviceGroupSurfacePresentModesKHR)
#undef FN
    if (!d->SignalSemaphore) d->SignalSemaphore = (PFN_vkSignalSemaphore)gdpa(*out, "vkSignalSemaphoreKHR");
    {
        std::lock_guard<std::mutex> l(g_lock);
        g_devices[key(*out)] = d;
    }

    std::string q;
    for (uint32_t i = 0; i < ci->queueCreateInfoCount; i++)
        q += std::string(i ? "," : "") + std::to_string(ci->pQueueCreateInfos[i].queueFamilyIndex) + "x" + std::to_string(ci->pQueueCreateInfos[i].queueCount);
    std::string ext;
    for (uint32_t i = 0; i < ci->enabledExtensionCount; i++) ext += std::string(i ? "," : "") + ci->ppEnabledExtensionNames[i];
    logf("device t=%lld tid=%ld queues=%s own_queue=0:%d ext=%s pnext=%s\n", (long long)now_ns(), tid(), q.c_str(), (int)own_index,
         ext.empty() ? "-" : ext.c_str(), chain_types(ci->pNext).c_str());

    if (own_index != UINT32_MAX) {
        d->GetDeviceQueue(*out, 0, own_index, &d->own_queue);
        if (sld) sld(*out, d->own_queue);
        else *(void**)d->own_queue = *(void**)*out;
    }
    if (!g_dir.empty() || g_virt_hz > 0) {
        for (uint32_t i = 0; i < d->mp.memoryTypeCount && d->mem_type == UINT32_MAX; i++) {
            auto f = d->mp.memoryTypes[i].propertyFlags;
            if ((f & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT) && (f & VK_MEMORY_PROPERTY_HOST_CACHED_BIT)) {
                d->mem_type = i;
                d->coherent = (f & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT) != 0;
            }
        }
        for (uint32_t i = 0; i < d->mp.memoryTypeCount && d->mem_type == UINT32_MAX; i++) {
            auto f = d->mp.memoryTypes[i].propertyFlags;
            if ((f & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT) && (f & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)) d->mem_type = i;
        }
        int n = getenv("FHB_CAP_SLOTS") ? atoi(getenv("FHB_CAP_SLOTS")) : 12;
        d->slots.resize(n);
        for (auto& s : d->slots) {
            VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
            d->CreateFence(d->device, &fci, nullptr, &s.fence);
            VkSemaphoreCreateInfo sci{VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO};
            d->CreateSemaphore(d->device, &sci, nullptr, &s.sem);
        }
        if (!g_dir.empty()) {
            d->index = fopen((g_dir + "/index.txt").c_str(), "w");
            d->writer = std::thread(writer_main, d);
        }
        if (g_virt_hz > 0) d->display = std::thread(display_main, d);
    }
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL fhb_DestroyDevice(VkDevice device, const VkAllocationCallbacks* alloc) {
    DeviceData* d = dev_of(device);
    {
        std::lock_guard<std::mutex> l(d->lock);
        d->quit = true;
    }
    d->cv.notify_all();
    if (d->writer.joinable()) d->writer.join();
    if (d->display.joinable()) d->display.join();
    d->DeviceWaitIdle(device);
    for (auto& s : d->slots) {
        if (s.buf) d->DestroyBuffer(device, s.buf, nullptr);
        if (s.mem) d->FreeMemory(device, s.mem, nullptr);
        d->DestroyFence(device, s.fence, nullptr);
        d->DestroySemaphore(device, s.sem, nullptr);
    }
    for (auto& p : d->pools) d->DestroyCommandPool(device, p.second, nullptr);
    for (auto& kv : d->swaps)
        if (kv.second.virt) {
            for (auto im : kv.second.images) d->DestroyImage(device, im, nullptr);
            for (auto m : kv.second.mems) d->FreeMemory(device, m, nullptr);
        }
    if (d->index) fclose(d->index);
    logf("device_destroy t=%lld presents=%llu submits=%llu\n", (long long)now_ns(), (unsigned long long)d->seq, (unsigned long long)d->submits);
    {
        std::lock_guard<std::mutex> l(g_lock);
        g_devices.erase(key(device));
    }
    auto destroy = d->DestroyDevice;
    delete d;
    destroy(device, alloc);
}

static VKAPI_ATTR void VKAPI_CALL fhb_GetDeviceQueue(VkDevice device, uint32_t family, uint32_t index, VkQueue* q) {
    DeviceData* d = dev_of(device);
    d->GetDeviceQueue(device, family, index, q);
    std::lock_guard<std::mutex> l(d->lock);
    d->family[*q] = family;
    logf("queue t=%lld tid=%ld family=%u index=%u handle=%p\n", (long long)now_ns(), tid(), family, index, (void*)*q);
}

static VKAPI_ATTR void VKAPI_CALL fhb_GetDeviceQueue2(VkDevice device, const VkDeviceQueueInfo2* info, VkQueue* q) {
    DeviceData* d = dev_of(device);
    d->GetDeviceQueue2(device, info, q);
    std::lock_guard<std::mutex> l(d->lock);
    d->family[*q] = info->queueFamilyIndex;
    logf("queue2 t=%lld tid=%ld family=%u index=%u flags=%x handle=%p\n", (long long)now_ns(), tid(), info->queueFamilyIndex, info->queueIndex, info->flags,
         (void*)*q);
}

static VkResult create_virtual(DeviceData* d, const VkSwapchainCreateInfoKHR* ci, VkSwapchainKHR* out, Swap& sw) {
    uint32_t n = std::max<uint32_t>(ci->minImageCount, 2);
    sw.virt = true;
    for (uint32_t i = 0; i < n; i++) {
        VkImageCreateInfo ic{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        ic.imageType = VK_IMAGE_TYPE_2D;
        ic.format = ci->imageFormat;
        ic.extent = {ci->imageExtent.width, ci->imageExtent.height, 1};
        ic.mipLevels = 1;
        ic.arrayLayers = ci->imageArrayLayers;
        ic.samples = VK_SAMPLE_COUNT_1_BIT;
        ic.tiling = VK_IMAGE_TILING_OPTIMAL;
        ic.usage = ci->imageUsage | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        ic.sharingMode = ci->imageSharingMode;
        ic.queueFamilyIndexCount = ci->imageSharingMode == VK_SHARING_MODE_CONCURRENT ? ci->queueFamilyIndexCount : 0;
        ic.pQueueFamilyIndices = ci->imageSharingMode == VK_SHARING_MODE_CONCURRENT ? ci->pQueueFamilyIndices : nullptr;
        ic.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        if (ci->flags & VK_SWAPCHAIN_CREATE_MUTABLE_FORMAT_BIT_KHR) ic.flags |= VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT;
        VkImage img;
        VkResult r = d->CreateImage(d->device, &ic, nullptr, &img);
        if (r != VK_SUCCESS) return r;
        VkMemoryRequirements req;
        d->GetImageMemoryRequirements(d->device, img, &req);
        uint32_t type = UINT32_MAX;
        for (uint32_t k = 0; k < d->mp.memoryTypeCount && type == UINT32_MAX; k++)
            if ((req.memoryTypeBits & (1u << k)) && (d->mp.memoryTypes[k].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)) type = k;
        VkMemoryDedicatedAllocateInfo ded{VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO};
        ded.image = img;
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        mai.pNext = &ded;
        mai.allocationSize = req.size;
        mai.memoryTypeIndex = type;
        VkDeviceMemory mem;
        r = d->AllocateMemory(d->device, &mai, nullptr, &mem);
        if (r != VK_SUCCESS) return r;
        d->BindImageMemory(d->device, img, mem, 0);
        sw.images.push_back(img);
        sw.mems.push_back(mem);
        sw.state.push_back(AVAILABLE);
        sw.avail.push_back(i);
    }
    *out = (VkSwapchainKHR)(0x5ABC000000000000ULL | sw.id);
    return VK_SUCCESS;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_CreateSwapchainKHR(VkDevice device, const VkSwapchainCreateInfoKHR* ci, const VkAllocationCallbacks* alloc, VkSwapchainKHR* out) {
    DeviceData* d = dev_of(device);
    uint64_t id;
    {
        std::lock_guard<std::mutex> l(d->lock);
        id = ++d->swap_ids;
    }
    Swap sw;
    sw.id = id;
    sw.format = ci->imageFormat;
    sw.extent = ci->imageExtent;
    sw.mode = ci->presentMode;
    VkResult r;
    if (g_virt_hz > 0) {
        r = create_virtual(d, ci, out, sw);
    } else {
        VkSwapchainCreateInfoKHR c = *ci;
        if (!g_dir.empty()) c.imageUsage |= VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        r = d->CreateSwapchainKHR(device, &c, alloc, out);
    }
    logf("swapchain t=%lld tid=%ld id=%llu virtual=%d result=%d handle=%p min_images=%u format=%d colorspace=%d extent=%ux%u layers=%u usage=%x "
         "sharing=%d families=%u transform=%x alpha=%x mode=%d clipped=%u old=%p flags=%x pnext=%s\n",
         (long long)now_ns(), tid(), (unsigned long long)id, (int)sw.virt, (int)r, r == VK_SUCCESS ? (void*)*out : nullptr, ci->minImageCount,
         (int)ci->imageFormat, (int)ci->imageColorSpace, ci->imageExtent.width, ci->imageExtent.height, ci->imageArrayLayers, ci->imageUsage,
         (int)ci->imageSharingMode, ci->queueFamilyIndexCount, ci->preTransform, ci->compositeAlpha, (int)ci->presentMode, ci->clipped,
         (void*)ci->oldSwapchain, ci->flags, chain_types(ci->pNext).c_str());
    if (auto* pm = (const VkSwapchainPresentModesCreateInfoEXT*)find_struct(ci->pNext, VK_STRUCTURE_TYPE_SWAPCHAIN_PRESENT_MODES_CREATE_INFO_EXT)) {
        std::string m;
        for (uint32_t i = 0; i < pm->presentModeCount; i++) m += std::string(i ? "," : "") + std::to_string((int)pm->pPresentModes[i]);
        logf("swapchain id=%llu present_modes=%s\n", (unsigned long long)id, m.c_str());
    }
    if (r == VK_SUCCESS) {
        std::lock_guard<std::mutex> l(d->lock);
        d->swaps[*out] = sw;
    }
    return r;
}

static void wait_slots_idle(DeviceData* d) {
    std::unique_lock<std::mutex> l(d->lock);
    d->cv.wait(l, [&] {
        for (auto& s : d->slots)
            if (s.refs) return false;
        return true;
    });
}

static VKAPI_ATTR void VKAPI_CALL fhb_DestroySwapchainKHR(VkDevice device, VkSwapchainKHR sc, const VkAllocationCallbacks* alloc) {
    DeviceData* d = dev_of(device);
    if (!sc) return;
    wait_slots_idle(d);
    Swap sw;
    bool known = false;
    {
        std::lock_guard<std::mutex> l(d->lock);
        auto it = d->swaps.find(sc);
        if (it != d->swaps.end()) {
            sw = it->second;
            known = true;
            d->swaps.erase(it);
        }
    }
    logf("swapchain_destroy t=%lld id=%llu displayed=%llu\n", (long long)now_ns(), known ? (unsigned long long)sw.id : 0ULL,
         (unsigned long long)sw.displayed);
    if (known && sw.virt) {
        for (auto im : sw.images) d->DestroyImage(device, im, nullptr);
        for (auto m : sw.mems) d->FreeMemory(device, m, nullptr);
        return;
    }
    d->DestroySwapchainKHR(device, sc, alloc);
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_GetSwapchainImagesKHR(VkDevice device, VkSwapchainKHR sc, uint32_t* count, VkImage* images) {
    DeviceData* d = dev_of(device);
    std::lock_guard<std::mutex> l(d->lock);
    auto it = d->swaps.find(sc);
    if (it != d->swaps.end() && it->second.virt) {
        auto& v = it->second.images;
        if (!images) {
            *count = (uint32_t)v.size();
            return VK_SUCCESS;
        }
        uint32_t n = std::min<uint32_t>(*count, (uint32_t)v.size());
        std::copy(v.begin(), v.begin() + n, images);
        *count = n;
        return n < v.size() ? VK_INCOMPLETE : VK_SUCCESS;
    }
    VkResult r = d->GetSwapchainImagesKHR(device, sc, count, images);
    if (images && (r == VK_SUCCESS || r == VK_INCOMPLETE) && it != d->swaps.end()) it->second.images.assign(images, images + *count);
    if (images && it != d->swaps.end()) logf("swapchain_images id=%llu count=%u\n", (unsigned long long)it->second.id, *count);
    return r;
}

static VkResult acquire_virtual(DeviceData* d, VkSwapchainKHR sc, uint64_t timeout, VkSemaphore sem, VkFence fence, uint32_t* index) {
    uint32_t i;
    {
        std::unique_lock<std::mutex> l(d->lock);
        Swap& sw = d->swaps[sc];
        auto ready = [&] { return !sw.avail.empty(); };
        if (timeout == UINT64_MAX) d->cv.wait(l, ready);
        else if (!d->cv.wait_for(l, std::chrono::nanoseconds(timeout), ready)) return timeout ? VK_TIMEOUT : VK_NOT_READY;
        i = sw.avail.front();
        sw.avail.pop_front();
        sw.state[i] = ACQUIRED;
    }
    if (sem || fence) {
        std::lock_guard<std::mutex> l(d->own_queue_lock);
        VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        si.signalSemaphoreCount = sem ? 1 : 0;
        si.pSignalSemaphores = &sem;
        VkResult r = d->QueueSubmit(d->own_queue, 1, &si, fence);
        if (r != VK_SUCCESS) return r;
    }
    *index = i;
    return VK_SUCCESS;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_AcquireNextImageKHR(VkDevice device, VkSwapchainKHR sc, uint64_t timeout, VkSemaphore sem, VkFence fence, uint32_t* index) {
    DeviceData* d = dev_of(device);
    int64_t t = now_ns();
    bool virt = virt_swap(d, sc) != nullptr;
    VkResult r = virt ? acquire_virtual(d, sc, timeout, sem, fence, index) : d->AcquireNextImageKHR(device, sc, timeout, sem, fence, index);
    logf("acquire t=%lld dt=%lld tid=%ld result=%d index=%u\n", (long long)t, (long long)(now_ns() - t), tid(), (int)r, *index);
    return r;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_AcquireNextImage2KHR(VkDevice device, const VkAcquireNextImageInfoKHR* info, uint32_t* index) {
    DeviceData* d = dev_of(device);
    int64_t t = now_ns();
    bool virt = virt_swap(d, info->swapchain) != nullptr;
    VkResult r = virt ? acquire_virtual(d, info->swapchain, info->timeout, info->semaphore, info->fence, index) : d->AcquireNextImage2KHR(device, info, index);
    logf("acquire2 t=%lld dt=%lld tid=%ld result=%d index=%u\n", (long long)t, (long long)(now_ns() - t), tid(), (int)r, *index);
    return r;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_ReleaseSwapchainImagesEXT(VkDevice device, const VkReleaseSwapchainImagesInfoEXT* info) {
    DeviceData* d = dev_of(device);
    logf("release_images tid=%ld count=%u\n", tid(), info->imageIndexCount);
    if (!virt_swap(d, info->swapchain)) return d->ReleaseSwapchainImagesEXT(device, info);
    {
        std::lock_guard<std::mutex> l(d->lock);
        Swap& sw = d->swaps[info->swapchain];
        for (uint32_t k = 0; k < info->imageIndexCount; k++) {
            uint32_t i = info->pImageIndices[k];
            if (sw.state[i] == ACQUIRED) {
                sw.state[i] = AVAILABLE;
                sw.avail.push_back(i);
            }
        }
    }
    d->cv.notify_all();
    return VK_SUCCESS;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_WaitForPresentKHR(VkDevice device, VkSwapchainKHR sc, uint64_t present_id, uint64_t timeout) {
    DeviceData* d = dev_of(device);
    int64_t t = now_ns();
    if (!virt_swap(d, sc)) return d->WaitForPresentKHR(device, sc, present_id, timeout);
    VkResult r = VK_SUCCESS;
    {
        std::unique_lock<std::mutex> l(d->lock);
        Swap& sw = d->swaps[sc];
        auto ready = [&] { return sw.done_id >= present_id; };
        if (timeout == UINT64_MAX) d->cv.wait(l, ready);
        else if (!d->cv.wait_for(l, std::chrono::nanoseconds(timeout), ready)) r = VK_TIMEOUT;
    }
    logf("wait_present t=%lld dt=%lld tid=%ld id=%llu result=%d\n", (long long)t, (long long)(now_ns() - t), tid(), (unsigned long long)present_id, (int)r);
    return r;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_SetLatencySleepModeNV(VkDevice device, VkSwapchainKHR sc, const VkLatencySleepModeInfoNV* info) {
    DeviceData* d = dev_of(device);
    logf("latency_sleep_mode tid=%ld low_latency=%u boost=%u min_interval_us=%u\n", tid(), info ? info->lowLatencyMode : 0, info ? info->lowLatencyBoost : 0,
         info ? info->minimumIntervalUs : 0);
    if (!virt_swap(d, sc)) return d->SetLatencySleepModeNV(device, sc, info);
    return VK_SUCCESS;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_LatencySleepNV(VkDevice device, VkSwapchainKHR sc, const VkLatencySleepInfoNV* info) {
    DeviceData* d = dev_of(device);
    if (!virt_swap(d, sc)) return d->LatencySleepNV(device, sc, info);
    VkSemaphoreSignalInfo si{VK_STRUCTURE_TYPE_SEMAPHORE_SIGNAL_INFO};
    si.semaphore = info->signalSemaphore;
    si.value = info->value;
    logf("latency_sleep t=%lld tid=%ld value=%llu\n", (long long)now_ns(), tid(), (unsigned long long)info->value);
    return d->SignalSemaphore(device, &si);
}

static VKAPI_ATTR void VKAPI_CALL fhb_SetLatencyMarkerNV(VkDevice device, VkSwapchainKHR sc, const VkSetLatencyMarkerInfoNV* info) {
    DeviceData* d = dev_of(device);
    if (!virt_swap(d, sc)) d->SetLatencyMarkerNV(device, sc, info);
}

static VKAPI_ATTR void VKAPI_CALL fhb_GetLatencyTimingsNV(VkDevice device, VkSwapchainKHR sc, VkGetLatencyMarkerInfoNV* info) {
    DeviceData* d = dev_of(device);
    if (!virt_swap(d, sc)) {
        d->GetLatencyTimingsNV(device, sc, info);
        return;
    }
    info->timingCount = 0;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_GetDeviceGroupSurfacePresentModesKHR(VkDevice device, VkSurfaceKHR surface, VkDeviceGroupPresentModeFlagsKHR* modes) {
    DeviceData* d = dev_of(device);
    VkResult r = d->GetDeviceGroupSurfacePresentModesKHR(device, surface, modes);
    if (r != VK_SUCCESS && g_virt_hz > 0) {
        *modes = VK_DEVICE_GROUP_PRESENT_MODE_LOCAL_BIT_KHR;
        r = VK_SUCCESS;
    }
    return r;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_QueueSubmit(VkQueue queue, uint32_t n, const VkSubmitInfo* si, VkFence fence) {
    DeviceData* d = dev_of(queue);
    uint32_t cbs = 0, waits = 0, sigs = 0;
    for (uint32_t i = 0; i < n; i++) cbs += si[i].commandBufferCount, waits += si[i].waitSemaphoreCount, sigs += si[i].signalSemaphoreCount;
    uint32_t fam;
    {
        std::lock_guard<std::mutex> l(d->lock);
        fam = d->family.count(queue) ? d->family[queue] : 99;
        d->submits++;
    }
    logf("submit t=%lld tid=%ld family=%u batches=%u cbs=%u waits=%u signals=%u fence=%d pnext=%s\n", (long long)now_ns(), tid(), fam, n, cbs, waits, sigs,
         fence != VK_NULL_HANDLE, n ? chain_types(si[0].pNext).c_str() : "-");
    return d->QueueSubmit(queue, n, si, fence);
}

static VkResult submit2_common(PFN_vkQueueSubmit2 next, DeviceData* d, VkQueue queue, uint32_t n, const VkSubmitInfo2* si, VkFence fence, const char* tag) {
    uint32_t cbs = 0, waits = 0, sigs = 0;
    for (uint32_t i = 0; i < n; i++) cbs += si[i].commandBufferInfoCount, waits += si[i].waitSemaphoreInfoCount, sigs += si[i].signalSemaphoreInfoCount;
    uint32_t fam;
    {
        std::lock_guard<std::mutex> l(d->lock);
        fam = d->family.count(queue) ? d->family[queue] : 99;
        d->submits++;
    }
    logf("%s t=%lld tid=%ld family=%u batches=%u cbs=%u waits=%u signals=%u fence=%d\n", tag, (long long)now_ns(), tid(), fam, n, cbs, waits, sigs,
         fence != VK_NULL_HANDLE);
    return next(queue, n, si, fence);
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_QueueSubmit2(VkQueue queue, uint32_t n, const VkSubmitInfo2* si, VkFence fence) {
    DeviceData* d = dev_of(queue);
    return submit2_common(d->QueueSubmit2, d, queue, n, si, fence, "submit2");
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_QueueSubmit2KHR(VkQueue queue, uint32_t n, const VkSubmitInfo2* si, VkFence fence) {
    DeviceData* d = dev_of(queue);
    return submit2_common(d->QueueSubmit2KHR, d, queue, n, si, fence, "submit2khr");
}

static VkCommandBuffer slot_cb(DeviceData* d, Slot& s, uint32_t family) {
    auto it = s.cb.find(family);
    if (it != s.cb.end()) return it->second;
    if (!d->pools.count(family)) {
        VkCommandPoolCreateInfo ci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
        ci.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        ci.queueFamilyIndex = family;
        d->CreateCommandPool(d->device, &ci, nullptr, &d->pools[family]);
    }
    VkCommandBufferAllocateInfo ai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    ai.commandPool = d->pools[family];
    ai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    ai.commandBufferCount = 1;
    VkCommandBuffer cb;
    d->AllocateCommandBuffers(d->device, &ai, &cb);
    if (d->set_loader_data) d->set_loader_data(d->device, cb);
    else *(void**)cb = *(void**)d->device;
    s.cb[family] = cb;
    return cb;
}

static void slot_size(DeviceData* d, Slot& s, VkDeviceSize need) {
    if (s.size >= need) return;
    if (s.buf) d->DestroyBuffer(d->device, s.buf, nullptr);
    if (s.mem) d->FreeMemory(d->device, s.mem, nullptr);
    VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bci.size = need;
    bci.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    d->CreateBuffer(d->device, &bci, nullptr, &s.buf);
    VkMemoryRequirements req;
    d->GetBufferMemoryRequirements(d->device, s.buf, &req);
    VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    mai.allocationSize = req.size;
    mai.memoryTypeIndex = d->mem_type;
    d->AllocateMemory(d->device, &mai, nullptr, &s.mem);
    d->BindBufferMemory(d->device, s.buf, s.mem, 0);
    d->MapMemory(d->device, s.mem, 0, VK_WHOLE_SIZE, 0, (void**)&s.map);
    s.size = need;
}

static VKAPI_ATTR VkResult VKAPI_CALL fhb_QueuePresentKHR(VkQueue queue, const VkPresentInfoKHR* pi) {
    DeviceData* d = dev_of(queue);
    int64_t t = now_ns();
    uint32_t fam;
    uint64_t seq;
    std::string scs;
    bool virt = false;
    {
        std::lock_guard<std::mutex> l(d->lock);
        fam = d->family.count(queue) ? d->family[queue] : 99;
        seq = d->seq++;
        for (uint32_t i = 0; i < pi->swapchainCount; i++) {
            auto it = d->swaps.find(pi->pSwapchains[i]);
            scs += std::string(i ? "," : "") + std::to_string(it == d->swaps.end() ? 0 : it->second.id) + ":" + std::to_string(pi->pImageIndices[i]);
            if (it != d->swaps.end() && it->second.virt) virt = true;
        }
    }
    auto* pid = (const VkPresentIdKHR*)find_struct(pi->pNext, VK_STRUCTURE_TYPE_PRESENT_ID_KHR);
    auto* pfence = (const VkSwapchainPresentFenceInfoEXT*)find_struct(pi->pNext, VK_STRUCTURE_TYPE_SWAPCHAIN_PRESENT_FENCE_INFO_EXT);
    auto* pmode = (const VkSwapchainPresentModeInfoEXT*)find_struct(pi->pNext, VK_STRUCTURE_TYPE_SWAPCHAIN_PRESENT_MODE_INFO_EXT);
    logf("present seq=%llu t=%lld tid=%ld family=%u swapchains=%s waits=%u present_id=%llu fence=%d mode=%d pnext=%s\n", (unsigned long long)seq,
         (long long)t, tid(), fam, scs.c_str(), pi->waitSemaphoreCount, pid && pid->pPresentIds ? (unsigned long long)pid->pPresentIds[0] : 0ULL,
         pfence && pfence->pFences ? (int)(pfence->pFences[0] != VK_NULL_HANDLE) : -1, pmode ? (int)pmode->pPresentModes[0] : -1,
         chain_types(pi->pNext).c_str());
    const bool cap = !g_dir.empty();
    if (!cap && !virt) return d->QueuePresentKHR(queue, pi);

    std::unique_lock<std::mutex> l(d->lock);
    for (uint32_t i = 0; i < pi->swapchainCount; i++) {
        auto it = d->swaps.find(pi->pSwapchains[i]);
        if (it == d->swaps.end() || pi->pImageIndices[i] >= it->second.images.size() || it->second.virt != virt) {
            logf("present seq=%llu not handled: unknown swapchain or image\n", (unsigned long long)seq);
            l.unlock();
            return virt ? VK_ERROR_OUT_OF_DATE_KHR : d->QueuePresentKHR(queue, pi);
        }
    }
    int si = d->next_slot;
    d->next_slot = (d->next_slot + 1) % (int)d->slots.size();
    d->cv.wait(l, [&] { return d->slots[si].refs == 0; });
    Slot& s = d->slots[si];
    std::vector<Part> parts;
    VkDeviceSize total = 0;
    for (uint32_t i = 0; i < pi->swapchainCount; i++) {
        Swap& sw = d->swaps[pi->pSwapchains[i]];
        VkDeviceSize bytes = (VkDeviceSize)sw.extent.width * sw.extent.height * 4;
        uint64_t present_id = pid && pid->pPresentIds && i < pid->swapchainCount ? pid->pPresentIds[i] : 0;
        parts.push_back(Part{pi->pSwapchains[i], sw.id, pi->pImageIndices[i], total, bytes, sw.extent.width, sw.extent.height, sw.format, present_id});
        total += (bytes + 255) & ~(VkDeviceSize)255;
        if (virt) {
            sw.state[pi->pImageIndices[i]] = QUEUED;
            if (pmode && i < pmode->swapchainCount) sw.mode = pmode->pPresentModes[i];
        }
    }
    VkCommandBuffer cb = VK_NULL_HANDLE;
    if (cap) {
        slot_size(d, s, total);
        cb = slot_cb(d, s, fam);
        d->ResetCommandBuffer(cb, 0);
        VkCommandBufferBeginInfo bi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        bi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        d->BeginCommandBuffer(cb, &bi);
        for (uint32_t i = 0; i < pi->swapchainCount; i++) {
            Swap& sw = d->swaps[pi->pSwapchains[i]];
            VkImage img = sw.images[pi->pImageIndices[i]];
            VkImageMemoryBarrier b{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
            b.srcAccessMask = VK_ACCESS_MEMORY_WRITE_BIT;
            b.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT;
            b.oldLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
            b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
            b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
            b.image = img;
            b.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
            d->CmdPipelineBarrier(cb, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, nullptr, 0, nullptr, 1, &b);
            VkBufferImageCopy r{};
            r.bufferOffset = parts[i].offset;
            r.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
            r.imageExtent = {sw.extent.width, sw.extent.height, 1};
            d->CmdCopyImageToBuffer(cb, img, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, s.buf, 1, &r);
            b.srcAccessMask = 0;
            b.dstAccessMask = 0;
            b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
            b.newLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
            d->CmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, 0, 0, nullptr, 0, nullptr, 1, &b);
        }
        VkBufferMemoryBarrier bb{VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER};
        bb.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        bb.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        bb.srcQueueFamilyIndex = bb.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        bb.buffer = s.buf;
        bb.size = VK_WHOLE_SIZE;
        d->CmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 0, nullptr, 1, &bb, 0, nullptr);
        d->EndCommandBuffer(cb);
    }
    VkFence present_fence = pfence && pfence->pFences ? pfence->pFences[0] : VK_NULL_HANDLE;
    std::vector<VkPipelineStageFlags> stages(pi->waitSemaphoreCount, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
    VkSubmitInfo sub{VK_STRUCTURE_TYPE_SUBMIT_INFO};
    sub.waitSemaphoreCount = pi->waitSemaphoreCount;
    sub.pWaitSemaphores = pi->pWaitSemaphores;
    sub.pWaitDstStageMask = stages.data();
    sub.commandBufferCount = cb ? 1 : 0;
    sub.pCommandBuffers = &cb;
    sub.signalSemaphoreCount = (!virt || present_fence) ? 1 : 0;
    sub.pSignalSemaphores = &s.sem;
    d->ResetFences(d->device, 1, &s.fence);
    VkResult r = d->QueueSubmit(queue, 1, &sub, s.fence);
    if (r != VK_SUCCESS) {
        logf("capture submit failed %d\n", (int)r);
        l.unlock();
        return virt ? r : d->QueuePresentKHR(queue, pi);
    }
    if (virt && present_fence) {
        VkPipelineStageFlags st = VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
        VkSubmitInfo fs{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        fs.waitSemaphoreCount = 1;
        fs.pWaitSemaphores = &s.sem;
        fs.pWaitDstStageMask = &st;
        d->QueueSubmit(queue, 1, &fs, present_fence);
    }
    s.refs = (cap ? 1 : 0) + (virt ? 1 : 0);
    if (cap) d->jobs.push_back(Job{si, seq, t, fam, parts});
    if (virt) d->disp_jobs.push_back(Job{si, seq, t, fam, parts});
    l.unlock();
    d->cv.notify_all();
    if (virt) {
        if (pi->pResults)
            for (uint32_t i = 0; i < pi->swapchainCount; i++) pi->pResults[i] = VK_SUCCESS;
        return VK_SUCCESS;
    }
    VkPresentInfoKHR p = *pi;
    p.waitSemaphoreCount = 1;
    p.pWaitSemaphores = &s.sem;
    return d->QueuePresentKHR(queue, &p);
}

static void log_lookup(char kind, const char* name, bool found) {
    static std::mutex m;
    static std::set<std::string> seen;
    std::lock_guard<std::mutex> l(m);
    if (seen.insert(std::string(1, kind) + name).second && getenv("FHB_CAP_LOOKUPS")) logf("lookup %c %s %s tid=%ld\n", kind, name, found ? "ok" : "null", tid());
}

static PFN_vkVoidFunction device_hook(const char* name) {
#define HOOK(n) \
    if (!strcmp(name, "vk" #n)) return (PFN_vkVoidFunction)fhb_##n;
    HOOK(DestroyDevice) HOOK(GetDeviceQueue) HOOK(GetDeviceQueue2) HOOK(CreateSwapchainKHR) HOOK(DestroySwapchainKHR)
    HOOK(GetSwapchainImagesKHR) HOOK(QueuePresentKHR) HOOK(QueueSubmit) HOOK(QueueSubmit2) HOOK(QueueSubmit2KHR)
    HOOK(AcquireNextImageKHR) HOOK(AcquireNextImage2KHR) HOOK(ReleaseSwapchainImagesEXT) HOOK(WaitForPresentKHR)
    HOOK(SetLatencySleepModeNV) HOOK(LatencySleepNV) HOOK(SetLatencyMarkerNV) HOOK(GetLatencyTimingsNV)
    HOOK(GetDeviceGroupSurfacePresentModesKHR)
#undef HOOK
    return nullptr;
}

static PFN_vkVoidFunction instance_hook(const char* name) {
    if (!strcmp(name, "vkGetPhysicalDeviceSurfacePresentModesKHR")) return (PFN_vkVoidFunction)fhb_GetPhysicalDeviceSurfacePresentModesKHR;
    if (!strcmp(name, "vkGetPhysicalDeviceSurfaceCapabilities2KHR")) return (PFN_vkVoidFunction)fhb_GetPhysicalDeviceSurfaceCapabilities2KHR;
    return nullptr;
}

EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL fhb_GetDeviceProcAddr(VkDevice device, const char* name);

EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL fhb_GetDeviceProcAddr(VkDevice device, const char* name) {
    if (!strcmp(name, "vkGetDeviceProcAddr")) return (PFN_vkVoidFunction)fhb_GetDeviceProcAddr;
    DeviceData* d = dev_of(device);
    PFN_vkVoidFunction next = d->gdpa(device, name);
    PFN_vkVoidFunction mine = device_hook(name);
    log_lookup('d', name, next != nullptr);
    return mine && next ? mine : next;
}

EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL fhb_GetInstanceProcAddr(VkInstance instance, const char* name) {
    if (!strcmp(name, "vkGetInstanceProcAddr")) return (PFN_vkVoidFunction)fhb_GetInstanceProcAddr;
    if (!strcmp(name, "vkCreateInstance")) return (PFN_vkVoidFunction)fhb_CreateInstance;
    if (!strcmp(name, "vkDestroyInstance")) return (PFN_vkVoidFunction)fhb_DestroyInstance;
    if (!strcmp(name, "vkCreateDevice")) return (PFN_vkVoidFunction)fhb_CreateDevice;
    if (!strcmp(name, "vkGetDeviceProcAddr")) return (PFN_vkVoidFunction)fhb_GetDeviceProcAddr;
    if (!instance) return nullptr;
    InstanceData* id = inst_of(instance);
    PFN_vkVoidFunction next = id->gipa(instance, name);
    PFN_vkVoidFunction mine = device_hook(name);
    if (!mine) mine = instance_hook(name);
    log_lookup('i', name, next != nullptr);
    return mine && next ? mine : next;
}
