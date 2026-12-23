#include "ble_omi.h"

#include <errno.h>
#include <string.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/gatt.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/bluetooth/uuid.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/util.h>

LOG_MODULE_REGISTER(ble_omi, CONFIG_LOG_DEFAULT_LEVEL);

#define OMI_CODEC_ID_OPUS_FS320 21U
#define OMI_NET_BUF_HDR_SIZE 3U
#define OMI_ATT_NOTIFY_HDR_SIZE 3U
#define OMI_FRAGMENT_OVERHEAD (OMI_NET_BUF_HDR_SIZE + OMI_ATT_NOTIFY_HDR_SIZE)
#define OMI_MIN_MTU 23U
#define OMI_MAX_PACKET_BUF 517U
#define OMI_NOTIFY_MAX_RETRIES 5
#define OMI_NOTIFY_RETRY_MS 2

#define OMI_PHY_UPDATE_DELAY_MS 300
#define OMI_LINK_PARAM_DELAY_MS 500
#define OMI_ADV_RETRY_DELAY_MS 50
#define OMI_ADV_MAX_RETRIES 40

/* Audio Service: 19B10000-E8F2-537E-4F6C-D104768A1214 */
static struct bt_uuid_128 audio_service_uuid =
	BT_UUID_INIT_128(BT_UUID_128_ENCODE(0x19B10000, 0xE8F2, 0x537E, 0x4F6C, 0xD104768A1214));
static struct bt_uuid_128 audio_data_char_uuid =
	BT_UUID_INIT_128(BT_UUID_128_ENCODE(0x19B10001, 0xE8F2, 0x537E, 0x4F6C, 0xD104768A1214));
static struct bt_uuid_128 audio_codec_char_uuid =
	BT_UUID_INIT_128(BT_UUID_128_ENCODE(0x19B10002, 0xE8F2, 0x537E, 0x4F6C, 0xD104768A1214));

static struct bt_conn *current_conn;
static struct k_spinlock conn_lock;
static atomic_t subscribed = ATOMIC_INIT(0);
static atomic_t pkt_idx_seq = ATOMIC_INIT(0);
static ble_omi_state_cb_t state_callback;

static struct bt_gatt_exchange_params mtu_exchange_params;
static uint8_t link_update_step;
static atomic_t adv_retry_count = ATOMIC_INIT(0);

static void adv_start_work_handler(struct k_work *work);
static void link_update_work_handler(struct k_work *work);

static K_WORK_DELAYABLE_DEFINE(adv_start_work, adv_start_work_handler);
static K_WORK_DELAYABLE_DEFINE(link_update_work, link_update_work_handler);

static const struct bt_data bt_ad[] = {
	BT_DATA_BYTES(BT_DATA_FLAGS, (BT_LE_AD_GENERAL | BT_LE_AD_NO_BREDR)),
	BT_DATA(BT_DATA_UUID128_ALL, audio_service_uuid.val, sizeof(audio_service_uuid.val)),
};

static const struct bt_data bt_sd[] = {
	BT_DATA_BYTES(BT_DATA_UUID16_ALL, BT_UUID_16_ENCODE(BT_UUID_DIS_VAL)),
	BT_DATA(BT_DATA_NAME_COMPLETE, CONFIG_BT_DEVICE_NAME, sizeof(CONFIG_BT_DEVICE_NAME) - 1),
};

static struct bt_conn *get_conn_ref(void)
{
	k_spinlock_key_t key = k_spin_lock(&conn_lock);
	struct bt_conn *conn = (current_conn != NULL) ? bt_conn_ref(current_conn) : NULL;
	k_spin_unlock(&conn_lock, key);
	return conn;
}

static void notify_state_change(void)
{
	if (state_callback != NULL) {
		state_callback(ble_omi_is_connected(), ble_omi_is_streaming());
	}
}

static ssize_t audio_data_read(struct bt_conn *conn,
			       const struct bt_gatt_attr *attr,
			       void *buf,
			       uint16_t len,
			       uint16_t offset)
{
	return bt_gatt_attr_read(conn, attr, buf, len, offset, NULL, 0);
}

static ssize_t audio_codec_read(struct bt_conn *conn,
				const struct bt_gatt_attr *attr,
				void *buf,
				uint16_t len,
				uint16_t offset)
{
	uint8_t codec_id = OMI_CODEC_ID_OPUS_FS320;
	return bt_gatt_attr_read(conn, attr, buf, len, offset, &codec_id, sizeof(codec_id));
}

static void audio_ccc_changed(const struct bt_gatt_attr *attr, uint16_t value)
{
	ARG_UNUSED(attr);
	bool is_sub = (value == BT_GATT_CCC_NOTIFY);
	atomic_set(&subscribed, is_sub ? 1 : 0);
	LOG_INF("Audio notify CCC %s", is_sub ? "enabled" : "disabled");
	notify_state_change();
}

static struct bt_gatt_attr audio_service_attrs[] = {
	BT_GATT_PRIMARY_SERVICE(&audio_service_uuid),
	BT_GATT_CHARACTERISTIC(&audio_data_char_uuid.uuid,
			       BT_GATT_CHRC_READ | BT_GATT_CHRC_NOTIFY,
			       BT_GATT_PERM_READ,
			       audio_data_read,
			       NULL,
			       NULL),
	BT_GATT_CCC(audio_ccc_changed, BT_GATT_PERM_READ | BT_GATT_PERM_WRITE),
	BT_GATT_CHARACTERISTIC(&audio_codec_char_uuid.uuid,
			       BT_GATT_CHRC_READ,
			       BT_GATT_PERM_READ,
			       audio_codec_read,
			       NULL,
			       NULL),
};

static struct bt_gatt_service audio_service = BT_GATT_SERVICE(audio_service_attrs);

static void adv_start_work_handler(struct k_work *work)
{
	ARG_UNUSED(work);

	if (ble_omi_is_connected()) {
		return;
	}

	int err = bt_le_adv_start(BT_LE_ADV_CONN_FAST_2,
				  bt_ad,
				  ARRAY_SIZE(bt_ad),
				  bt_sd,
				  ARRAY_SIZE(bt_sd));
	if (err == -EALREADY) {
		atomic_set(&adv_retry_count, 0);
		LOG_DBG("Advertising already active");
		return;
	}
	if (err == -ENOMEM || err == -EAGAIN || err == -EBUSY) {
		atomic_val_t retries = atomic_inc(&adv_retry_count);
		if (retries < OMI_ADV_MAX_RETRIES) {
			if (retries == 0) {
				LOG_WRN("Advertising start deferred (err %d), retrying", err);
			}
			k_work_reschedule(&adv_start_work, K_MSEC(OMI_ADV_RETRY_DELAY_MS));
			return;
		}
	}
	if (err < 0) {
		LOG_ERR("Advertising start failed (err %d)", err);
		return;
	}
	atomic_set(&adv_retry_count, 0);
	LOG_INF("Advertising started as \"%s\"", CONFIG_BT_DEVICE_NAME);
}

static void mtu_exchange_cb(struct bt_conn *conn,
			    uint8_t att_err,
			    struct bt_gatt_exchange_params *params)
{
	ARG_UNUSED(params);
	if (att_err != 0U) {
		LOG_WRN("MTU exchange failed (att_err %u)", att_err);
		return;
	}
	LOG_INF("MTU exchange complete: %u bytes", bt_gatt_get_mtu(conn));
}

static void link_update_work_handler(struct k_work *work)
{
	ARG_UNUSED(work);

	struct bt_conn *conn = NULL;
	uint8_t step = 0U;

	{
		k_spinlock_key_t key = k_spin_lock(&conn_lock);
		if (current_conn != NULL) {
			conn = bt_conn_ref(current_conn);
			step = link_update_step;
		}
		k_spin_unlock(&conn_lock, key);
	}
	if (conn == NULL) {
		return;
	}

	if (step == 0U) {
		const struct bt_conn_le_phy_param phy_param = {
			.options = BT_CONN_LE_PHY_OPT_NONE,
			.pref_tx_phy = BT_GAP_LE_PHY_2M,
			.pref_rx_phy = BT_GAP_LE_PHY_2M,
		};
		int err = bt_conn_le_phy_update(conn, &phy_param);
		if (err < 0) {
			LOG_WRN("bt_conn_le_phy_update failed (err %d)", err);
		}

		bool still_current = false;
		k_spinlock_key_t key = k_spin_lock(&conn_lock);
		if (current_conn == conn && link_update_step == 0U) {
			link_update_step = 1U;
			still_current = true;
		}
		k_spin_unlock(&conn_lock, key);

		if (still_current) {
			k_work_reschedule(&link_update_work, K_MSEC(OMI_LINK_PARAM_DELAY_MS));
		}
	} else {
		const struct bt_conn_le_data_len_param dlen_param = {
			.tx_max_len = BT_GAP_DATA_LEN_MAX,
			.tx_max_time = BT_GAP_DATA_TIME_MAX,
		};
		int err = bt_conn_le_data_len_update(conn, &dlen_param);
		if (err < 0) {
			LOG_WRN("bt_conn_le_data_len_update failed (err %d)", err);
		}

		mtu_exchange_params.func = mtu_exchange_cb;
		err = bt_gatt_exchange_mtu(conn, &mtu_exchange_params);
		if (err == -EALREADY) {
			LOG_INF("MTU already negotiated (%u bytes)", bt_gatt_get_mtu(conn));
		} else if (err < 0) {
			LOG_WRN("bt_gatt_exchange_mtu failed (err %d)", err);
		}

		struct bt_conn_info info;
		if (bt_conn_get_info(conn, &info) == 0 && info.type == BT_CONN_TYPE_LE) {
			if (info.le.interval_us < 7500U || info.le.interval_us > 15000U ||
			    info.le.latency != 0U || info.le.timeout != 600U) {
				const struct bt_le_conn_param conn_param = BT_LE_CONN_PARAM_INIT(6, 12, 0, 600);
				err = bt_conn_le_param_update(conn, &conn_param);
				if (err < 0 && err != -EALREADY) {
					LOG_WRN("bt_conn_le_param_update failed (err %d)", err);
				}
			}
		}
	}

	bt_conn_unref(conn);
}

static void on_connected(struct bt_conn *conn, uint8_t err)
{
	if (err != 0U) {
		LOG_ERR("BLE connection failed (err %u)", err);
		atomic_set(&adv_retry_count, 0);
		k_work_reschedule(&adv_start_work, K_NO_WAIT);
		return;
	}

	k_work_cancel_delayable(&adv_start_work);

	struct bt_conn *old_conn = NULL;
	k_spinlock_key_t key = k_spin_lock(&conn_lock);
	old_conn = current_conn;
	current_conn = bt_conn_ref(conn);
	link_update_step = 0U;
	k_spin_unlock(&conn_lock, key);

	if (old_conn != NULL) {
		bt_conn_unref(old_conn);
	}

	atomic_set(&subscribed, 0);
	atomic_set(&pkt_idx_seq, 0);

	LOG_INF("BLE connected (initial MTU %u)", bt_gatt_get_mtu(conn));
	notify_state_change();
	k_work_reschedule(&link_update_work, K_MSEC(OMI_PHY_UPDATE_DELAY_MS));
}

static void on_disconnected(struct bt_conn *conn, uint8_t reason)
{
	LOG_INF("BLE disconnected (reason 0x%02x)", reason);

	k_work_cancel_delayable(&link_update_work);

	struct bt_conn *old_conn = NULL;
	k_spinlock_key_t key = k_spin_lock(&conn_lock);
	if (current_conn == conn) {
		old_conn = current_conn;
		current_conn = NULL;
	}
	k_spin_unlock(&conn_lock, key);

	if (old_conn != NULL) {
		bt_conn_unref(old_conn);
	}

	atomic_set(&subscribed, 0);
	notify_state_change();
	atomic_set(&adv_retry_count, 0);
	k_work_reschedule(&adv_start_work, K_NO_WAIT);
}

static bool on_le_param_req(struct bt_conn *conn, struct bt_le_conn_param *param)
{
	ARG_UNUSED(conn);
	ARG_UNUSED(param);
	return true;
}

static void on_le_param_updated(struct bt_conn *conn, uint16_t interval, uint16_t latency, uint16_t timeout)
{
	ARG_UNUSED(conn);
	LOG_INF("Conn params updated: interval=%u, latency=%u, timeout=%u",
		interval, latency, timeout);
}

static void on_le_phy_updated(struct bt_conn *conn, struct bt_conn_le_phy_info *param)
{
	ARG_UNUSED(conn);
	LOG_INF("PHY updated: TX=%u, RX=%u", param->tx_phy, param->rx_phy);
}

static void on_le_data_len_updated(struct bt_conn *conn, struct bt_conn_le_data_len_info *info)
{
	ARG_UNUSED(conn);
	LOG_INF("Data length updated: TX %u B / %u us, RX %u B / %u us",
		info->tx_max_len, info->tx_max_time, info->rx_max_len, info->rx_max_time);
}

static struct bt_conn_cb conn_callbacks = {
	.connected = on_connected,
	.disconnected = on_disconnected,
	.le_param_req = on_le_param_req,
	.le_param_updated = on_le_param_updated,
	.le_phy_updated = on_le_phy_updated,
	.le_data_len_updated = on_le_data_len_updated,
};

static void on_att_mtu_updated(struct bt_conn *conn, uint16_t tx, uint16_t rx)
{
	ARG_UNUSED(conn);
	LOG_INF("ATT MTU updated: tx=%u, rx=%u", tx, rx);
}

static struct bt_gatt_cb gatt_callbacks = {
	.att_mtu_updated = on_att_mtu_updated,
};

int ble_omi_init(ble_omi_state_cb_t state_cb)
{
	state_callback = state_cb;

	(void)bt_conn_cb_register(&conn_callbacks);
	(void)bt_gatt_cb_register(&gatt_callbacks);

	int err = bt_enable(NULL);
	if (err < 0) {
		LOG_ERR("bt_enable failed (err %d)", err);
		return err;
	}

	err = bt_gatt_service_register(&audio_service);
	if (err < 0) {
		LOG_ERR("bt_gatt_service_register failed (err %d)", err);
		return err;
	}

	atomic_set(&adv_retry_count, 0);
	k_work_reschedule(&adv_start_work, K_NO_WAIT);
	return 0;
}

int ble_omi_send_opus(const uint8_t *data, size_t len)
{
	if (data == NULL || len == 0U) {
		return -EINVAL;
	}

	struct bt_conn *conn = get_conn_ref();
	if (conn == NULL || atomic_get(&subscribed) == 0) {
		if (conn != NULL) {
			bt_conn_unref(conn);
		}
		return 0;
	}

	uint16_t mtu = bt_gatt_get_mtu(conn);
	if (mtu < OMI_MIN_MTU) {
		LOG_WRN("Skipping Opus frame: MTU %u < %u", mtu, OMI_MIN_MTU);
		bt_conn_unref(conn);
		return -EMSGSIZE;
	}

	size_t max_payload = MIN((size_t)(mtu - OMI_FRAGMENT_OVERHEAD), OMI_MAX_PACKET_BUF - OMI_NET_BUF_HDR_SIZE);
	if (len > ((size_t)UINT8_MAX + 1U) * max_payload) {
		LOG_WRN("Opus packet too large for fragment header (%u bytes)", (unsigned int)len);
		bt_conn_unref(conn);
		return -EMSGSIZE;
	}

	uint8_t pkt[OMI_MAX_PACKET_BUF];
	size_t offset = 0U;
	uint8_t frag_idx = 0U;
	int err = 0;

	while (offset < len) {
		size_t chunk_len = MIN(max_payload, len - offset);
		uint16_t pkt_idx = (uint16_t)atomic_inc(&pkt_idx_seq);

		pkt[0] = (uint8_t)(pkt_idx & 0xFFU);
		pkt[1] = (uint8_t)((pkt_idx >> 8) & 0xFFU);
		pkt[2] = frag_idx++;
		memcpy(pkt + OMI_NET_BUF_HDR_SIZE, data + offset, chunk_len);

		for (int attempt = 0; attempt < OMI_NOTIFY_MAX_RETRIES; attempt++) {
			if (!ble_omi_is_streaming()) {
				err = -ENOTCONN;
				break;
			}
			err = bt_gatt_notify(conn, &audio_service.attrs[1], pkt, chunk_len + OMI_NET_BUF_HDR_SIZE);
			if (err == 0) {
				break;
			}
			if (err != -ENOMEM && err != -EAGAIN) {
				break;
			}
			k_msleep(OMI_NOTIFY_RETRY_MS);
		}

		if (err < 0) {
			LOG_DBG("bt_gatt_notify failed (err %d)", err);
			break;
		}

		offset += chunk_len;
	}

	bt_conn_unref(conn);
	return err;
}

bool ble_omi_is_connected(void)
{
	k_spinlock_key_t key = k_spin_lock(&conn_lock);
	bool connected = (current_conn != NULL);
	k_spin_unlock(&conn_lock, key);
	return connected;
}

bool ble_omi_is_streaming(void)
{
	return ble_omi_is_connected() && (atomic_get(&subscribed) != 0);
}
