// i2c: minimal Linux /dev/i2c-* C module for MicroPython unix port.
// Implements the standard MicroPython machine.I2C API via I2C_RDWR ioctl.
//
//   import i2c
//   bus = i2c.I2C(1)                     # /dev/i2c-1
//   bus.scan()                           # -> list of 7-bit addresses
//   bus.readfrom(addr, n)                # -> bytes
//   bus.writeto(addr, buf)               # -> None
//   bus.readfrom_mem(addr, reg, n)       # -> bytes (repeated start)
//   bus.writeto_mem(addr, reg, buf)      # -> None
//   bus.close()

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/i2c.h>
#include <linux/i2c-dev.h>

#include "py/runtime.h"
#include "py/mperrno.h"

typedef struct _i2c_bus_t {
    mp_obj_base_t base;
    int fd;
    int id;
} i2c_bus_t;

static const mp_obj_type_t i2c_bus_type;

static i2c_bus_t *get_bus(mp_obj_t self_in) {
    i2c_bus_t *b = MP_OBJ_TO_PTR(self_in);
    if (b->fd < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("I2C closed"));
    }
    return b;
}

static mp_obj_t i2c_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 1, false);
    char path[32];
    int id = -1;
    if (mp_obj_is_int(args[0])) {
        id = mp_obj_get_int(args[0]);
        snprintf(path, sizeof(path), "/dev/i2c-%d", id);
    } else {
        const char *s = mp_obj_str_get_str(args[0]);
        snprintf(path, sizeof(path), "%s", s);
    }
    int fd = open(path, O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        mp_raise_OSError(errno);
    }
    i2c_bus_t *b = mp_obj_malloc(i2c_bus_t, type);
    b->fd = fd;
    b->id = id;
    return MP_OBJ_FROM_PTR(b);
}

static mp_obj_t i2c_scan(mp_obj_t self_in) {
    i2c_bus_t *b = get_bus(self_in);
    mp_obj_t list = mp_obj_new_list(0, NULL);
    for (int addr = 0x03; addr <= 0x77; addr++) {
        uint8_t dummy = 0;
        struct i2c_msg msg = {
            .addr = (uint16_t)addr,
            .flags = I2C_M_RD,
            .len = 1,
            .buf = &dummy,
        };
        struct i2c_rdwr_ioctl_data data = { .msgs = &msg, .nmsgs = 1 };
        if (ioctl(b->fd, I2C_RDWR, &data) >= 0) {
            mp_obj_list_append(list, mp_obj_new_int(addr));
        }
    }
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_1(i2c_scan_obj, i2c_scan);

static mp_obj_t i2c_readfrom(mp_obj_t self_in, mp_obj_t addr_in, mp_obj_t n_in) {
    i2c_bus_t *b = get_bus(self_in);
    int addr = mp_obj_get_int(addr_in);
    int n = mp_obj_get_int(n_in);
    if (n < 0 || n > 4096) mp_raise_ValueError(MP_ERROR_TEXT("bad length"));
    vstr_t vstr;
    vstr_init_len(&vstr, (size_t)n);
    struct i2c_msg msg = {
        .addr = (uint16_t)addr,
        .flags = I2C_M_RD,
        .len = (uint16_t)n,
        .buf = (uint8_t *)vstr.buf,
    };
    struct i2c_rdwr_ioctl_data data = { .msgs = &msg, .nmsgs = 1 };
    if (ioctl(b->fd, I2C_RDWR, &data) < 0) {
        int e = errno;
        vstr_clear(&vstr);
        mp_raise_OSError(e);
    }
    return mp_obj_new_bytes_from_vstr(&vstr);
}
static MP_DEFINE_CONST_FUN_OBJ_3(i2c_readfrom_obj, i2c_readfrom);

static mp_obj_t i2c_writeto(mp_obj_t self_in, mp_obj_t addr_in, mp_obj_t buf_in) {
    i2c_bus_t *b = get_bus(self_in);
    int addr = mp_obj_get_int(addr_in);
    mp_buffer_info_t info;
    mp_get_buffer_raise(buf_in, &info, MP_BUFFER_READ);
    struct i2c_msg msg = {
        .addr = (uint16_t)addr,
        .flags = 0,
        .len = (uint16_t)info.len,
        .buf = (uint8_t *)info.buf,
    };
    struct i2c_rdwr_ioctl_data data = { .msgs = &msg, .nmsgs = 1 };
    if (ioctl(b->fd, I2C_RDWR, &data) < 0) {
        mp_raise_OSError(errno);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(i2c_writeto_obj, i2c_writeto);

// readfrom_mem(addr, memaddr, nbytes, addrsize=8)
static mp_obj_t i2c_readfrom_mem(size_t n_args, const mp_obj_t *args) {
    i2c_bus_t *b = get_bus(args[0]);
    int addr = mp_obj_get_int(args[1]);
    int memaddr = mp_obj_get_int(args[2]);
    int n = mp_obj_get_int(args[3]);
    int addrsize = n_args > 4 ? mp_obj_get_int(args[4]) : 8;
    if (n < 0 || n > 4096) mp_raise_ValueError(MP_ERROR_TEXT("bad length"));

    uint8_t reg[2];
    int reglen = (addrsize == 16) ? 2 : 1;
    if (reglen == 2) {
        reg[0] = (uint8_t)((memaddr >> 8) & 0xff);
        reg[1] = (uint8_t)(memaddr & 0xff);
    } else {
        reg[0] = (uint8_t)(memaddr & 0xff);
    }

    vstr_t vstr;
    vstr_init_len(&vstr, (size_t)n);
    struct i2c_msg msgs[2] = {
        { .addr = (uint16_t)addr, .flags = 0, .len = (uint16_t)reglen, .buf = reg },
        { .addr = (uint16_t)addr, .flags = I2C_M_RD, .len = (uint16_t)n, .buf = (uint8_t *)vstr.buf },
    };
    struct i2c_rdwr_ioctl_data data = { .msgs = msgs, .nmsgs = 2 };
    if (ioctl(b->fd, I2C_RDWR, &data) < 0) {
        int e = errno;
        vstr_clear(&vstr);
        mp_raise_OSError(e);
    }
    return mp_obj_new_bytes_from_vstr(&vstr);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(i2c_readfrom_mem_obj, 4, 5, i2c_readfrom_mem);

// writeto_mem(addr, memaddr, buf, addrsize=8)
static mp_obj_t i2c_writeto_mem(size_t n_args, const mp_obj_t *args) {
    i2c_bus_t *b = get_bus(args[0]);
    int addr = mp_obj_get_int(args[1]);
    int memaddr = mp_obj_get_int(args[2]);
    mp_buffer_info_t info;
    mp_get_buffer_raise(args[3], &info, MP_BUFFER_READ);
    int addrsize = n_args > 4 ? mp_obj_get_int(args[4]) : 8;

    int reglen = (addrsize == 16) ? 2 : 1;
    uint8_t *tmp = malloc((size_t)reglen + info.len);
    if (!tmp) mp_raise_OSError(MP_ENOMEM);
    if (reglen == 2) {
        tmp[0] = (uint8_t)((memaddr >> 8) & 0xff);
        tmp[1] = (uint8_t)(memaddr & 0xff);
    } else {
        tmp[0] = (uint8_t)(memaddr & 0xff);
    }
    if (info.len > 0) memcpy(tmp + reglen, info.buf, info.len);

    struct i2c_msg msg = {
        .addr = (uint16_t)addr,
        .flags = 0,
        .len = (uint16_t)(reglen + info.len),
        .buf = tmp,
    };
    struct i2c_rdwr_ioctl_data data = { .msgs = &msg, .nmsgs = 1 };
    int rc = ioctl(b->fd, I2C_RDWR, &data);
    int e = errno;
    free(tmp);
    if (rc < 0) {
        mp_raise_OSError(e);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(i2c_writeto_mem_obj, 4, 5, i2c_writeto_mem);

static mp_obj_t i2c_close(mp_obj_t self_in) {
    i2c_bus_t *b = MP_OBJ_TO_PTR(self_in);
    if (b->fd >= 0) {
        close(b->fd);
        b->fd = -1;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(i2c_close_obj, i2c_close);

static const mp_rom_map_elem_t i2c_bus_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_scan),         MP_ROM_PTR(&i2c_scan_obj) },
    { MP_ROM_QSTR(MP_QSTR_readfrom),     MP_ROM_PTR(&i2c_readfrom_obj) },
    { MP_ROM_QSTR(MP_QSTR_writeto),      MP_ROM_PTR(&i2c_writeto_obj) },
    { MP_ROM_QSTR(MP_QSTR_readfrom_mem), MP_ROM_PTR(&i2c_readfrom_mem_obj) },
    { MP_ROM_QSTR(MP_QSTR_writeto_mem),  MP_ROM_PTR(&i2c_writeto_mem_obj) },
    { MP_ROM_QSTR(MP_QSTR_close),        MP_ROM_PTR(&i2c_close_obj) },
};
static MP_DEFINE_CONST_DICT(i2c_bus_locals, i2c_bus_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    i2c_bus_type,
    MP_QSTR_I2C,
    MP_TYPE_FLAG_NONE,
    make_new, i2c_make_new,
    locals_dict, &i2c_bus_locals
);

static const mp_rom_map_elem_t i2c_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_i2c) },
    { MP_ROM_QSTR(MP_QSTR_I2C),      MP_ROM_PTR(&i2c_bus_type) },
};
static MP_DEFINE_CONST_DICT(i2c_module_globals, i2c_module_globals_table);

const mp_obj_module_t i2c_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&i2c_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_i2c, i2c_user_cmodule);
