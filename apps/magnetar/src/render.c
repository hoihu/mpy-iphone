#include "render.h"
#include <time.h>
#include <vulkan/vulkan.h>
#include "spv.h"
#ifdef DRY                      // tests/a8.sh: a GPU that takes no work
#define vkQueueSubmit(a, b, c, d) VK_SUCCESS
#define vkWaitForFences(a, b, c, d, e) VK_SUCCESS
#define vkResetFences(a, b, c) VK_SUCCESS
#endif

#define CHK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { fprintf(stderr, "vulkan: %s: %d (%s:%d)\n", #x, r_, __FILE__, __LINE__); exit(3); } } while (0)
#define FRAMES 2
#define MAXTEX 150
#define MAXBUF 160
#define MAXSET 330
#define DYNV 60000
#define DYNI 400000
#define DYNUI 16000

static VkInstance inst;
static VkPhysicalDevice phys;
static VkPhysicalDeviceProperties props;
static VkPhysicalDeviceMemoryProperties memp;
static VkDevice dev;
static VkQueue queue;
static uint32_t qfam;
static VkCommandPool pool;
static VkDescriptorPool dpool;
static VkDescriptorSetLayout dsl;
static VkPipelineLayout pl;
static VkPipeline pipe[P_N];
static VkRenderPass rp_main, rp_small, rp_out;
static VkSampler samp_rep, samp_clamp;
static int OW, OH, MW, MH, GW, GH, TURN;                    // output, picture, glow
static int VW, VH;                                          // the part of the picture drawn: fewer pixels when time is short
static float vscale = 1, frame_ms = 25, target_ms;
static double last_done;
static int direct;                                          // the CPU reads what the GPU drew, no copy between
int r_tris, r_calls;

typedef struct { VkImage img; VkDeviceMemory mem; VkImageView view; int w, h, levels, repeat, used; char name[32]; } Tex;
static Tex tex[MAXTEX];
typedef struct { VkDescriptorSet s[FRAMES]; int used; } Set;
static Set set_[MAXSET];
typedef struct { VkBuffer b; VkDeviceMemory mem; void *map; size_t size; } Buf;
static Buf vb[MAXBUF];

typedef struct { VkImage img; VkDeviceMemory mem; VkImageView view; VkFramebuffer fb; } Target;
static Target t_main, t_depth, t_glow[2], t_out[FRAMES];
static int x_main, x_glow[2];                               // the same as textures
static int s_main, s_glow[2], s_post;

typedef struct {
    VkCommandBuffer cb;
    VkFence fence;
    int busy;
    Buf ubo, v, i, ui, out;
    int nv, nui;
    uint32_t ni;
    const uint8_t *px; int pitch;                           // the finished picture
} Fr;
static Fr fr[FRAMES];
static int cur, done = -1;
static struct { int set, first, n; } uib[256];
static int nuib;

static int memtype(uint32_t bits, VkMemoryPropertyFlags want, VkMemoryPropertyFlags like) {
    for (int pass = 0; pass < 2; pass++) for (uint32_t i = 0; i < memp.memoryTypeCount; i++) {
        VkMemoryPropertyFlags f = memp.memoryTypes[i].propertyFlags, w = pass ? want : want | like;
        if ((bits >> i & 1) && (f & w) == w) return (int)i;
    }
    fprintf(stderr, "vulkan: no memory of that kind\n");
    exit(3);
}

static Buf mkbuf(size_t size, VkBufferUsageFlags usage, VkMemoryPropertyFlags like) {
    Buf b = {.size = size};
    VkBufferCreateInfo ci = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size, .usage = usage};
    CHK(vkCreateBuffer(dev, &ci, NULL, &b.b));
    VkMemoryRequirements q;
    vkGetBufferMemoryRequirements(dev, b.b, &q);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = q.size,
        .memoryTypeIndex = memtype(q.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, like)};
    CHK(vkAllocateMemory(dev, &ai, NULL, &b.mem));
    CHK(vkBindBufferMemory(dev, b.b, b.mem, 0));
    CHK(vkMapMemory(dev, b.mem, 0, VK_WHOLE_SIZE, 0, &b.map));
    return b;
}
static void rmbuf(Buf *b) { if (b->b) { vkDestroyBuffer(dev, b->b, NULL); vkFreeMemory(dev, b->mem, NULL); } memset(b, 0, sizeof *b); }

static VkImage mkimg_(int w, int h, int levels, VkFormat f, VkImageUsageFlags usage, VkDeviceMemory *mem, int linear) {
    VkImage im;
    VkImageCreateInfo ci = {VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D, .format = f, .extent = {w, h, 1}, .mipLevels = levels,
        .arrayLayers = 1, .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = linear ? VK_IMAGE_TILING_LINEAR : VK_IMAGE_TILING_OPTIMAL, .usage = usage};
    CHK(vkCreateImage(dev, &ci, NULL, &im));
    VkMemoryRequirements q;
    vkGetImageMemoryRequirements(dev, im, &q);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = q.size, 
        .memoryTypeIndex = linear ? memtype(q.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, VK_MEMORY_PROPERTY_HOST_CACHED_BIT)
            : memtype(q.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, 0)};
    CHK(vkAllocateMemory(dev, &ai, NULL, mem));
    CHK(vkBindImageMemory(dev, im, *mem, 0));
    return im;
}
static VkImage mkimg(int w, int h, int levels, VkFormat f, VkImageUsageFlags usage, VkDeviceMemory *mem) { return mkimg_(w, h, levels, f, usage, mem, 0); }
static VkImageView mkview(VkImage im, VkFormat f, VkImageAspectFlags a, int levels) {
    VkImageView v;
    VkImageViewCreateInfo ci = {VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = im, .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = f, .subresourceRange = {a, 0, levels, 0, 1}};
    CHK(vkCreateImageView(dev, &ci, NULL, &v));
    return v;
}

static VkCommandBuffer once(void) {
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1};
    VkCommandBuffer cb;
    CHK(vkAllocateCommandBuffers(dev, &ai, &cb));
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    CHK(vkBeginCommandBuffer(cb, &bi));
    return cb;
}
static void once_end(VkCommandBuffer cb) {
    CHK(vkEndCommandBuffer(cb));
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    CHK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));
    CHK(vkQueueWaitIdle(queue));
    vkFreeCommandBuffers(dev, pool, 1, &cb);
}
static void barrier(VkCommandBuffer cb, VkImage im, int levels, VkImageLayout a, VkImageLayout b, VkPipelineStageFlags sa, VkPipelineStageFlags sb, VkAccessFlags aa, VkAccessFlags ab) {
    VkImageMemoryBarrier m = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER, .srcAccessMask = aa, .dstAccessMask = ab, .oldLayout = a, .newLayout = b,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .image = im, .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, levels, 0, 1}};
    vkCmdPipelineBarrier(cb, sa, sb, 0, 0, NULL, 0, NULL, 1, &m);
}

// ---------------------------------------------------------------- textures

int r_tex_new(int w, int h, int levels, const void *rgba, int repeat) {
    int t = 0;
    while (t < MAXTEX && tex[t].used) t++;
    if (t == MAXTEX) { fprintf(stderr, "too many textures\n"); exit(3); }
    Tex *x = &tex[t];
    *x = (Tex){.w = w, .h = h, .levels = levels, .repeat = repeat, .used = 1};
    x->img = mkimg(w, h, levels, VK_FORMAT_R8G8B8A8_UNORM, VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT, &x->mem);
    size_t size = 0;
    for (int l = 0; l < levels; l++) size += (size_t)maxi(1, w >> l) * maxi(1, h >> l) * 4;
    Buf s = mkbuf(size, VK_BUFFER_USAGE_TRANSFER_SRC_BIT, 0);
    memcpy(s.map, rgba, size);
    VkCommandBuffer cb = once();
    barrier(cb, x->img, levels, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 0, VK_ACCESS_TRANSFER_WRITE_BIT);
    size_t off = 0;
    for (int l = 0; l < levels; l++) {
        int a = maxi(1, w >> l), b = maxi(1, h >> l);
        VkBufferImageCopy c = {.bufferOffset = off, .imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, l, 0, 1}, .imageExtent = {a, b, 1}};
        vkCmdCopyBufferToImage(cb, s.b, x->img, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &c);
        off += (size_t)a * b * 4;
    }
    barrier(cb, x->img, levels, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT);
    once_end(cb);
    rmbuf(&s);
    x->view = mkview(x->img, VK_FORMAT_R8G8B8A8_UNORM, VK_IMAGE_ASPECT_COLOR_BIT, levels);
    return t;
}

int r_tex(const char *name) {
    for (int i = 0; i < MAXTEX; i++) if (tex[i].used && !strcmp(tex[i].name, name)) return i;
    int w, h, l;
    const void *p = pak_find(name, &w, &h, &l, NULL);
    if (!p) return -1;
    size_t q = strlen(name);
    int t = r_tex_new(w, h, l, p, q > 2 && name[q - 2] == '_' && (name[q - 1] == 'c' || name[q - 1] == 'n'));      // surfaces repeat, pictures do not
    snprintf(tex[t].name, sizeof tex[t].name, "%s", name);
    return t;
}

void r_tex_free(int t) {
    if (t < 0 || !tex[t].used) return;
    vkDeviceWaitIdle(dev);
    vkDestroyImageView(dev, tex[t].view, NULL);
    vkDestroyImage(dev, tex[t].img, NULL);
    vkFreeMemory(dev, tex[t].mem, NULL);
    memset(&tex[t], 0, sizeof tex[t]);
}

int r_set(int a, int b, int c, int d) {
    int s = 0, t[4] = {a, b, c, d};
    while (s < MAXSET && set_[s].used) s++;
    if (s == MAXSET) { fprintf(stderr, "too many sets\n"); exit(3); }
    set_[s].used = 1;
    for (int f = 0; f < FRAMES; f++) {
        if (!set_[s].s[f]) {
            VkDescriptorSetAllocateInfo ai = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = dpool, .descriptorSetCount = 1, .pSetLayouts = &dsl};
            CHK(vkAllocateDescriptorSets(dev, &ai, &set_[s].s[f]));
        }
        VkDescriptorBufferInfo bi = {fr[f].ubo.b, 0, sizeof(Frame)};
        VkWriteDescriptorSet w[5] = {{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = set_[s].s[f], .dstBinding = 0, .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .pBufferInfo = &bi}};
        VkDescriptorImageInfo ii[4];
        for (int i = 0; i < 4; i++) {
            int q = t[i] >= 0 ? t[i] : t[0];                // every binding holds something
            ii[i] = (VkDescriptorImageInfo){tex[q].repeat ? samp_rep : samp_clamp, tex[q].view, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
            w[i + 1] = (VkWriteDescriptorSet){VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = set_[s].s[f], .dstBinding = i + 1, .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &ii[i]};
        }
        vkUpdateDescriptorSets(dev, 5, w, 0, NULL);
    }
    return s;
}
void r_set_free(int s) { if (s >= 0) { vkDeviceWaitIdle(dev); set_[s].used = 0; } }

int r_vbuf(const void *data, size_t size) {
    int i = 0;
    while (i < MAXBUF && vb[i].b) i++;
    if (i == MAXBUF) { fprintf(stderr, "too many buffers\n"); exit(3); }
    vb[i] = mkbuf(size, VK_BUFFER_USAGE_VERTEX_BUFFER_BIT | VK_BUFFER_USAGE_INDEX_BUFFER_BIT, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    memcpy(vb[i].map, data, size);
    return i;
}
void r_vbuf_free(int b) { if (b >= 0 && vb[b].b) { vkDeviceWaitIdle(dev); rmbuf(&vb[b]); } }

// ---------------------------------------------------------------- set-up

static VkRenderPass mkpass(VkFormat f, int depth, VkImageLayout final) {
    VkAttachmentDescription a[2] = {
        {.format = f, .samples = 1, .loadOp = depth ? VK_ATTACHMENT_LOAD_OP_CLEAR : VK_ATTACHMENT_LOAD_OP_DONT_CARE, .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
         .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE, .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED, .finalLayout = final},
        {.format = VK_FORMAT_D32_SFLOAT, .samples = 1, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR, .storeOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
         .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE, .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED, .finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL}};
    VkAttachmentReference c = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL}, d = {1, VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
    VkSubpassDescription s = {.colorAttachmentCount = 1, .pColorAttachments = &c, .pDepthStencilAttachment = depth ? &d : NULL};
    VkSubpassDependency dep[2] = {
        {VK_SUBPASS_EXTERNAL, 0, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
         VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT | VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT,
         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT | VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_READ_BIT | VK_ACCESS_SHADER_READ_BIT, 0},
        {0, VK_SUBPASS_EXTERNAL, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT | VK_PIPELINE_STAGE_TRANSFER_BIT,
         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_TRANSFER_READ_BIT, 0}};
    VkRenderPassCreateInfo ci = {VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO, .attachmentCount = depth ? 2 : 1, .pAttachments = a, .subpassCount = 1, .pSubpasses = &s, .dependencyCount = 2, .pDependencies = dep};
    VkRenderPass r;
    CHK(vkCreateRenderPass(dev, &ci, NULL, &r));
    return r;
}

static Target mktarget(int w, int h, VkFormat f, VkImageUsageFlags u, VkRenderPass rp, VkImageView depth, int linear) {
    Target t = {0};
    int d = f == VK_FORMAT_D32_SFLOAT;
    t.img = mkimg_(w, h, 1, f, u, &t.mem, linear);
    t.view = mkview(t.img, f, d ? VK_IMAGE_ASPECT_DEPTH_BIT : VK_IMAGE_ASPECT_COLOR_BIT, 1);
    if (rp) {
        VkImageView v[2] = {t.view, depth};
        VkFramebufferCreateInfo ci = {VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = rp, .attachmentCount = depth ? 2 : 1, .pAttachments = v, .width = w, .height = h, .layers = 1};
        CHK(vkCreateFramebuffer(dev, &ci, NULL, &t.fb));
    }
    return t;
}
static int as_tex(const Target *t, int w, int h) {
    int i = 0;
    while (tex[i].used) i++;
    tex[i] = (Tex){.img = t->img, .view = t->view, .w = w, .h = h, .levels = 1, .used = 1};
    return i;
}

static VkShaderModule mod(const uint32_t *code, size_t size) {
    VkShaderModuleCreateInfo ci = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = size, .pCode = code};
    VkShaderModule m;
    CHK(vkCreateShaderModule(dev, &ci, NULL, &m));
    return m;
}

enum { B_NONE, B_PREMUL };
#define SPV(x) x, sizeof x
static void mkpipe(int id, const uint32_t *vs, size_t vn, const uint32_t *fs, size_t fn, int layout, int blend, int ztest, int zwrite, int cull, VkRenderPass rp) {
    VkPipelineShaderStageCreateInfo st[2] = {
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = mod(vs, vn), .pName = "main"},
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = mod(fs, fn), .pName = "main"}};
    VkVertexInputBindingDescription b = {0, layout == 2 ? sizeof(UiVtx) : sizeof(Vtx), VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription a[6] = {{0, 0, VK_FORMAT_R32G32B32_SFLOAT, 0}, {1, 0, VK_FORMAT_R8G8B8A8_SNORM, 12}, {2, 0, VK_FORMAT_R8G8B8A8_SNORM, 16},
        {3, 0, VK_FORMAT_R32G32_SFLOAT, 20}, {4, 0, VK_FORMAT_R32G32_SFLOAT, 28}, {5, 0, VK_FORMAT_R8G8B8A8_UNORM, 36}};
    VkVertexInputAttributeDescription u[3] = {{0, 0, VK_FORMAT_R32G32_SFLOAT, 0}, {1, 0, VK_FORMAT_R32G32_SFLOAT, 8}, {2, 0, VK_FORMAT_R8G8B8A8_UNORM, 16}};
    VkPipelineVertexInputStateCreateInfo vi = {VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO, .vertexBindingDescriptionCount = layout ? 1 : 0, .pVertexBindingDescriptions = &b,
        .vertexAttributeDescriptionCount = layout == 1 ? 6 : layout == 2 ? 3 : 0, .pVertexAttributeDescriptions = layout == 2 ? u : a};
    VkPipelineInputAssemblyStateCreateInfo ia = {VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO, .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkPipelineViewportStateCreateInfo vp = {VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1, .scissorCount = 1};
    VkPipelineRasterizationStateCreateInfo rs = {VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO, .polygonMode = VK_POLYGON_MODE_FILL,
        .cullMode = cull == 0 ? VK_CULL_MODE_NONE : cull == 1 ? VK_CULL_MODE_BACK_BIT : VK_CULL_MODE_FRONT_BIT, .frontFace = VK_FRONT_FACE_COUNTER_CLOCKWISE, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo ms = {VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO, .rasterizationSamples = 1};
    VkPipelineDepthStencilStateCreateInfo ds = {VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO, .depthTestEnable = ztest, .depthWriteEnable = zwrite, .depthCompareOp = VK_COMPARE_OP_LESS_OR_EQUAL};
    VkPipelineColorBlendAttachmentState ba = {.blendEnable = blend != B_NONE, .srcColorBlendFactor = VK_BLEND_FACTOR_ONE, .dstColorBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA, .colorBlendOp = VK_BLEND_OP_ADD,
        .srcAlphaBlendFactor = VK_BLEND_FACTOR_ONE, .dstAlphaBlendFactor = VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA, .alphaBlendOp = VK_BLEND_OP_ADD, .colorWriteMask = 15};
    VkPipelineColorBlendStateCreateInfo cb = {VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO, .attachmentCount = 1, .pAttachments = &ba};
    VkDynamicState dn[2] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
    VkPipelineDynamicStateCreateInfo dy = {VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO, .dynamicStateCount = 2, .pDynamicStates = dn};
    VkGraphicsPipelineCreateInfo ci = {VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .stageCount = 2, .pStages = st, .pVertexInputState = &vi, .pInputAssemblyState = &ia, .pViewportState = &vp,
        .pRasterizationState = &rs, .pMultisampleState = &ms, .pDepthStencilState = &ds, .pColorBlendState = &cb, .pDynamicState = &dy, .layout = pl, .renderPass = rp};
    CHK(vkCreateGraphicsPipelines(dev, VK_NULL_HANDLE, 1, &ci, NULL, &pipe[id]));
    vkDestroyShaderModule(dev, st[0].module, NULL);
    vkDestroyShaderModule(dev, st[1].module, NULL);
}

void r_turn(int t) { TURN = t; }
const char *r_device(void) { return props.deviceName; }

int r_init(int ow, int oh, int turns, float scale) {
    OW = ow; OH = oh; TURN = turns;
    int lw = turns & 1 ? oh : ow, lh = turns & 1 ? ow : oh;
    MW = ((int)(lw * scale) + 1) & ~1; MH = ((int)(lh * scale) + 1) & ~1;
    GW = (lw + 7) / 8; GH = (lh + 7) / 8;
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO, .pApplicationName = "magnetar", .apiVersion = VK_API_VERSION_1_1};
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    if (vkCreateInstance(&ici, NULL, &inst) != VK_SUCCESS) { fprintf(stderr, "vulkan: no driver\n"); return -1; }
    uint32_t n = 8;
    VkPhysicalDevice pd[8];
    if (vkEnumeratePhysicalDevices(inst, &n, pd) < 0 || n == 0) { fprintf(stderr, "vulkan: no GPU\n"); return -1; }
    phys = pd[0];
    vkGetPhysicalDeviceProperties(phys, &props);
    vkGetPhysicalDeviceMemoryProperties(phys, &memp);
    VkQueueFamilyProperties qf[8];
    n = 8;
    vkGetPhysicalDeviceQueueFamilyProperties(phys, &n, qf);
    for (qfam = 0; qfam < n; qfam++) if (qf[qfam].queueFlags & VK_QUEUE_GRAPHICS_BIT) break;
    float pr = 1;
    VkDeviceQueueCreateInfo qi = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueFamilyIndex = qfam, .queueCount = 1, .pQueuePriorities = &pr};
    VkExtensionProperties ex[300];
    uint32_t ne = 300;
    vkEnumerateDeviceExtensionProperties(phys, NULL, &ne, ex);
    const char *want[4]; int nw = 0;
    for (uint32_t i = 0; i < ne; i++) if (!strcmp(ex[i].extensionName, "VK_KHR_portability_subset")) want[nw++] = "VK_KHR_portability_subset";
    VkDeviceCreateInfo di = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &qi, .enabledExtensionCount = nw, .ppEnabledExtensionNames = want};
    CHK(vkCreateDevice(phys, &di, NULL, &dev));
    vkGetDeviceQueue(dev, qfam, 0, &queue);
    VkCommandPoolCreateInfo pi = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, .queueFamilyIndex = qfam};
    CHK(vkCreateCommandPool(dev, &pi, NULL, &pool));
    VkSamplerCreateInfo si = {VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO, .magFilter = VK_FILTER_LINEAR, .minFilter = VK_FILTER_LINEAR, .mipmapMode = VK_SAMPLER_MIPMAP_MODE_LINEAR,
        .addressModeU = VK_SAMPLER_ADDRESS_MODE_REPEAT, .addressModeV = VK_SAMPLER_ADDRESS_MODE_REPEAT, .addressModeW = VK_SAMPLER_ADDRESS_MODE_REPEAT, .maxLod = 16};
    CHK(vkCreateSampler(dev, &si, NULL, &samp_rep));
    si.addressModeU = si.addressModeV = si.addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;
    CHK(vkCreateSampler(dev, &si, NULL, &samp_clamp));

    VkDescriptorSetLayoutBinding lb[5] = {{0, VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, NULL}};
    for (int i = 1; i < 5; i++) lb[i] = (VkDescriptorSetLayoutBinding){i, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL};
    VkDescriptorSetLayoutCreateInfo li = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 5, .pBindings = lb};
    CHK(vkCreateDescriptorSetLayout(dev, &li, NULL, &dsl));
    VkPushConstantRange pc = {VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, 128};
    VkPipelineLayoutCreateInfo pli = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dsl, .pushConstantRangeCount = 1, .pPushConstantRanges = &pc};
    CHK(vkCreatePipelineLayout(dev, &pli, NULL, &pl));
    VkDescriptorPoolSize ps[2] = {{VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, MAXSET * FRAMES}, {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, MAXSET * FRAMES * 4}};
    VkDescriptorPoolCreateInfo dp = {VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = MAXSET * FRAMES, .poolSizeCount = 2, .pPoolSizes = ps};
    CHK(vkCreateDescriptorPool(dev, &dp, NULL, &dpool));

    VkFormat cf = VK_FORMAT_B8G8R8A8_UNORM;
    rp_main = mkpass(cf, 1, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    rp_small = mkpass(cf, 0, VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    VkFormatProperties fp;
    vkGetPhysicalDeviceFormatProperties(phys, cf, &fp);
    direct = (fp.linearTilingFeatures & VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT) && strstr(props.deviceName, "PowerVR");
    rp_out = mkpass(cf, 0, direct ? VK_IMAGE_LAYOUT_GENERAL : VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
    VkImageUsageFlags cu = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
    t_depth = mktarget(MW, MH, VK_FORMAT_D32_SFLOAT, VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT, VK_NULL_HANDLE, VK_NULL_HANDLE, 0);
    t_main = mktarget(MW, MH, cf, cu, rp_main, t_depth.view, 0);
    for (int i = 0; i < 2; i++) t_glow[i] = mktarget(GW, GH, cf, cu, rp_small, VK_NULL_HANDLE, 0);
    for (int i = 0; i < FRAMES; i++) {
        t_out[i] = mktarget(OW, OH, cf, VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | (direct ? 0 : VK_IMAGE_USAGE_TRANSFER_SRC_BIT), rp_out, VK_NULL_HANDLE, direct);
        Fr *f = &fr[i];
        f->ubo = mkbuf(sizeof(Frame), VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT, 0);
        f->v = mkbuf(DYNV * sizeof(Vtx), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, 0);
        f->i = mkbuf(DYNI * 4, VK_BUFFER_USAGE_INDEX_BUFFER_BIT, 0);
        f->ui = mkbuf(DYNUI * sizeof(UiVtx) + DYNUI / 4 * 6 * 4, VK_BUFFER_USAGE_VERTEX_BUFFER_BIT | VK_BUFFER_USAGE_INDEX_BUFFER_BIT, 0);
        uint32_t *q = (uint32_t *)((UiVtx *)f->ui.map + DYNUI);
        for (uint32_t k = 0; k < DYNUI / 4; k++) { uint32_t b = k * 4; uint32_t e[6] = {b, b + 1, b + 2, b, b + 2, b + 3}; memcpy(q + k * 6, e, 24); }
        if (direct) {
            VkImageSubresource sr = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0};
            VkSubresourceLayout at;
            void *map;
            vkGetImageSubresourceLayout(dev, t_out[i].img, &sr, &at);
            CHK(vkMapMemory(dev, t_out[i].mem, 0, VK_WHOLE_SIZE, 0, &map));
            f->px = (uint8_t *)map + at.offset; f->pitch = (int)at.rowPitch;
        } else {
            f->out = mkbuf((size_t)OW * OH * 4, VK_BUFFER_USAGE_TRANSFER_DST_BIT, VK_MEMORY_PROPERTY_HOST_CACHED_BIT);
            f->px = f->out.map; f->pitch = OW * 4;
        }
        VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1};
        CHK(vkAllocateCommandBuffers(dev, &ai, &f->cb));
        VkFenceCreateInfo fi = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
        CHK(vkCreateFence(dev, &fi, NULL, &f->fence));
    }
    x_main = as_tex(&t_main, MW, MH);
    for (int i = 0; i < 2; i++) x_glow[i] = as_tex(&t_glow[i], GW, GH);
    s_main = r_set(x_main, -1, -1, -1);
    for (int i = 0; i < 2; i++) s_glow[i] = r_set(x_glow[i], -1, -1, -1);
    s_post = r_set(x_main, x_glow[0], -1, -1);

    mkpipe(P_WORLD, SPV(spv_world_vert), SPV(spv_world_frag0), 1, B_NONE, 1, 1, 1, rp_main); mkpipe(P_WORLD1, SPV(spv_world_vert), SPV(spv_world_frag1), 1, B_NONE, 1, 1, 1, rp_main); mkpipe(P_WORLD2, SPV(spv_world_vert), SPV(spv_world_frag2), 1, B_NONE, 1, 1, 1, rp_main);
    mkpipe(P_PROP, SPV(spv_prop_vert), SPV(spv_prop_frag0), 1, B_NONE, 1, 1, 1, rp_main); mkpipe(P_PROP1, SPV(spv_prop_vert), SPV(spv_prop_frag1), 1, B_NONE, 1, 1, 1, rp_main); mkpipe(P_PROP2, SPV(spv_prop_vert), SPV(spv_prop_frag2), 1, B_NONE, 1, 1, 1, rp_main);
    mkpipe(P_GLOW, SPV(spv_plain_vert), SPV(spv_glow_frag), 1, B_NONE, 1, 1, 1, rp_main);
    mkpipe(P_GLASS, SPV(spv_plain_vert), SPV(spv_glass_frag), 1, B_NONE, 1, 1, 0, rp_main);
    mkpipe(P_CORE, SPV(spv_prop_vert), SPV(spv_core_frag), 1, B_NONE, 1, 1, 1, rp_main);
    mkpipe(P_SPRITE, SPV(spv_sprite_vert), SPV(spv_sprite_frag), 1, B_PREMUL, 1, 0, 0, rp_main);
    mkpipe(P_DOWN, SPV(spv_full_vert), SPV(spv_down_frag), 0, B_NONE, 0, 0, 0, rp_small);
    mkpipe(P_BLUR, SPV(spv_full_vert), SPV(spv_blur_frag), 0, B_NONE, 0, 0, 0, rp_small);
    mkpipe(P_POST, SPV(spv_full_vert), SPV(spv_post_frag), 0, B_NONE, 0, 0, 0, rp_out);
    mkpipe(P_POSTW, SPV(spv_full_vert), SPV(spv_post_frag_w), 0, B_NONE, 0, 0, 0, rp_out);
    mkpipe(P_UI, SPV(spv_ui_vert), SPV(spv_ui_frag), 2, B_PREMUL, 0, 0, 0, rp_out);
    return 0;
}

// ---------------------------------------------------------------- a frame

static void view(VkCommandBuffer cb, int w, int h) {
    VkViewport v = {0, 0, w, h, 0, 1};
    VkRect2D s = {{0, 0}, {w, h}};
    vkCmdSetViewport(cb, 0, 1, &v);
    vkCmdSetScissor(cb, 0, 1, &s);
}
static void pass(VkCommandBuffer cb, VkRenderPass rp, VkFramebuffer fb, int w, int h) {
    VkClearValue c[2] = {{.color = {{0, 0, 0, 1}}}, {.depthStencil = {1, 0}}};
    VkRenderPassBeginInfo bi = {VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, .renderPass = rp, .framebuffer = fb, .renderArea = {{0, 0}, {w, h}}, .clearValueCount = 2, .pClearValues = c};
    vkCmdBeginRenderPass(cb, &bi, VK_SUBPASS_CONTENTS_INLINE);
    view(cb, w, h);
}

static int b_pipe, b_set, b_vb, b_ib;

static double ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec * 1e-6; }
void r_target(float t) { target_ms = t; }
float r_scale(void) { return vscale; }

static void waitfr(int i) {
    Fr *f = &fr[i];
    if (!f->busy) return;
    double t0 = ms();
    CHK(vkWaitForFences(dev, 1, &f->fence, VK_TRUE, 5000000000ull));
    CHK(vkResetFences(dev, 1, &f->fence));
    f->busy = 0;
    done = i;
    // how long the GPU took: only if it kept us waiting was it busy all the time
    double t1 = ms();
    float took = clampf((float)(t1 - last_done) - (t1 - t0 < 1 ? 1.5f : 0), 0, 100);
    last_done = t1;
    frame_ms += (took - frame_ms) * .2f;
}

void r_begin(const Frame *q) {
    waitfr(cur);
    Fr *f = &fr[cur];
    memcpy(f->ubo.map, q, sizeof *q);
    f->nv = f->nui = 0; f->ni = 0; nuib = 0;
    r_tris = r_calls = 0;
    if (target_ms > 0) {
        if (frame_ms > target_ms * 1.03f) vscale -= clampf((frame_ms / target_ms - 1) * .10f, .004f, .04f);
        else if (frame_ms < target_ms * .93f) vscale += .005f;
        vscale = clampf(vscale, .60f, 1);
    }
    VW = mini(MW, (int)(MW * vscale / 8 + .5f) * 8); VH = mini(MH, (int)(MH * vscale / 8 + .5f) * 8);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    CHK(vkBeginCommandBuffer(f->cb, &bi));
    pass(f->cb, rp_main, t_main.fb, VW, VH);
    b_pipe = b_set = b_vb = b_ib = -2;
}
void r_pipe(int p) { if (p != b_pipe) { vkCmdBindPipeline(fr[cur].cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipe[p]); b_pipe = p; } }
void r_bind(int s) { if (s != b_set) { vkCmdBindDescriptorSets(fr[cur].cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pl, 0, 1, &set_[s].s[cur], 0, NULL); b_set = s; } }
void r_pushn(const void *p, int n) { vkCmdPushConstants(fr[cur].cb, pl, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, n, p); }
void r_push(const Push *p) { vkCmdPushConstants(fr[cur].cb, pl, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, sizeof *p, p); }

void r_draw(int v, int ib, uint32_t first, uint32_t count, int voff) {
    if (!count) return;
    Fr *f = &fr[cur];
    VkDeviceSize z = 0;
    if (v != b_vb) { vkCmdBindVertexBuffers(f->cb, 0, 1, v < 0 ? &f->v.b : &vb[v].b, &z); b_vb = v; }
    if (ib != b_ib) { vkCmdBindIndexBuffer(f->cb, ib < 0 ? f->i.b : vb[ib].b, 0, VK_INDEX_TYPE_UINT32); b_ib = ib; }
    vkCmdDrawIndexed(f->cb, count, 1, first, voff, 0);
    r_tris += count / 3; r_calls++;
}

Vtx *r_dynv(int n, int *first) {
    Fr *f = &fr[cur];
    if (f->nv + n > DYNV) return NULL;
    *first = f->nv;
    f->nv += n;
    return (Vtx *)f->v.map + *first;
}
uint32_t *r_dyni(int n, uint32_t *first) {
    Fr *f = &fr[cur];
    if (f->ni + n > DYNI) return NULL;
    *first = f->ni;
    f->ni += n;
    return (uint32_t *)f->i.map + *first;
}
UiVtx *r_ui(int quads, int s) {
    Fr *f = &fr[cur];
    if (f->nui + quads * 4 > DYNUI) return NULL;
    if (!nuib || uib[nuib - 1].set != s) { if (nuib == 256) return NULL; uib[nuib].set = s; uib[nuib].first = f->nui / 4; uib[nuib++].n = 0; }
    uib[nuib - 1].n += quads;
    UiVtx *v = (UiVtx *)f->ui.map + f->nui;
    f->nui += quads * 4;
    return v;
}

static void full(VkCommandBuffer cb, int p, int s, float a, float b, float c, float d, const float *more) {
    float k[24] = {a, b, c, d};
    if (more) memcpy(k + 4, more, 80);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipe[p]);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pl, 0, 1, &set_[s].s[cur], 0, NULL);
    vkCmdPushConstants(cb, pl, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, more ? 96 : 16, k);
    vkCmdDraw(cb, 3, 1, 0, 0);
}

void r_end(const Post *p) {
    Fr *f = &fr[cur];
    VkCommandBuffer cb = f->cb;
    vkCmdEndRenderPass(cb);
    float kx = (float)VW / MW, ky = (float)VH / MH;
    pass(cb, rp_small, t_glow[1].fb, GW, GH);
    full(cb, P_DOWN, s_main, 1.0f / MW, 1.0f / MH, kx, ky, NULL);
    vkCmdEndRenderPass(cb);
    pass(cb, rp_small, t_glow[0].fb, GW, GH);
    full(cb, P_BLUR, s_glow[1], 1.0f / GW, 1.0f / GH, 0, 0, NULL);
    vkCmdEndRenderPass(cb);
    pass(cb, rp_out, t_out[cur].fb, OW, OH);
    float fx[20] = {p->hurt, p->flash, p->fade, p->glow, kx, ky, .5f / MW, .5f / MH};
    memcpy(fx + 8, p->wave, 32); memcpy(fx + 16, p->more, 16);
    full(cb, p->wave[0][3] > 0 || p->wave[1][3] > 0 || p->more[1] > 0 || p->more[0] > .01f || p->hurt > .01f || p->flash > .005f || p->fade > .002f ? P_POSTW : P_POST, s_post, 1.0f / MW, 1.0f / MH, (float)TURN, p->time, fx);
    if (nuib) {
        VkDeviceSize z = 0;
        float k[4] = {TURN & 1 ? OH : OW, TURN & 1 ? OW : OH, (float)TURN, 0};
        vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipe[P_UI]);
        vkCmdPushConstants(cb, pl, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, 16, k);
        vkCmdBindVertexBuffers(cb, 0, 1, &f->ui.b, &z);
        vkCmdBindIndexBuffer(cb, f->ui.b, DYNUI * sizeof(UiVtx), VK_INDEX_TYPE_UINT32);
        for (int i = 0; i < nuib; i++) {
            vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pl, 0, 1, &set_[uib[i].set].s[cur], 0, NULL);
            vkCmdDrawIndexed(cb, uib[i].n * 6, 1, uib[i].first * 6, 0, 0);
        }
    }
    vkCmdEndRenderPass(cb);
    if (!direct) {
    VkBufferImageCopy c = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = {OW, OH, 1}};
    vkCmdCopyImageToBuffer(cb, t_out[cur].img, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, f->out.b, 1, &c);
    VkMemoryBarrier mb = {VK_STRUCTURE_TYPE_MEMORY_BARRIER, .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT};
    vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &mb, 0, NULL, 0, NULL);
    }
    CHK(vkEndCommandBuffer(cb));
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    CHK(vkQueueSubmit(queue, 1, &si, f->fence));
    f->busy = 1;
    cur = (cur + 1) % FRAMES;
}

const uint8_t *r_pixels(int *stride) {
    waitfr(cur);                                            // the one before the newest
    if (done < 0) return NULL;
    *stride = fr[done].pitch;
    return fr[done].px;
}
void r_finish(void) {
    waitfr(cur);
    waitfr((cur + FRAMES - 1) % FRAMES);
}
