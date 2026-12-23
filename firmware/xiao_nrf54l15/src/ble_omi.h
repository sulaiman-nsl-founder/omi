#ifndef BLE_OMI_H
#define BLE_OMI_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef void (*ble_omi_state_cb_t)(bool connected, bool streaming);

int ble_omi_init(ble_omi_state_cb_t state_cb);
int ble_omi_send_opus(const uint8_t *data, size_t len);
bool ble_omi_is_connected(void);
bool ble_omi_is_streaming(void);

#endif /* BLE_OMI_H */
