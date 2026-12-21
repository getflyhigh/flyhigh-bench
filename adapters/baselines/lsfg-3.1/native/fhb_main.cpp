#include "common/utils.hpp"
#include "core/commandbuffer.hpp"
#include "core/commandpool.hpp"
#include "core/device.hpp"
#include "core/fence.hpp"
#include "core/image.hpp"
#include "core/instance.hpp"
#include "extract/extract.hpp"
#include "lsfg_3_1.hpp"

#include <vulkan/vulkan_core.h>
#include <unistd.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

using namespace LSFG;
using namespace LSFG_3_1;

static uint32_t envu(const char* k, uint32_t d) { const char* v = std::getenv(k); return v ? static_cast<uint32_t>(std::atoi(v)) : d; }
static std::string envs(const char* k) { const char* v = std::getenv(k); return v ? std::string(v) : std::string(); }

static void download(const Core::Device& device, const Core::CommandPool& pool, Core::Image& image, const std::string& path) {
    const VkDevice dev = device.handle();
    const VkExtent2D ext = image.getExtent();
    const VkDeviceSize size = static_cast<VkDeviceSize>(ext.width) * ext.height * 4;
    VkBufferCreateInfo bci{};
    bci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
    bci.size = size;
    bci.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
    VkBuffer buf{};
    vkCreateBuffer(dev, &bci, nullptr, &buf);
    VkMemoryRequirements req{};
    vkGetBufferMemoryRequirements(dev, buf, &req);
    VkPhysicalDeviceMemoryProperties props{};
    vkGetPhysicalDeviceMemoryProperties(device.getPhysicalDevice(), &props);
    const VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t type = 0;
    for (uint32_t i = 0; i < props.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1U << i)) && (props.memoryTypes[i].propertyFlags & want) == want) { type = i; break; }
    VkMemoryAllocateInfo mai{};
    mai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
    mai.allocationSize = req.size;
    mai.memoryTypeIndex = type;
    VkDeviceMemory mem{};
    vkAllocateMemory(dev, &mai, nullptr, &mem);
    vkBindBufferMemory(dev, buf, mem, 0);
    Core::CommandBuffer cb(device, pool);
    cb.begin();
    VkImageMemoryBarrier bar{};
    bar.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
    bar.srcAccessMask = VK_ACCESS_MEMORY_WRITE_BIT;
    bar.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT;
    bar.oldLayout = image.getLayout();
    bar.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
    bar.image = image.handle();
    bar.subresourceRange = { image.getAspectFlags(), 0, 1, 0, 1 };
    image.setLayout(VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
    vkCmdPipelineBarrier(cb.handle(), VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, nullptr, 0, nullptr, 1, &bar);
    VkBufferImageCopy region{};
    region.imageSubresource = { image.getAspectFlags(), 0, 0, 1 };
    region.imageExtent = { ext.width, ext.height, 1 };
    vkCmdCopyImageToBuffer(cb.handle(), image.handle(), VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buf, 1, &region);
    cb.end();
    Core::Fence fence(device);
    cb.submit(device.getComputeQueue(), fence);
    (void)fence.wait(device);
    void* data = nullptr;
    vkMapMemory(dev, mem, 0, size, 0, &data);
    std::ofstream out(path, std::ios::binary);
    out.write(static_cast<const char*>(data), static_cast<std::streamsize>(size));
    out.close();
    vkUnmapMemory(dev, mem);
    vkDestroyBuffer(dev, buf, nullptr);
    vkFreeMemory(dev, mem, nullptr);
}

int main() {
    const VkExtent2D ext = { envu("FHB_W", 0), envu("FHB_H", 0) };
    const uint32_t n = envu("FHB_N", 0), mult = envu("FHB_MULT", 2), cost = envu("FHB_COST", 0);
    const float flow = envu("FHB_FLOWSCALE_X100", 100) / 100.0F;
    const std::string in = envs("FHB_IN"), out = envs("FHB_OUT"), timing = envs("FHB_TIMING"), serve = envs("FHB_SERVE");
    if (!ext.width || !ext.height || mult < 2 || (serve.empty() && (n < 2 || in.empty() || out.empty()))) { fprintf(stderr, "bad env\n"); return 2; }
    const VkFormat fmt = VK_FORMAT_R8G8B8A8_UNORM;

    const Core::Instance instance{};
    const Core::Device device{instance, 0x1463ABAC, false};
    const Core::CommandPool pool{device};
    std::array<int, 2> fds{};
    std::vector<int> outFds(mult - 1);
    Core::Image f0{device, ext, fmt, VK_IMAGE_USAGE_TRANSFER_DST_BIT, VK_IMAGE_ASPECT_COLOR_BIT, &fds.at(0)};
    Core::Image f1{device, ext, fmt, VK_IMAGE_USAGE_TRANSFER_DST_BIT, VK_IMAGE_ASPECT_COLOR_BIT, &fds.at(1)};
    std::vector<Core::Image> outs;
    for (uint32_t i = 0; i < mult - 1; i++)
        outs.emplace_back(device, ext, fmt, VK_IMAGE_USAGE_TRANSFER_SRC_BIT, VK_IMAGE_ASPECT_COLOR_BIT, &outFds.at(i));
    Extract::extractShaders();
    initialize(0x1463ABAC, false, 1.0F / flow, mult - 1, false, Extract::getShader);
    const int32_t id = createContext(fds.at(0), fds.at(1), outFds, ext, fmt);
    Utils::clearImage(device, f0);
    Utils::clearImage(device, f1);

    char name[64];
    if (!serve.empty()) {
        char line[64];
        uint32_t fc = 0;
        printf("ready\n");
        fflush(stdout);
        while (fgets(line, sizeof line, stdin) && std::string(line).rfind("quit", 0) != 0) {
            Utils::uploadImage(device, pool, fc % 2 == 0 ? f0 : f1, serve + "/in.rgba");
            presentContext(id, -1, {});
            vkDeviceWaitIdle(device.handle());
            uint32_t made = 0;
            if (fc > 0)
                for (uint32_t j = 0; j < mult - 1; j++, made++) {
                    snprintf(name, sizeof name, "/out_%u.rgba", j + 1);
                    download(device, pool, outs.at(j), serve + name);
                }
            fc++;
            printf("ok %u\n", made);
            fflush(stdout);
        }
        deleteContext(id);
        finalize();
        std::_Exit(0);
    }
    if (cost) {
        const std::string go = envs("FHB_COST_DIR") + "/go", stop = envs("FHB_COST_DIR") + "/stop";
        Utils::uploadImage(device, pool, f0, in + "/000000.dds");
        Utils::uploadImage(device, pool, f1, in + "/000001.dds");
        for (uint32_t i = 0; i < 30; i++) presentContext(id, -1, {});
        printf("ready\n");
        fflush(stdout);
        while (access(go.c_str(), F_OK) != 0) presentContext(id, -1, {});
        auto t0 = std::chrono::high_resolution_clock::now();
        for (uint32_t i = 0; i < cost; i++) presentContext(id, -1, {});
        auto t1 = std::chrono::high_resolution_clock::now();
        printf("cost_ms %.4f\n", std::chrono::duration<double, std::milli>(t1 - t0).count() / cost);
        fflush(stdout);
        while (access(stop.c_str(), F_OK) != 0) presentContext(id, -1, {});
        std::_Exit(0);
    }
    std::vector<double> ms;
    for (uint32_t fc = 0; fc < n; fc++) {
        snprintf(name, sizeof name, "/%06u.dds", fc);
        Utils::uploadImage(device, pool, fc % 2 == 0 ? f0 : f1, in + name);
        auto t0 = std::chrono::high_resolution_clock::now();
        presentContext(id, -1, {});
        vkDeviceWaitIdle(device.handle());
        auto t1 = std::chrono::high_resolution_clock::now();
        if (fc == 0) continue;
        ms.push_back(std::chrono::duration<double, std::milli>(t1 - t0).count());
        for (uint32_t j = 0; j < mult - 1; j++) {
            snprintf(name, sizeof name, "/%06u_%u.raw", fc - 1, j + 1);
            download(device, pool, outs.at(j), out + name);
        }
    }
    if (!timing.empty()) {
        FILE* f = fopen(timing.c_str(), "w");
        for (double v : ms) fprintf(f, "%.4f\n", v);
        fclose(f);
    }
    fprintf(stderr, "[fhb] %u frames, %u intervals x %u\n", n, n - 1, mult - 1);
    deleteContext(id);
    finalize();
    std::_Exit(0);
}
