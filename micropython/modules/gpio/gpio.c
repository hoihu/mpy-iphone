// gpio: minimal Linux GPIO v2 character-device C module for MicroPython unix port.
//
//   import gpio
//   p = gpio.Pin(8, out=True, chip="/dev/gpiochip0")
//   p.value(1)
//   v = p.value()
//   p.close()

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/gpio.h>

#include "py/runtime.h"
#include "py/mperrno.h"

typedef struct _gpio_pin_t {
    mp_obj_base_t base;
    int fd;
    int line;
    bool is_out;
} gpio_pin_t;

static const mp_obj_type_t gpio_pin_type;

static gpio_pin_t *get_pin(mp_obj_t self_in) {
    gpio_pin_t *p = MP_OBJ_TO_PTR(self_in);
    if (p->fd < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("pin closed"));
    }
    return p;
}

// Pin(line, out=True, value=0, chip="/dev/gpiochip0")
static mp_obj_t gpio_pin_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    enum { ARG_line, ARG_out, ARG_value, ARG_chip };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_line,  MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0} },
        { MP_QSTR_out,   MP_ARG_BOOL, {.u_bool = true} },
        { MP_QSTR_value, MP_ARG_INT,  {.u_int = 0} },
        { MP_QSTR_chip,  MP_ARG_OBJ,  {.u_rom_obj = MP_ROM_QSTR(MP_QSTR_)} },
    };
    mp_arg_val_t vals[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, vals);

    const char *chip = "/dev/gpiochip0";
    if (vals[ARG_chip].u_obj != MP_ROM_QSTR(MP_QSTR_)) {
        chip = mp_obj_str_get_str(vals[ARG_chip].u_obj);
    }

    int cfd = open(chip, O_RDWR | O_CLOEXEC);
    if (cfd < 0) {
        mp_raise_OSError(errno);
    }

    struct gpio_v2_line_request req;
    memset(&req, 0, sizeof(req));
    req.offsets[0] = (uint32_t)vals[ARG_line].u_int;
    req.num_lines = 1;
    strncpy(req.consumer, "mpy-iphone", sizeof(req.consumer) - 1);
    if (vals[ARG_out].u_bool) {
        req.config.flags = GPIO_V2_LINE_FLAG_OUTPUT;
        req.config.num_attrs = 1;
        req.config.attrs[0].attr.id = GPIO_V2_LINE_ATTR_ID_OUTPUT_VALUES;
        req.config.attrs[0].attr.values = vals[ARG_value].u_int ? 1 : 0;
        req.config.attrs[0].mask = 1;
    } else {
        req.config.flags = GPIO_V2_LINE_FLAG_INPUT;
    }

    int rc = ioctl(cfd, GPIO_V2_GET_LINE_IOCTL, &req);
    int e = errno;
    close(cfd);
    if (rc < 0) {
        mp_raise_OSError(e);
    }

    gpio_pin_t *p = mp_obj_malloc(gpio_pin_t, type);
    p->fd = req.fd;
    p->line = vals[ARG_line].u_int;
    p->is_out = vals[ARG_out].u_bool;
    return MP_OBJ_FROM_PTR(p);
}

static mp_obj_t gpio_pin_value(size_t n_args, const mp_obj_t *args) {
    gpio_pin_t *p = get_pin(args[0]);
    struct gpio_v2_line_values v;
    memset(&v, 0, sizeof(v));
    v.mask = 1;
    if (n_args == 1) {
        if (ioctl(p->fd, GPIO_V2_LINE_GET_VALUES_IOCTL, &v) < 0) {
            mp_raise_OSError(errno);
        }
        return mp_obj_new_int((v.bits & 1) ? 1 : 0);
    }
    v.bits = mp_obj_is_true(args[1]) ? 1 : 0;
    if (ioctl(p->fd, GPIO_V2_LINE_SET_VALUES_IOCTL, &v) < 0) {
        mp_raise_OSError(errno);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(gpio_pin_value_obj, 1, 2, gpio_pin_value);

static mp_obj_t gpio_pin_close(mp_obj_t self_in) {
    gpio_pin_t *p = MP_OBJ_TO_PTR(self_in);
    if (p->fd >= 0) {
        close(p->fd);
        p->fd = -1;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(gpio_pin_close_obj, gpio_pin_close);

static const mp_rom_map_elem_t gpio_pin_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_value), MP_ROM_PTR(&gpio_pin_value_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&gpio_pin_close_obj) },
};
static MP_DEFINE_CONST_DICT(gpio_pin_locals, gpio_pin_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    gpio_pin_type,
    MP_QSTR_Pin,
    MP_TYPE_FLAG_NONE,
    make_new, gpio_pin_make_new,
    locals_dict, &gpio_pin_locals
);

static const mp_rom_map_elem_t gpio_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_gpio) },
    { MP_ROM_QSTR(MP_QSTR_Pin),      MP_ROM_PTR(&gpio_pin_type) },
};
static MP_DEFINE_CONST_DICT(gpio_module_globals, gpio_module_globals_table);

const mp_obj_module_t gpio_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&gpio_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_gpio, gpio_user_cmodule);
