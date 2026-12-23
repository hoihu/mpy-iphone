#include "gpu.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void vk_check(VkResult r, const char *what, int line) {
    if (r == VK_SUCCESS) return;
    fprintf(stderr, "drive: %s = %d (line %d)\n", what, r, line);
    fflush(stderr);
    exit(3);
}

static uint32_t mem_type(Gpu *g, uint32_t bits, VkMemoryPropertyFlags want, VkMemoryPropertyFlags nice) {
    for (int pass = 0; pass < 2; pass++)
        for (uint32_t i = 0; i < g->mem.memoryTypeCount; i++) {
            VkMemoryPropertyFlags f = g->mem.memoryTypes[i].propertyFlags, w = want | (pass ? 0 : nice);
            if ((bits >> i & 1) && (f & w) == w) return i;
        }
    fprintf(stderr, "drive: no memory of the kind needed\n");
    exit(3);
}

#define HOST (VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)

void gpu_open(Gpu *g) {
    VkApplicationInfo ai = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .pApplicationName = "drive", .apiVersion = VK_API_VERSION_1_1};
    VkInstanceCreateInfo ii = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &ai};
    VK(vkCreateInstance(&ii, NULL, &g->inst));
    uint32_t n = 1;
    VkResult r = vkEnumeratePhysicalDevices(g->inst, &n, &g->phy);
    if (r != VK_SUCCESS && r != VK_INCOMPLETE) vk_check(r, "vkEnumeratePhysicalDevices", __LINE__);
    if (n < 1) {
        fprintf(stderr, "drive: no Vulkan device\n");
        exit(3);
    }
    VkPhysicalDeviceProperties p;
    vkGetPhysicalDeviceProperties(g->phy, &p);
    snprintf(g->name, sizeof g->name, "%s", p.deviceName);
    vkGetPhysicalDeviceMemoryProperties(g->phy, &g->mem);
    float one = 1;
    VkDeviceQueueCreateInfo qi = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount = 1, .pQueuePriorities = &one};
    VkDeviceCreateInfo di = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &qi};
    VK(vkCreateDevice(g->phy, &di, NULL, &g->dev));
    vkGetDeviceQueue(g->dev, 0, 0, &g->q);
    VkCommandPoolCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT};
    VK(vkCreateCommandPool(g->dev, &ci, NULL, &g->pool));

    VkSamplerCreateInfo si = {
        .sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO, .magFilter = VK_FILTER_LINEAR, .minFilter = VK_FILTER_LINEAR,
        .mipmapMode = VK_SAMPLER_MIPMAP_MODE_LINEAR, .maxLod = 16,
    };
    VK(vkCreateSampler(g->dev, &si, NULL, &g->wrap));
    si.addressModeU = si.addressModeV = si.addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;
    VK(vkCreateSampler(g->dev, &si, NULL, &g->clamp));

    VkDescriptorSetLayoutBinding fb = {.descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .descriptorCount = 1,
        .stageFlags = VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT};
    VkDescriptorSetLayoutBinding tb[4];
    for (int i = 0; i < 4; i++)
        tb[i] = (VkDescriptorSetLayoutBinding){.binding = i, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
            .descriptorCount = 1, .stageFlags = VK_SHADER_STAGE_FRAGMENT_BIT};
    VkDescriptorSetLayoutCreateInfo li = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1, .pBindings = &fb};
    VK(vkCreateDescriptorSetLayout(g->dev, &li, NULL, &g->set_frame));
    li.bindingCount = 4; li.pBindings = tb;
    VK(vkCreateDescriptorSetLayout(g->dev, &li, NULL, &g->set_tex));
    VkPushConstantRange pr = {VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, 96};
    VkDescriptorSetLayout sets[2] = {g->set_frame, g->set_tex};
    VkPipelineLayoutCreateInfo pi = {.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 2, .pSetLayouts = sets,
        .pushConstantRangeCount = 1, .pPushConstantRanges = &pr};
    VK(vkCreatePipelineLayout(g->dev, &pi, NULL, &g->layout));
    VkDescriptorPoolSize ps[2] = {{VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 8}, {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 128}};
    VkDescriptorPoolCreateInfo dp = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = 40, .poolSizeCount = 2, .pPoolSizes = ps};
    VK(vkCreateDescriptorPool(g->dev, &dp, NULL, &g->dpool));
}

Buf gpu_buffer(Gpu *g, VkDeviceSize size, VkBufferUsageFlags use, const void *data) {
    Buf b = {.size = size};
    VkBufferCreateInfo bi = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size, .usage = use};
    VK(vkCreateBuffer(g->dev, &bi, NULL, &b.b));
    VkMemoryRequirements mr;
    vkGetBufferMemoryRequirements(g->dev, b.b, &mr);
    VkMemoryAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = mr.size,
        .memoryTypeIndex = mem_type(g, mr.memoryTypeBits, HOST, use & VK_BUFFER_USAGE_TRANSFER_DST_BIT ? VK_MEMORY_PROPERTY_HOST_CACHED_BIT : 0)};
    VK(vkAllocateMemory(g->dev, &ai, NULL, &b.m));
    VK(vkBindBufferMemory(g->dev, b.b, b.m, 0));
    VK(vkMapMemory(g->dev, b.m, 0, VK_WHOLE_SIZE, 0, &b.p));
    if (data) memcpy(b.p, data, size);
    return b;
}

Img gpu_image(Gpu *g, int w, int h, int mips, VkFormat f, VkImageUsageFlags use, VkImageTiling tiling) {
    Img t = {.w = w, .h = h, .f = f};
    VkImageCreateInfo ii = {.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D, .format = f,
        .extent = {w, h, 1}, .mipLevels = mips, .arrayLayers = 1, .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = tiling, .usage = use};
    VK(vkCreateImage(g->dev, &ii, NULL, &t.i));
    VkMemoryRequirements mr;
    vkGetImageMemoryRequirements(g->dev, t.i, &mr);
    VkMemoryAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = mr.size,
        .memoryTypeIndex = mem_type(g, mr.memoryTypeBits, tiling == VK_IMAGE_TILING_LINEAR ? HOST : 0,
            tiling == VK_IMAGE_TILING_LINEAR ? VK_MEMORY_PROPERTY_HOST_CACHED_BIT : VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)};
    VK(vkAllocateMemory(g->dev, &ai, NULL, &t.m));
    VK(vkBindImageMemory(g->dev, t.i, t.m, 0));
    VkImageViewCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = t.i, .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = f,
        .subresourceRange = {f == VK_FORMAT_D32_SFLOAT ? VK_IMAGE_ASPECT_DEPTH_BIT : VK_IMAGE_ASPECT_COLOR_BIT, 0, mips, 0, 1}};
    VK(vkCreateImageView(g->dev, &vi, NULL, &t.v));
    return t;
}

static VkCommandBuffer once_begin(Gpu *g) {
    VkCommandBuffer c;
    VkCommandBufferAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = g->pool, .commandBufferCount = 1};
    VK(vkAllocateCommandBuffers(g->dev, &ai, &c));
    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    VK(vkBeginCommandBuffer(c, &bi));
    return c;
}

static void once_end(Gpu *g, VkCommandBuffer c) {
    VK(vkEndCommandBuffer(c));
    VkFence f;
    VkFenceCreateInfo fi = {.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VK(vkCreateFence(g->dev, &fi, NULL, &f));
    VkSubmitInfo si = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &c};
    VK(vkQueueSubmit(g->q, 1, &si, f));
    VK(vkWaitForFences(g->dev, 1, &f, 1, 20000000000ull));
    vkDestroyFence(g->dev, f, NULL);
    vkFreeCommandBuffers(g->dev, g->pool, 1, &c);
}

Img gpu_texture(Gpu *g, World *w, const char *name) {
    Entry e;
    uint8_t *p = world_entry(w, name, &e);
    int mips = e.kind >> 8, bytes = (e.kind & 255) == 1 ? 2 : 4;
    Img t = gpu_image(g, e.w, e.h, mips, bytes == 2 ? VK_FORMAT_R8G8_UNORM : VK_FORMAT_R8G8B8A8_UNORM,
        VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT, VK_IMAGE_TILING_OPTIMAL);
    Buf s = gpu_buffer(g, e.size, VK_BUFFER_USAGE_TRANSFER_SRC_BIT, p);
    free(p);
    VkCommandBuffer c = once_begin(g);
    VkImageMemoryBarrier b = {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER, .dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
        .newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, .srcQueueFamilyIndex = -1, .dstQueueFamilyIndex = -1, .image = t.i,
        .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, mips, 0, 1}};
    vkCmdPipelineBarrier(c, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, 0, NULL, 0, NULL, 1, &b);
    VkBufferImageCopy r[16];
    VkDeviceSize at = 0;
    for (int i = 0; i < mips; i++) {
        int mw = e.w >> i ? e.w >> i : 1, mh = e.h >> i ? e.h >> i : 1;
        r[i] = (VkBufferImageCopy){.bufferOffset = at, .imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, i, 0, 1}, .imageExtent = {mw, mh, 1}};
        at += (VkDeviceSize)mw * mh * bytes;
    }
    vkCmdCopyBufferToImage(c, s.b, t.i, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, mips, r);
    b.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT; b.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
    b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL; b.newLayout = VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
    vkCmdPipelineBarrier(c, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, 0, 0, NULL, 0, NULL, 1, &b);
    once_end(g, c);
    vkDestroyBuffer(g->dev, s.b, NULL);
    vkFreeMemory(g->dev, s.m, NULL);
    return t;
}

VkDescriptorSet gpu_textures(Gpu *g, int n, const Img **t, const VkSampler *s) {
    VkDescriptorSet d;
    VkDescriptorSetAllocateInfo ai = {.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = g->dpool,
        .descriptorSetCount = 1, .pSetLayouts = &g->set_tex};
    VK(vkAllocateDescriptorSets(g->dev, &ai, &d));
    VkDescriptorImageInfo ii[4];
    VkWriteDescriptorSet w[4];
    for (int i = 0; i < 4; i++) {
        int k = i < n ? i : 0;
        ii[i] = (VkDescriptorImageInfo){s[k], t[k]->v, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
        w[i] = (VkWriteDescriptorSet){.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = d, .dstBinding = i, .descriptorCount = 1,
            .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &ii[i]};
    }
    vkUpdateDescriptorSets(g->dev, 4, w, 0, NULL);
    return d;
}

VkPipeline gpu_pipeline(Gpu *g, VkRenderPass pass, const uint32_t *vs, size_t vn, const uint32_t *fs, size_t fn,
    int stride, int n_attr, const VkVertexInputAttributeDescription *attr, int depth, int blend) {
    VkShaderModule m[2];
    VkShaderModuleCreateInfo mi = {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = vn, .pCode = vs};
    VK(vkCreateShaderModule(g->dev, &mi, NULL, &m[0]));
    mi.codeSize = fn; mi.pCode = fs;
    VK(vkCreateShaderModule(g->dev, &mi, NULL, &m[1]));
    VkPipelineShaderStageCreateInfo st[2] = {
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = m[0], .pName = "main"},
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = m[1], .pName = "main"},
    };
    VkVertexInputBindingDescription vb = {0, stride, VK_VERTEX_INPUT_RATE_VERTEX};
    VkPipelineVertexInputStateCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = stride ? 1 : 0, .pVertexBindingDescriptions = &vb,
        .vertexAttributeDescriptionCount = n_attr, .pVertexAttributeDescriptions = attr};
    VkPipelineInputAssemblyStateCreateInfo ia = {.sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkPipelineViewportStateCreateInfo vp = {.sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1, .scissorCount = 1};
    VkPipelineRasterizationStateCreateInfo rs = {.sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL, .cullMode = VK_CULL_MODE_NONE, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo ms = {.sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO, .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    VkPipelineDepthStencilStateCreateInfo ds = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO,
        .depthTestEnable = depth != DEPTH_NONE, .depthWriteEnable = depth == DEPTH_WRITE, .depthCompareOp = VK_COMPARE_OP_GREATER_OR_EQUAL};
    VkPipelineColorBlendAttachmentState ba = {.colorWriteMask = blend == OPAQUE ? 15 : 7, .blendEnable = blend != OPAQUE,
        .srcColorBlendFactor = blend == MULTIPLY ? VK_BLEND_FACTOR_ZERO : VK_BLEND_FACTOR_SRC_ALPHA,
        .dstColorBlendFactor = blend == MULTIPLY ? VK_BLEND_FACTOR_SRC_COLOR : blend == ADD ? VK_BLEND_FACTOR_ONE : VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
        .srcAlphaBlendFactor = VK_BLEND_FACTOR_ZERO, .dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE};
    VkPipelineColorBlendStateCreateInfo cb = {.sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO, .attachmentCount = 1, .pAttachments = &ba};
    VkDynamicState dy[2] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
    VkPipelineDynamicStateCreateInfo di = {.sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO, .dynamicStateCount = 2, .pDynamicStates = dy};
    VkGraphicsPipelineCreateInfo pi = {.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .stageCount = 2, .pStages = st,
        .pVertexInputState = &vi, .pInputAssemblyState = &ia, .pViewportState = &vp, .pRasterizationState = &rs, .pMultisampleState = &ms,
        .pDepthStencilState = &ds, .pColorBlendState = &cb, .pDynamicState = &di, .layout = g->layout, .renderPass = pass};
    VkPipeline p;
    VK(vkCreateGraphicsPipelines(g->dev, VK_NULL_HANDLE, 1, &pi, NULL, &p));
    vkDestroyShaderModule(g->dev, m[0], NULL);
    vkDestroyShaderModule(g->dev, m[1], NULL);
    return p;
}
