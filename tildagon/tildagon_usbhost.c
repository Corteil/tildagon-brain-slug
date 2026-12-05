// usbhost: the Tildagon's second USB-C port (J8) as a USB host.
//
// The ESP32-S3 has one USB OTG controller. Normally MicroPython runs it as a USB
// device (REPL, mass storage) through TinyUSB, wired to J7 by a TS3USB221A mux.
// start() tears TinyUSB down, frees the PHY, switches the mux to J8 (AW9523B
// ext_pin[2] P0_5 high) and installs ESP-IDF's USB host stack. stop() undoes it
// all and brings the USB REPL back on J7. While the host runs there is no USB
// REPL: use a script that calls stop() at the end (a watchdog is wise).
//
// J8's 5 V is switched by the firmware's own attach handling (FUSB302 sees the
// device's CC pull-down), not by this module.
//
// Supported so far: one USB serial (CDC-ACM) device, e.g. a 2022 TiDAL badge, a
// Pico, an ESP32 board.
//
//   import usbhost
//   usbhost.start()
//   usbhost.connected()          # True once a serial device is open
//   usbhost.device()             # (vid, pid) or None
//   usbhost.write(b"PING\n")     # bytes written
//   usbhost.read(64, 100)        # up to 64 bytes, waiting up to 100 ms
//   usbhost.any()                # bytes waiting
//   usbhost.stop()

#include <string.h>
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpthread.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "esp_log.h"
#include "usb/usb_host.h"
#include "usb/cdc_acm_host.h"

#include "tusb.h"
#include "usb.h"                      // usb_phy_init(), usb_phy_deinit() (patched)
#include "shared/tinyusb/mp_usbd.h"   // mp_usbd_init()
#include "tildagon_pin.h"             // ext_pin[]

#define TAG "usbhost"
#define USB_SEL_EXPANDER  2           // ext_pin[2] ...
#define USB_SEL_PIN       5           // ... P0_5: low = J7 (device), high = J8 (host)
#define RX_BUF_SIZE       4096
#define TASK_CORE         0

static volatile bool running = false;
static volatile bool lib_exit = false;
static TaskHandle_t lib_task = NULL;
static TaskHandle_t open_task = NULL;
static SemaphoreHandle_t lib_done = NULL;
static SemaphoreHandle_t open_done = NULL;
static SemaphoreHandle_t dev_lock = NULL;
static StreamBufferHandle_t rx_stream = NULL;
static cdc_acm_dev_hdl_t cdc_dev = NULL;
static volatile bool dev_gone = false;
static uint16_t dev_vid = 0, dev_pid = 0;

static void set_mux(bool host) {
    aw9523b_pin_set_output(&ext_pin[USB_SEL_EXPANDER], USB_SEL_PIN, host);
}

// ESP-IDF USB host library events. Runs until stop() asks it to finish, then
// frees every device so usb_host_uninstall() can run.
static void usb_lib_task_fn(void *arg) {
    bool freeing = false;
    while (true) {
        uint32_t flags = 0;
        usb_host_lib_handle_events(pdMS_TO_TICKS(50), &flags);
        if (lib_exit) {
            if (!freeing) {
                freeing = true;
                if (usb_host_device_free_all() == ESP_OK) {
                    break;            // nothing was attached
                }
            }
            if (flags & USB_HOST_LIB_EVENT_FLAGS_ALL_FREE) {
                break;
            }
        }
    }
    xSemaphoreGive(lib_done);
    vTaskDelete(NULL);
}

static bool rx_cb(const uint8_t *data, size_t len, void *arg) {
    xStreamBufferSend(rx_stream, data, len, 0);  // drops bytes if the buffer is full
    return true;
}

// Any new USB device: note its IDs (the CDC driver has no getter for them).
static volatile uint16_t new_vid = 0, new_pid = 0;
static void new_dev_cb(usb_device_handle_t usb_dev) {
    const usb_device_desc_t *desc = NULL;
    if (usb_host_get_device_descriptor(usb_dev, &desc) == ESP_OK && desc) {
        new_vid = desc->idVendor;
        new_pid = desc->idProduct;
    }
}

static void dev_event_cb(const cdc_acm_host_dev_event_data_t *ev, void *arg) {
    if (ev->type == CDC_ACM_HOST_DEVICE_DISCONNECTED) {
        dev_gone = true;              // the open task closes it
    } else if (ev->type == CDC_ACM_HOST_ERROR) {
        ESP_LOGW(TAG, "CDC error %d", ev->data.error);
    }
}

// Opens the first CDC-ACM device that appears, closes it when it goes, and
// opens the next. cdc_acm_host_open() must not run in the driver's callbacks,
// so it lives here.
static void open_task_fn(void *arg) {
    const cdc_acm_host_device_config_t cfg = {
        .connection_timeout_ms = 200,
        .out_buffer_size = 512,
        .in_buffer_size = 512,
        .event_cb = dev_event_cb,
        .data_cb = rx_cb,
        .user_arg = NULL,
    };
    while (running) {
        if (cdc_dev == NULL) {
            cdc_acm_dev_hdl_t h = NULL;
            if (cdc_acm_host_open(CDC_HOST_ANY_VID, CDC_HOST_ANY_PID, 0, &cfg, &h) == ESP_OK) {
                // Many MicroPython boards (the TiDAL among them) only send with
                // DTR (and RTS) set, like a terminal does.
                cdc_acm_host_set_control_line_state(h, true, true);
                dev_vid = new_vid;
                dev_pid = new_pid;
                xStreamBufferReset(rx_stream);
                dev_gone = false;
                xSemaphoreTake(dev_lock, portMAX_DELAY);
                cdc_dev = h;
                xSemaphoreGive(dev_lock);
            }
        } else if (dev_gone) {
            xSemaphoreTake(dev_lock, portMAX_DELAY);
            cdc_acm_host_close(cdc_dev);
            cdc_dev = NULL;
            dev_vid = dev_pid = 0;
            xSemaphoreGive(dev_lock);
        } else {
            vTaskDelay(pdMS_TO_TICKS(50));
        }
    }
    xSemaphoreTake(dev_lock, portMAX_DELAY);
    if (cdc_dev) {
        cdc_acm_host_close(cdc_dev);
        cdc_dev = NULL;
        dev_vid = dev_pid = 0;
    }
    xSemaphoreGive(dev_lock);
    xSemaphoreGive(open_done);
    vTaskDelete(NULL);
}

// Back to normal: USB device on J7 with the REPL.
static void device_mode(void) {
    set_mux(false);
    usb_phy_init();
    mp_usbd_init();
}

static mp_obj_t usbhost_stop(void);

static mp_obj_t usbhost_start(void) {
    if (running) {
        return mp_const_none;
    }
    if (!lib_done) {
        lib_done = xSemaphoreCreateBinary();
        open_done = xSemaphoreCreateBinary();
        dev_lock = xSemaphoreCreateMutex();
        rx_stream = xStreamBufferCreate(RX_BUF_SIZE, 1);
    }

    // 1. Stop being a USB device: the PC sees the badge unplug.
    if (tusb_inited()) {
        tud_disconnect();
        mp_hal_delay_ms(20);
        tusb_teardown();              // frees TinyUSB's DWC2 interrupt
    }
    usb_phy_deinit();

    // 2. Route the S3's USB pins to J8.
    set_mux(true);

    // 3. ESP-IDF host stack (makes its own PHY in host mode).
    const usb_host_config_t host_cfg = {
        .skip_phy_setup = false,
        .intr_flags = ESP_INTR_FLAG_LEVEL1,
    };
    esp_err_t err = usb_host_install(&host_cfg);
    if (err != ESP_OK) {
        device_mode();
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("usb_host_install failed (%d)"), err);
    }
    running = true;
    lib_exit = false;
    xTaskCreatePinnedToCore(usb_lib_task_fn, "usbh_lib", 4096, NULL, 10, &lib_task, TASK_CORE);

    const cdc_acm_host_driver_config_t drv_cfg = {
        .driver_task_stack_size = 4096,
        .driver_task_priority = 10,
        .xCoreID = TASK_CORE,
        .new_dev_cb = new_dev_cb,
    };
    err = cdc_acm_host_install(&drv_cfg);
    if (err != ESP_OK) {
        usbhost_stop();
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("cdc_acm_host_install failed (%d)"), err);
    }
    xTaskCreatePinnedToCore(open_task_fn, "usbh_open", 4096, NULL, 9, &open_task, TASK_CORE);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_start_obj, usbhost_start);

static mp_obj_t usbhost_stop(void) {
    if (!running) {
        return mp_const_none;
    }
    MP_THREAD_GIL_EXIT();
    running = false;
    if (open_task) {
        xSemaphoreTake(open_done, pdMS_TO_TICKS(2000));
        open_task = NULL;
    }
    cdc_acm_host_uninstall();
    lib_exit = true;
    if (lib_task) {
        xSemaphoreTake(lib_done, pdMS_TO_TICKS(2000));
        lib_task = NULL;
    }
    esp_err_t err = usb_host_uninstall();
    MP_THREAD_GIL_ENTER();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "usb_host_uninstall: %d", err);
    }
    device_mode();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_stop_obj, usbhost_stop);

static mp_obj_t usbhost_active(void) {
    return mp_obj_new_bool(running);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_active_obj, usbhost_active);

static mp_obj_t usbhost_connected(void) {
    return mp_obj_new_bool(running && cdc_dev != NULL && !dev_gone);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_connected_obj, usbhost_connected);

static mp_obj_t usbhost_device(void) {
    if (!running || cdc_dev == NULL || dev_gone) {
        return mp_const_none;
    }
    mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(dev_vid), MP_OBJ_NEW_SMALL_INT(dev_pid) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_device_obj, usbhost_device);

static mp_obj_t usbhost_write(mp_obj_t data_in) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data_in, &b, MP_BUFFER_READ);
    if (!running) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("usbhost not started"));
    }
    esp_err_t err = ESP_ERR_INVALID_STATE;
    MP_THREAD_GIL_EXIT();
    xSemaphoreTake(dev_lock, portMAX_DELAY);
    if (cdc_dev && !dev_gone) {
        err = cdc_acm_host_data_tx_blocking(cdc_dev, b.buf, b.len, 1000);
    }
    xSemaphoreGive(dev_lock);
    MP_THREAD_GIL_ENTER();
    if (err == ESP_ERR_INVALID_STATE) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("no device"));
    }
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("write failed (%d)"), err);
    }
    return mp_obj_new_int(b.len);
}
static MP_DEFINE_CONST_FUN_OBJ_1(usbhost_write_obj, usbhost_write);

static mp_obj_t usbhost_read(size_t n_args, const mp_obj_t *args) {
    mp_int_t n = n_args > 0 ? mp_obj_get_int(args[0]) : 64;
    mp_int_t timeout = n_args > 1 ? mp_obj_get_int(args[1]) : 0;
    if (rx_stream == NULL || n <= 0) {
        return mp_const_empty_bytes;
    }
    vstr_t vstr;
    vstr_init_len(&vstr, n);
    MP_THREAD_GIL_EXIT();
    size_t got = xStreamBufferReceive(rx_stream, vstr.buf, n, pdMS_TO_TICKS(timeout));
    MP_THREAD_GIL_ENTER();
    vstr.len = got;
    return mp_obj_new_bytes_from_vstr(&vstr);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(usbhost_read_obj, 0, 2, usbhost_read);

static mp_obj_t usbhost_any(void) {
    return MP_OBJ_NEW_SMALL_INT(rx_stream ? xStreamBufferBytesAvailable(rx_stream) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usbhost_any_obj, usbhost_any);

static const mp_rom_map_elem_t usbhost_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_usbhost) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&usbhost_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&usbhost_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_active), MP_ROM_PTR(&usbhost_active_obj) },
    { MP_ROM_QSTR(MP_QSTR_connected), MP_ROM_PTR(&usbhost_connected_obj) },
    { MP_ROM_QSTR(MP_QSTR_device), MP_ROM_PTR(&usbhost_device_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&usbhost_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&usbhost_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_any), MP_ROM_PTR(&usbhost_any_obj) },
};
static MP_DEFINE_CONST_DICT(usbhost_globals, usbhost_globals_table);

const mp_obj_module_t usbhost_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&usbhost_globals,
};
MP_REGISTER_MODULE(MP_QSTR_usbhost, usbhost_module);
