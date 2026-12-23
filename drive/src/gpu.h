// A small layer over Vulkan: what this renderer needs of it, no more.
#pragma once
#include <vulkan/vulkan.h>

#include "world.h"

#define FRAMES 2

typedef struct { VkBuffer b; VkDeviceMemory m; void *p; VkDeviceSize size; } Buf;
typedef struct { VkImage i; VkDeviceMemory m; VkImageView v; int w, h; VkFormat f; } Img;
typedef struct { Img img; VkFramebuffer fb; } Target;

typedef struct {
    VkInstance inst;
    VkPhysicalDevice phy;
    VkDevice dev;
    VkQueue q;
    VkCommandPool pool;
    VkPhysicalDeviceMemoryProperties mem;
    VkSampler wrap, clamp, points;
    VkDescriptorSetLayout set_frame, set_tex;
    VkPipelineLayout layout;
    VkDescriptorPool dpool;
    char name[64];
} Gpu;

#define VK(x) vk_check((x), #x, __LINE__)
void vk_check(VkResult r, const char *what, int line);

void gpu_open(Gpu *g);
Buf gpu_buffer(Gpu *g, VkDeviceSize size, VkBufferUsageFlags use, const void *data);
Img gpu_image(Gpu *g, int w, int h, int mips, VkFormat f, VkImageUsageFlags use, VkImageTiling tiling);
Img gpu_texture(Gpu *g, World *w, const char *name);
VkDescriptorSet gpu_textures(Gpu *g, int n, const Img **t, const VkSampler *s);
VkPipeline gpu_pipeline(Gpu *g, VkRenderPass pass, const uint32_t *vs, size_t vn, const uint32_t *fs, size_t fn,
    int stride, int n_attr, const VkVertexInputAttributeDescription *attr, int depth, int blend);
enum { DEPTH_NONE, DEPTH_WRITE, DEPTH_TEST };
enum { OPAQUE, ALPHA, MULTIPLY, ADD };
